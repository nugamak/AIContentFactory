"""Local operator commands for the one-post X pilot."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from contextlib import ExitStack
from decimal import Decimal
from pathlib import Path

from factory.backend.settings import get_settings


# Per-job ceilings, including the bounded recovery path. Each quote must cover
# the full cost of one request of that kind, including any per-resource charges.
MAX_CALLS = {"oauth": 3, "me": 3, "initialize": 1, "append": 4, "finalize": 1, "status": 6, "create_post": 1}
USD = re.compile(r"(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,9})?\Z")


class OperatorError(ValueError):
    """This message contains only fixed text safe to display."""


def _usd(value: object) -> Decimal:
    if not isinstance(value, str) or not USD.fullmatch(value):
        raise OperatorError("Use a non-negative decimal USD string for every rate and cap.")
    return Decimal(value)


def _unique(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise OperatorError("Duplicate quote key.")
        result[key] = value
    return result


def quote_total(path: Path, cap: str) -> Decimal:
    with path.open("rb") as stream:
        data = stream.read(8193)
    if len(data) > 8192:
        raise OperatorError("Quote exceeds the size limit.")
    quote = json.loads(data, object_pairs_hook=_unique)
    if not isinstance(quote, dict) or set(quote) != set(MAX_CALLS):
        raise OperatorError("Verify the maximum unit charge for every listed operation in X Developer Console.")
    prices = {name: _usd(value) for name, value in quote.items()}
    # X publishes a higher create tier for content containing a link. Use it
    # for either message type rather than relying on a local URL classifier.
    prices["create_post"] = max(prices["create_post"], Decimal("0.20"))
    prices["me"] = max(prices["me"], Decimal("0.010"))
    total = sum(prices[name] * count for name, count in MAX_CALLS.items())
    if total > _usd(cap):
        raise OperatorError("The worst-case total exceeds the approved cap.")
    return total


def register(commands) -> None:
    group = commands.add_parser("x-pilot", help="prepare or operate one explicitly authorized X post")
    sub = group.add_subparsers(dest="x_action", required=True)
    prepare = sub.add_parser("prepare", help="verify and bind an approved master locally")
    prepare.add_argument("--item-id", required=True)
    prepare.add_argument("--edit-id", required=True)
    prepare.add_argument("--artifact-id", required=True)
    prepare.add_argument("--decision-id", required=True)
    prepare.add_argument("--rights-version", type=int, required=True)
    prepare.add_argument("--sha256", required=True, help="exact approved master SHA-256")
    prepare.add_argument("--user-id", required=True, help="numeric destination X user ID")
    prepare.add_argument("--text", required=True, help="exact text of the post")
    status = sub.add_parser("status", help="read the attempt locally")
    cancel = sub.add_parser("cancel", help="request local cancellation of this exact job")
    publish = sub.add_parser("publish", help="authorize a single real X post interactively")
    window = sub.add_parser("operator-window", help="complete a prepared job in the local Windows operator console")
    for parser in (prepare, status, cancel, publish, window):
        parser.add_argument("--account", required=True, help="Factory account slug")
        parser.set_defaults(func=run)
    for parser in (status, cancel, publish, window):
        parser.add_argument("--job-id", required=True)
    publish.add_argument("--manifest-sha256", required=True)
    publish.add_argument("--user-id", required=True)
    publish.add_argument("--max-cost-usd", required=True)
    publish.add_argument("--console-rates", type=Path, required=True,
                         help="local JSON with maximum USD per request: " + ", ".join(MAX_CALLS))
    publish.add_argument("--client-id", required=True, help="public native X application's client ID")
    publish.add_argument("--redirect-uri", required=True, help="exact registered loopback redirect URI")
    window.add_argument("--manifest-sha256", required=True)
    window.add_argument("--user-id", required=True)


def _operator_window(args, engine, paths, account, service):
    if os.name != "nt" or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise OperatorError("A live Windows operator console is required.")
    bound = service.preflight(engine, paths, account=account, job_id=args.job_id, manifest_sha256=args.manifest_sha256)
    if bound["user_id"] != args.user_id or bound["state"] != "QUEUED" or bound["phase"] != "PREPARED":
        raise OperatorError("The X reservation has changed. Check Queue.")
    print(f"Factory account {args.account} · X {args.user_id}\n{bound['text']}\nMaster SHA-256 {bound['sha256']}")
    print("Press Enter on an empty field to leave before authorization.")
    for name, prompt in [("console_rates", "Verified X Developer Console rates JSON file"),
                         ("max_cost_usd", "Maximum approved amount in USD"), ("client_id", "Public X app client ID"),
                         ("redirect_uri", "Registered loopback redirect URI")]:
        value = input(prompt + ": ").strip()
        if not value:
            raise OperatorError("Operator left without authorizing the post.")
        setattr(args, name, Path(value) if name == "console_rates" else value)
    return _publish(args, engine, paths, account, service)


def _publish(args, engine, paths, account, service):
    from factory.backend.services.x_wire import XClient, obtain_token

    bound = dict(account=account, job_id=args.job_id, manifest_sha256=args.manifest_sha256)
    evidence = service.preflight(engine, paths, **bound)
    if evidence["user_id"] != args.user_id:
        raise OperatorError("The supplied X account differs from the destination in the prepared manifest.")
    ceiling = quote_total(args.console_rates, args.max_cost_usd)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise OperatorError("A live operator console is required.")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    print(f"Maximum projected total USD {ceiling}; approved ceiling USD {args.max_cost_usd}.")
    print("Confirm this exact post, destination, all quoted charges and adequate prepaid credit "
          "with auto-recharge disabled in X Developer Console.")
    phrase = f"PUBLISH {args.job_id} {args.manifest_sha256} TO {args.user_id}"
    if input(f"Type {phrase}\n") != phrase:
        raise OperatorError("Authorization was not confirmed.")

    # The engine claims the local job before requesting identity. A concurrent,
    # rejected or already completed execution must never open a second consent.
    with ExitStack() as stack:
        class AuthorizedClient:
            def authorize(self):
                token = obtain_token(args.client_id, args.redirect_uri)
                self.client = stack.enter_context(XClient(token))

            def __getattr__(self, key):
                return getattr(object.__getattribute__(self, "client"), key)

        return service.execute(engine, paths, client=AuthorizedClient(), **bound)


def run(args: argparse.Namespace) -> int:
    from sqlalchemy.exc import SQLAlchemyError

    from factory.backend.database.base import make_engine
    from factory.backend.pipeline.storage import MediaPaths
    from factory.backend.review.service import ReviewError, account_id
    from factory.backend.services import x_publication as service
    from factory.backend.services.x_wire import XWireError

    settings = get_settings()
    engine = make_engine(settings.db_url)
    paths = MediaPaths(settings.media_dir)
    try:
        account = account_id(engine, args.account)
        if args.x_action == "prepare":
            result = service.prepare(engine, paths, account=account, item_id=args.item_id, edit_id=args.edit_id,
                                     artifact_id=args.artifact_id, decision_id=args.decision_id,
                                     rights_version=args.rights_version, sha256=args.sha256,
                                     user_id=args.user_id, text=args.text)
        elif args.x_action == "operator-window":
            result = _operator_window(args, engine, paths, account, service)
        elif args.x_action == "publish":
            result = _publish(args, engine, paths, account, service)
        elif args.x_action == "cancel":
            result = service.cancel(engine, account=account, job_id=args.job_id)
        else:
            result = service.status(engine, account=account, job_id=args.job_id)
        print(json.dumps(result, ensure_ascii=True))
        return 2 if args.x_action in {"publish", "operator-window"} and result["state"] != "COMPLETED" else 0
    except (ReviewError, XWireError) as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except OperatorError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (ValueError, OSError, EOFError, SQLAlchemyError):
        # JSON, file paths, exception URLs and SQL bind values can contain private data.
        print("X_PILOT_INPUT_OR_STORAGE_UNAVAILABLE", file=sys.stderr)
        return 2
    finally:
        engine.dispose()
