"""Verify a selected local destination. A vault entry is evidence of the last identity check only."""

from contextlib import contextmanager

import httpx
import keyring
from sqlalchemy import Engine

from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.discovery.config import youtube_config
from factory.backend.discovery.quota import QuotaGuard, QuotaRefused, bucket_status
from factory.backend.services import youtube_channels as channels
from factory.backend.services.publication_attempts import confirmed_destination
from factory.backend.services.youtube_google import GoogleReadOnly, VerificationError
from factory.backend.settings import Settings
from factory.backend.workers.gpu_lock import MutexResult, _make_mutex


class WindowsVault:
    @staticmethod
    def backend():
        from keyring.backends.Windows import WinVaultKeyring

        configured = keyring.get_keyring()
        if not isinstance(configured, WinVaultKeyring):
            raise VerificationError("STORE_UNAVAILABLE")
        return configured

    def read(self, locator: str, user: str) -> str | None:
        try:
            return self.backend().get_password(locator, user)
        except Exception:
            raise VerificationError("STORE_UNAVAILABLE") from None

    def write(self, locator: str, user: str, value: str | None) -> None:
        try:
            store = self.backend()
            if value is None:
                store.delete_password(locator, user)
            else:
                store.set_password(locator, user, value)
        except Exception:
            raise VerificationError("STORE_UNAVAILABLE") from None


@contextmanager
def google_client(client_id, client_secret):
    transport = httpx.HTTPTransport(retries=0, trust_env=False)
    with httpx.Client(transport=transport, timeout=10, trust_env=False, follow_redirects=False) as http:
        yield GoogleReadOnly(client_id, client_secret, http, video_transport=transport)


class ChannelVerification:
    def __init__(self, settings: Settings, engine: Engine, *, vault=None, provider=google_client):
        self.settings = settings
        self.engine = engine
        self.client_id = settings.youtube_oauth_client_id
        self.vault = vault if vault is not None else WindowsVault()
        self.provider = provider

    def locator(self, connection_id: str) -> str:
        # Connection IDs are globally unique. A different desktop client must consent independently.
        return f"AIContentFactory/YouTube/{self.client_id}/{connection_id}"

    def status(self, row: dict) -> dict:
        if not self.client_id:
            return row
        try:
            token = self.vault.read(self.locator(row["id"]), "refresh")
        except VerificationError:
            return {**row, "authorization": "STORE_UNAVAILABLE"}
        return {**row, "authorization": "IDENTITY_VERIFIED" if token else "AUTH_REQUIRED"}

    def verify(self, slug: str, connection_id: str) -> dict:
        with self.engine.connect() as conn:
            account_id = channels._account_id(conn, slug)
            row = channels._view(channels._channel(conn, channels._scope(account_id), connection_id))
        if not row["selected"]:
            raise VerificationError("SELECTION_CHANGED")
        if not self.client_id:
            raise VerificationError("CLIENT_NOT_CONFIGURED")
        with self._exclusive(row["id"]):
            return self._verify_locked(account_id, row)

    @contextmanager
    def _exclusive(self, connection_id: str):
        mutex = _make_mutex("AIContentFactory.YouTube." + connection_id, self.settings)
        try:
            if mutex.acquire(0) is MutexResult.TIMEOUT:
                raise VerificationError("ALREADY_CHECKING")
            try:
                yield
            finally:
                mutex.release()
        finally:
            mutex.close()

    def observe_upload(self, account: str, publication_id: str, video_id: str) -> dict:
        with self.engine.connect() as conn:
            binding = confirmed_destination(conn, account, publication_id, video_id)
        connection_id, channel_id = binding

        def confirm(conn):
            if confirmed_destination(conn, account, publication_id, video_id) != binding:
                raise VerificationError("SELECTION_CHANGED")

        if not self.client_id:
            raise VerificationError("CLIENT_NOT_CONFIGURED")
        with self._exclusive(connection_id):
            with self.engine.connect() as conn:
                confirm(conn)
            quota = self._read_quota(account, "videos.list")
            locator = self.locator(connection_id)
            refresh = self.vault.read(locator, "refresh")
            if not refresh:
                raise VerificationError("AUTH_REQUIRED")
            secret = self.vault.read(f"AIContentFactory/YouTube/{self.client_id}", "desktop-client")
            try:
                with self.provider(self.client_id, secret) as google:
                    access, renewed = google.tokens(refresh)
                    with write_transaction(self.engine) as conn:
                        confirm(conn)
                        if renewed != refresh:
                            self.vault.write(locator, "refresh", renewed)
                    observation = google.video_visibility(access, video_id, channel_id, quota)
            except QuotaRefused:
                raise VerificationError("CHANNEL_QUOTA_EXHAUSTED") from None
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, OSError):
                raise VerificationError("GOOGLE_UNAVAILABLE") from None
            with self.engine.connect() as conn:
                confirm(conn)
            return {"video_id": video_id, "channel_id": channel_id, "checked_at": utcnow().isoformat(), **observation}

    def _read_quota(self, account_id: str, method: str) -> QuotaGuard:
        guard = QuotaGuard(self.engine, youtube_config(self.settings.configs_dir), "OAUTH", account_id=account_id)
        operation = guard.cfg.operations[method]
        with self.engine.connect() as conn:
            bucket = bucket_status(conn, guard.cfg, guard.clock())["buckets"][operation.bucket]
        if bucket["provider_exhausted"] or bucket["left"] < operation.units:
            raise VerificationError("CHANNEL_QUOTA_EXHAUSTED")
        return guard

    def _verify_locked(self, account_id: str, row: dict) -> dict:
        locator = self.locator(row["id"])
        refresh = self.vault.read(locator, "refresh")
        secret = self.vault.read(f"AIContentFactory/YouTube/{self.client_id}", "desktop-client")
        try:
            quota = self._read_quota(account_id, "channels.list")
            with self.provider(self.client_id, secret) as google:
                access, renewed = google.tokens(refresh)
                if not google.owns(access, row["channel_id"], quota):
                    raise VerificationError("CHANNEL_MISMATCH")
        except QuotaRefused:
            raise VerificationError("CHANNEL_QUOTA_EXHAUSTED") from None
        except VerificationError as exc:
            if refresh and exc.code in {"REAUTH_REQUIRED", "CHANNEL_MISMATCH", "SCOPE_MISMATCH"}:
                self.vault.write(locator, "refresh", None)
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, OSError):
            raise VerificationError("GOOGLE_UNAVAILABLE") from None

        # No transaction during consent, exchange or channel lookup. Fence the local selection
        # and vault write together so another request cannot switch the destination between them.
        with write_transaction(self.engine) as conn:
            scope = channels._scope(account_id)
            if not channels._channel(conn, scope, row["id"])["selected"]:
                raise VerificationError("SELECTION_CHANGED")
            if renewed != refresh:
                self.vault.write(locator, "refresh", renewed)
        return {**row, "authorization": "IDENTITY_VERIFIED"}
