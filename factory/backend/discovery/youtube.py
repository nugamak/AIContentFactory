"""YouTube Data API v3 SourceProvider: search + metadata only (spec §29, §29A).

* Official API only: search.list, videos.list, channels.list, playlistItems.list.
  No scraping, no unofficial endpoint, no download, no yt-dlp.
* The API key travels in the ``X-Goog-Api-Key`` header, never in a URL, so it
  cannot end up in an access log, an error message or a stored link. It is
  read from Windows Credential Manager or YOUTUBE_API_KEY at request time.
* Every request is booked in the quota ledger before it is sent (quota.py).
* One request = one HTTP GET; the transport does not retry. A failed run is
  retried by the job queue, which books its quota again.
* Errors become Factory codes and Factory wording; the provider's own error
  text is never stored or shown (it is untrusted and may echo request data).
* The fixture transport serves a local JSON dataset instead of the network,
  for tests, CI and demos without a key. Runs record which one they used.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from factory.backend.ai.providers import CredentialSource, credential_source, read_credential
from factory.backend.discovery.config import YouTubeConfig
from factory.backend.discovery.provider import (
    ChannelInfo,
    ProviderError,
    SearchHit,
    SearchPage,
    SearchQuery,
    SourceProvider,
    VideoMetadata,
    VideoStats,
)
from factory.backend.discovery.quota import QuotaGuard, Ticket

CREDENTIAL_ID = "youtube"                       # keyring user "youtube_api_key"
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
PLAYLIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
PAGE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
THUMBNAIL_HOSTS = frozenset({"i.ytimg.com"})
# The whole URL, not just its host: a parser trick (backslash, userinfo, port) cannot slip another host past
# the browser. Path: /vi/<this video's ID>/<file>, optional plain query.
THUMBNAIL_RE = re.compile(r"^https://i\.ytimg\.com/vi(?:_webp)?/([A-Za-z0-9_-]{11})/[A-Za-z0-9_.-]{1,64}"
                          r"(?:\?[A-Za-z0-9_=&%.-]{0,200})?$")
ISO_DURATION_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
MAX_TITLE, MAX_DESCRIPTION, MAX_TAGS, MAX_TAG = 300, 5000, 30, 80
BATCH = 50


@dataclass(frozen=True)
class Response:
    status: int
    body: Any


class TransportNotSent(Exception):
    """The request provably never left the machine (no connection)."""


class TransportBroken(Exception):
    """Sent, but no usable answer (timeout, connection lost). Quota may have been charged."""


class Transport(Protocol):
    def get(self, method: str, params: dict[str, str]) -> Response: ...


class HttpTransport:
    def __init__(self, base_url: str, env_var: str, *, timeout_s: float = 20.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.env_var = env_var
        self.timeout = httpx.Timeout(timeout_s, connect=10.0)
        self._transport = transport

    def get(self, method: str, params: dict[str, str]) -> Response:
        key = read_credential(CREDENTIAL_ID, self.env_var)
        if not key:
            raise ProviderError("NO_CREDENTIAL", "No YouTube API key is configured.")
        try:
            with httpx.Client(transport=self._transport or httpx.HTTPTransport(retries=0), timeout=self.timeout,
                              follow_redirects=False) as client:
                r = client.get(f"{self.base_url}/{method}", params=params,
                               headers={"X-Goog-Api-Key": key, "Accept": "application/json"})
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise TransportNotSent(type(exc).__name__) from None
        except httpx.HTTPError as exc:
            raise TransportBroken(type(exc).__name__) from None
        finally:
            del key
        try:
            body = r.json()
        except ValueError:
            body = None
        return Response(r.status_code, body)


class FixtureTransport:
    """Answers like the API from a local JSON dataset (tests, CI, demos). Never touches the network.

    Dataset: {"videos": {id: video resource}, "channels": {id: channel resource},
    "search": {query (lower case) or "*": [video ids]}, "uploads": {playlist id: [video ids]},
    "errors": {query: {"status": int, "reason": str}}}.
    """

    def __init__(self, path: Path) -> None:
        self.data = json.loads(path.read_text(encoding="utf-8"))

    def get(self, method: str, params: dict[str, str]) -> Response:
        if method == "search":
            q = params.get("q", "").lower()
            error = self.data.get("errors", {}).get(q)
            if error:
                return Response(error["status"], {"error": {"code": error["status"],
                                                            "errors": [{"reason": error["reason"]}]}})
            ids = self.data["search"].get(q, self.data["search"].get("*", []))
            size = int(params.get("maxResults", "5"))
            start = int(params.get("pageToken", "0") or 0)
            page = ids[start:start + size]
            body: dict[str, Any] = {"items": [{"id": {"kind": "youtube#video", "videoId": v}} for v in page]}
            if start + size < len(ids):
                body["nextPageToken"] = str(start + size)
            return Response(200, body)
        if method == "videos":
            wanted = params["id"].split(",")
            return Response(200, {"items": [self.data["videos"][v] for v in wanted if v in self.data["videos"]]})
        if method == "channels":
            wanted = params["id"].split(",")
            return Response(200, {"items": [self.data["channels"][c] for c in wanted if c in self.data["channels"]]})
        if method == "playlistItems":
            ids = self.data.get("uploads", {}).get(params["playlistId"])
            if ids is None:
                return Response(404, {"error": {"code": 404, "errors": [{"reason": "playlistNotFound"}]}})
            size = int(params.get("maxResults", "5"))
            items = [{"contentDetails": {"videoId": v, "videoPublishedAt": self.data["videos"].get(v, {})
                                         .get("snippet", {}).get("publishedAt")}} for v in ids[:size]]
            return Response(200, {"items": items})
        return Response(404, {"error": {"code": 404, "errors": [{"reason": "notFound"}]}})


def credential_state(cfg: YouTubeConfig, fixture: Path | None) -> str:
    """FIXTURE, KEYRING, ENVIRONMENT, NONE or UNAVAILABLE. Never the key."""
    if fixture is not None:
        return "FIXTURE"
    source = credential_source(CREDENTIAL_ID, cfg.api.env_var)
    return source.value


def has_credential(state: str) -> bool:
    return state in ("FIXTURE", CredentialSource.KEYRING.value, CredentialSource.ENVIRONMENT.value)


# -- parsing helpers: everything from the API is untrusted -------------------------------


def parse_duration_us(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    m = ISO_DURATION_RE.fullmatch(value)
    if not m or value in ("P", "PT"):
        return None
    days, hours, minutes, seconds = (int(x) if x else 0 for x in m.groups())
    return ((days * 24 + hours) * 3600 + minutes * 60 + seconds) * 1_000_000


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else None


def parse_count(value: Any) -> int | None:
    """The API sends counts as strings; absent or hidden = None (not reported), never 0."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.isdigit() and len(value) <= 19:
        return int(value)
    return None


def clean_text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = "".join(ch for ch in value if ch in "\n\t" or ord(ch) >= 32).strip()
    return text[:limit] or None


def thumbnail(snippet: dict[str, Any], video_id: str | None = None) -> str | None:
    """The official thumbnail URL of this video, or None. Only exact i.ytimg.com shapes pass."""
    thumbs = snippet.get("thumbnails") if isinstance(snippet.get("thumbnails"), dict) else {}
    for size in ("medium", "high", "default"):
        url = (thumbs.get(size) or {}).get("url") if isinstance(thumbs.get(size), dict) else None
        if not isinstance(url, str) or len(url) > 300:
            continue
        match = THUMBNAIL_RE.fullmatch(url)
        if match and (video_id is None or match.group(1) == video_id) and urlsplit(url).hostname in THUMBNAIL_HOSTS:
            return url
    return None


def _bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in ("true", "false"):
        return value == "true"
    return None


def parse_video(item: dict[str, Any]) -> VideoMetadata | None:
    vid = item.get("id")
    if not isinstance(vid, str) or not VIDEO_ID_RE.fullmatch(vid):
        return None
    sn = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
    cd = item.get("contentDetails") if isinstance(item.get("contentDetails"), dict) else {}
    st = item.get("statistics") if isinstance(item.get("statistics"), dict) else {}
    ss = item.get("status") if isinstance(item.get("status"), dict) else {}
    channel_id = sn.get("channelId") if isinstance(sn.get("channelId"), str) and CHANNEL_ID_RE.fullmatch(sn["channelId"]) else None
    tags = tuple(t for t in (clean_text(x, MAX_TAG) for x in (sn.get("tags") or [])[:MAX_TAGS]) if t) \
        if isinstance(sn.get("tags"), list) else ()
    live = sn.get("liveBroadcastContent") if sn.get("liveBroadcastContent") in ("none", "live", "upcoming") else None
    return VideoMetadata(
        external_id=vid, title=clean_text(sn.get("title"), MAX_TITLE),
        description=clean_text(sn.get("description"), MAX_DESCRIPTION), channel_id=channel_id,
        channel_title=clean_text(sn.get("channelTitle"), 200), published_at=parse_time(sn.get("publishedAt")),
        duration_us=parse_duration_us(cd.get("duration")), views=parse_count(st.get("viewCount")),
        likes=parse_count(st.get("likeCount")), comments=parse_count(st.get("commentCount")), tags=tags,
        category_id=clean_text(sn.get("categoryId"), 8), default_language=clean_text(sn.get("defaultLanguage"), 16),
        default_audio_language=clean_text(sn.get("defaultAudioLanguage"), 16), live_broadcast_content=live,
        thumbnail_url=thumbnail(sn, vid), license=ss.get("license") if ss.get("license") in ("youtube", "creativeCommon") else None,
        embeddable=_bool(ss.get("embeddable")), made_for_kids=_bool(ss.get("madeForKids")),
        definition=cd.get("definition") if cd.get("definition") in ("hd", "sd") else None,
        caption=_bool(cd.get("caption")),
    )


def parse_channel(item: dict[str, Any]) -> ChannelInfo | None:
    cid = item.get("id")
    if not isinstance(cid, str) or not CHANNEL_ID_RE.fullmatch(cid):
        return None
    sn = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
    st = item.get("statistics") if isinstance(item.get("statistics"), dict) else {}
    cd = item.get("contentDetails") if isinstance(item.get("contentDetails"), dict) else {}
    uploads = ((cd.get("relatedPlaylists") or {}) if isinstance(cd.get("relatedPlaylists"), dict) else {}).get("uploads")
    hidden = st.get("hiddenSubscriberCount") is True
    return ChannelInfo(
        channel_id=cid, title=clean_text(sn.get("title"), 200),
        subscribers=None if hidden else parse_count(st.get("subscriberCount")),
        views=parse_count(st.get("viewCount")), videos=parse_count(st.get("videoCount")),
        uploads_playlist_id=uploads if isinstance(uploads, str) and PLAYLIST_ID_RE.fullmatch(uploads) else None,
    )


# -- errors ---------------------------------------------------------------------------------

_QUOTA_REASONS = frozenset({"quotaExceeded", "dailyLimitExceeded"})
_RATE_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})
_KEY_REASONS = frozenset({"keyInvalid", "keyExpired", "API_KEY_INVALID"})


def error_reason(body: Any) -> str | None:
    try:
        reason = body["error"]["errors"][0]["reason"]
    except (TypeError, KeyError, IndexError):
        return None
    return reason[:40] if isinstance(reason, str) and re.fullmatch(r"[A-Za-z_]{1,40}", reason) else None


def classify_error(status: int, reason: str | None) -> ProviderError:
    if reason in _QUOTA_REASONS:
        return ProviderError("PROVIDER_QUOTA_EXHAUSTED", "YouTube says the project's daily quota is used up.",
                             http_status=status, reason=reason)
    if reason in _RATE_REASONS or status == 429:
        return ProviderError("RATE_LIMITED", "YouTube asked to slow down; the run will be retried.", transient=True,
                             http_status=status, reason=reason)
    if reason in _KEY_REASONS or status == 401:
        return ProviderError("INVALID_CREDENTIAL", "YouTube rejected the API key.", http_status=status, reason=reason)
    if status == 403:
        return ProviderError("FORBIDDEN", "YouTube refused the request (is the YouTube Data API enabled for this key?).",
                             http_status=status, reason=reason)
    if status >= 500:
        return ProviderError("UNAVAILABLE", "YouTube is not answering properly right now; the run will be retried.",
                             transient=True, http_status=status, reason=reason)
    return ProviderError("BAD_REQUEST", f"YouTube rejected the request (HTTP {status}).", http_status=status,
                         reason=reason)


def _batches(ids: Iterable[str], size: int = BATCH) -> Iterable[list[str]]:
    chunk: list[str] = []
    for value in ids:
        chunk.append(value)
        if len(chunk) == size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


class YouTubeProvider(SourceProvider):
    provider = "YOUTUBE"

    def __init__(self, cfg: YouTubeConfig, transport: Transport) -> None:
        self.cfg = cfg
        self.transport = transport

    # -- one request, booked and settled ---------------------------------------------------

    def _call(self, quota: QuotaGuard, operation: str, method: str, params: dict[str, str],
              *, missing_ok: bool = False) -> dict[str, Any] | None:
        with quota.request(operation) as ticket:
            return self._send(ticket, method, params, missing_ok)

    def _send(self, ticket: Ticket, method: str, params: dict[str, str], missing_ok: bool) -> dict[str, Any] | None:
        try:
            response = self.transport.get(method, params)
        except TransportNotSent:
            ticket.settle("NOT_SENT")
            raise ProviderError("NOT_CONNECTED", "Could not connect to YouTube; the run will be retried.",
                                transient=True) from None
        except TransportBroken:
            ticket.settle("ERROR")
            raise ProviderError("TRANSPORT", "The connection to YouTube broke; the run will be retried.",
                                transient=True) from None
        except ProviderError as exc:                       # no key: nothing was sent
            ticket.settle("NOT_SENT")
            raise exc from None
        reason = error_reason(response.body)
        if response.status == 200 and isinstance(response.body, dict):
            ticket.settle("OK", http_status=200)
            return response.body
        if response.status == 404 and missing_ok:
            ticket.settle("OK", http_status=404, reason=reason)
            return None
        error = classify_error(response.status, reason)
        ticket.settle("QUOTA_EXCEEDED" if error.code == "PROVIDER_QUOTA_EXHAUSTED" else "ERROR",
                      http_status=response.status, reason=reason)
        if response.status == 200:
            raise ProviderError("BAD_RESPONSE", "YouTube's answer was not readable.", transient=True, http_status=200)
        raise error

    # -- SourceProvider -------------------------------------------------------------------------

    def search(self, query: SearchQuery, page_token: str | None, quota: QuotaGuard) -> SearchPage:
        params = {"part": "id", "type": "video", "q": query.text, "order": query.order,
                  "maxResults": str(min(query.max_results, self.cfg.limits.max_results_per_page)),
                  "safeSearch": "moderate"}
        if query.language:
            params["relevanceLanguage"] = query.language
        if query.region:
            params["regionCode"] = query.region
        if query.published_after is not None:
            params["publishedAfter"] = query.published_after.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if query.duration != "any":
            params["videoDuration"] = query.duration
        if page_token:
            params["pageToken"] = page_token
        body = self._call(quota, "search.list", "search", params) or {}
        hits: list[SearchHit] = []
        for item in body.get("items", []) if isinstance(body.get("items"), list) else []:
            vid = ((item or {}).get("id") or {}).get("videoId") if isinstance(item, dict) else None
            if isinstance(vid, str) and VIDEO_ID_RE.fullmatch(vid):
                hits.append(SearchHit(vid, len(hits)))
        token = body.get("nextPageToken")
        return SearchPage(tuple(hits), token if isinstance(token, str) and PAGE_TOKEN_RE.fullmatch(token) else None)

    def videos(self, ids: list[str], quota: QuotaGuard) -> dict[str, VideoMetadata]:
        out: dict[str, VideoMetadata] = {}
        for chunk in _batches(dict.fromkeys(i for i in ids if VIDEO_ID_RE.fullmatch(i))):
            body = self._call(quota, "videos.list", "videos",
                              {"part": "snippet,contentDetails,statistics,status", "id": ",".join(chunk),
                               "maxResults": str(BATCH)}) or {}
            for item in body.get("items", []) if isinstance(body.get("items"), list) else []:
                video = parse_video(item) if isinstance(item, dict) else None
                if video is not None and video.external_id in chunk:
                    out[video.external_id] = video
        return out

    def channels(self, ids: list[str], quota: QuotaGuard) -> dict[str, ChannelInfo]:
        out: dict[str, ChannelInfo] = {}
        for chunk in _batches(dict.fromkeys(i for i in ids if CHANNEL_ID_RE.fullmatch(i))):
            body = self._call(quota, "channels.list", "channels",
                              {"part": "snippet,statistics,contentDetails", "id": ",".join(chunk),
                               "maxResults": str(BATCH)}) or {}
            for item in body.get("items", []) if isinstance(body.get("items"), list) else []:
                channel = parse_channel(item) if isinstance(item, dict) else None
                if channel is not None and channel.channel_id in chunk:
                    out[channel.channel_id] = channel
        return out

    def recent_uploads(self, channel: ChannelInfo, limit: int, quota: QuotaGuard) -> list[VideoStats]:
        if not channel.uploads_playlist_id or limit <= 0:
            return []
        body = self._call(quota, "playlistItems.list", "playlistItems",
                          {"part": "contentDetails", "playlistId": channel.uploads_playlist_id,
                           "maxResults": str(min(limit, BATCH))}, missing_ok=True)
        ids: list[str] = []
        for item in (body or {}).get("items", []) if isinstance((body or {}).get("items"), list) else []:
            vid = ((item or {}).get("contentDetails") or {}).get("videoId") if isinstance(item, dict) else None
            if isinstance(vid, str) and VIDEO_ID_RE.fullmatch(vid):
                ids.append(vid)
        stats = self.videos(ids, quota)
        return [VideoStats(v.external_id, v.published_at, v.views) for v in stats.values()]

    def canonical_url(self, external_id: str) -> str:
        if not VIDEO_ID_RE.fullmatch(external_id):
            raise ValueError("not a YouTube video ID")
        return f"https://www.youtube.com/watch?v={external_id}"

    def normalize_id(self, value: str) -> str | None:
        return normalize_youtube_id(value)


def normalize_youtube_id(value: str) -> str | None:
    """A video ID from an ID or a youtube.com / youtu.be URL (watch, shorts, embed, live). Else None."""
    value = (value or "").strip()
    if VIDEO_ID_RE.fullmatch(value):
        return value
    try:
        parts = urlsplit(value if "://" in value else f"https://{value}")
    except ValueError:
        return None
    host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("music.")
    candidate: str | None = None
    if host == "youtu.be":
        candidate = parts.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        segments = [s for s in parts.path.split("/") if s]
        if segments[:1] == ["watch"]:
            query = dict(p.split("=", 1) for p in parts.query.split("&") if "=" in p)
            candidate = query.get("v")
        elif len(segments) >= 2 and segments[0] in ("shorts", "embed", "live", "v"):
            candidate = segments[1]
    return candidate if candidate and VIDEO_ID_RE.fullmatch(candidate) else None


def build_provider(cfg: YouTubeConfig, fixture: Path | None) -> YouTubeProvider:
    transport: Transport = FixtureTransport(fixture) if fixture is not None else HttpTransport(cfg.api.base_url,
                                                                                                cfg.api.env_var)
    return YouTubeProvider(cfg, transport)
