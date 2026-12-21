"""Two synthetic desks, one reviewed fact. Offline experiment, no fetch or publishing."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from time import monotonic
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5
from xml.etree import ElementTree as ET

ATOM = "{http://www.w3.org/2005/Atom}"
DESKS = {"north.invalid": "Север", "desk.invalid": "Бюро"}
TOPIC = "transport"
EVENT = "bridge-opening"
BOUND = 8192


@dataclass(frozen=True)
class Item:
    desk: str
    url: str
    published: datetime
    digest: str
    category: str


@dataclass(frozen=True)
class Check:
    """Independent editorial annotation keyed by (account, digest), never taken from XML."""

    event: str
    occurred: datetime
    lanes: int
    expires: datetime
    evidence: str
    status: str
    rights: str


def _link(value: str) -> tuple[str, str]:
    # Only fixture identifiers. Preserve path case and language. Never resolve a host.
    if not re.fullmatch(r"https://[a-z.]+/[A-Za-z0-9_-]+(?:\?[A-Za-z0-9_=&-]+)?", value):
        raise ValueError("link")
    url = urlsplit(value)
    if url.netloc not in DESKS:
        raise ValueError("desk")
    seen = set()
    lang = ""
    if url.query:
        for pair in url.query.split("&"):
            key, _, arg = pair.partition("=")
            if key not in {"utm_source", "lang"} or key in seen or not re.fullmatch(r"[\w-]+", arg):
                raise ValueError("query")
            seen.add(key)
            if key == "lang":
                lang = "?" + pair
    return url.netloc, url._replace(query="").geturl() + lang


def _one(parent, name):
    elements = parent.findall(name)
    if len(elements) != 1 or len(elements[0]):
        raise ValueError("field")
    return elements[0]


def parse(raw: bytes, now: datetime, *, deadline: float) -> Item:
    """One bounded fixture entry per version, with an absolute monotonic deadline."""
    if now.tzinfo is None or not 0 < len(raw) <= BOUND or monotonic() >= deadline:
        raise ValueError("bound")
    xml = raw.decode("utf-8")
    if "<!" in xml or "<?" in xml or "\x00" in xml:
        raise ValueError("declaration")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise ValueError("xml") from None
    if root.tag == "rss" and len(root) == 1 and root[0].tag == "channel" and len(root[0]) == 1:
        row = root[0][0]
        if row.tag != "item" or len(row) != 4:
            raise ValueError("rss")
        title = _one(row, "title").text
        cat = _one(row, "category").text
        link = _one(row, "link").text
        date = _one(row, "pubDate").text or ""
        if not re.fullmatch(r"\d{2} [A-Z][a-z]{2} \d{4} \d\d:\d\d:\d\d \+0000", date):
            raise ValueError("date")
        published = parsedate_to_datetime(date)
    elif root.tag == ATOM + "feed" and len(root) == 1 and root[0].tag == ATOM + "entry":
        row = root[0]
        if len(row) != 4:
            raise ValueError("atom")
        title = _one(row, ATOM + "title").text
        cat = _one(row, ATOM + "category").get("term")
        ref = _one(row, ATOM + "link")
        if set(ref.attrib) != {"href"}:
            raise ValueError("attachment")
        link = ref.get("href")
        date = _one(row, ATOM + "published").text or ""
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", date):
            raise ValueError("date")
        published = datetime.fromisoformat(date)
    else:
        raise ValueError("envelope")
    if not title or len(title) > 160 or "<" in title or ">" in title or cat != TOPIC:
        raise ValueError("filtered")
    desk, url = _link(link or "")
    if not now - timedelta(days=1) <= published <= now or monotonic() >= deadline:
        raise ValueError("window")
    # Keep neither free text nor feed-provided instructions in the model projection.
    return Item(desk, url, published.astimezone(UTC), hashlib.sha256(raw).hexdigest(), TOPIC)


def bulletin(account: str, feeds: list[bytes], checks: dict[tuple[str, str], Check],
             now: datetime, *, previous=(), cost_usd=0) -> dict:
    if not isinstance(account, str) or not account or len(feeds) > 8 or type(cost_usd) is not int or cost_usd != 0:
        raise ValueError("scope")
    deadline = monotonic() + 1
    items = {}
    seen = {entry.url: entry.digest for entry in previous}
    for raw in feeds:
        entry = parse(raw, now, deadline=deadline)
        if seen.setdefault(entry.url, entry.digest) != entry.digest:
            raise ValueError("correction")
        items[entry.digest] = entry
    if len(items) != 2 or {e.desk for e in items.values()} != DESKS.keys():
        raise ValueError("coverage")
    facts, sources = set(), []
    for entry in sorted(items.values(), key=lambda e: e.desk):
        check = checks.get((account, entry.digest))
        if (not check or check.event != EVENT or check.status != "CONFIRMED"
                or check.occurred.tzinfo is None or check.expires.tzinfo is None
                or check.rights != "FIXTURE_FACTS_ONLY" or check.expires <= now
                or check.evidence != "local-" + entry.desk.split(".")[0]
                or check.occurred > entry.published or type(check.lanes) is not int or check.lanes not in (2, 4)):
            raise ValueError("hold")
        facts.add((check.occurred, check.lanes))
        sources.append({**asdict(entry), "published": entry.published.isoformat(),
                        "publisher": DESKS[entry.desk], "basis": check.evidence,
                        "rights": check.rights, "expires": check.expires.isoformat()})
    if len(facts) != 1:
        raise ValueError("conflict")
    occurred, lanes = facts.pop()
    instant = occurred.astimezone(UTC).isoformat()
    key = uuid5(NAMESPACE_URL, f"fixture/{account}/{EVENT}/{instant}")
    return {"event": EVENT, "when": instant, "lanes": lanes, "sources": sources,
            "request_id": str(key), "state": "DRAFT"}
