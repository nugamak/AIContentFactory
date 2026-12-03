"""Documented provider limits and the stricter offline Factory profile."""
from collections.abc import Mapping

MAX_BYTES = 16 * 1024**2
MAX_CAPTION = 120

# Options cover only fields that the local adapter actually serializes.
_SETTINGS = {
    "X": {"reply_settings": ["following", "mentionedUsers"]},
    "YOUTUBE": {"privacyStatus": ["private"]},
    "INSTAGRAM": {"share_to_feed": ["true", "false"]},
    "TIKTOK": {"privacy_level": ["SELF_ONLY", "PUBLIC_TO_EVERYONE"]},
    "THREADS": {"is_made_with_ai": ["true"]},
    "BLUESKY": {"lang": ["ru", "en"]},
}
# Time bounds in microseconds; account-dependent limits need separate live evidence.
_DURATION = {
    "X": (500_000, 1_200_000_000), "INSTAGRAM": (3_000_000, 900_000_000),
    "TIKTOK": (1, 180_000_000), "THREADS": (1, 300_000_000),
}
_DOCS = {
    "X": ("CHUNKED", "OAUTH2_PKCE", "ACCOUNT_AUDIENCE", "POST_ID",
          "https://docs.x.com/x-api/media/quickstart/best-practices"),
    "YOUTUBE": ("RESUMABLE", "OAUTH2_CHANNEL_UPLOAD", "PRIVATE", "VIDEO_ID_AND_CHANNEL",
                "https://developers.google.com/youtube/v3/docs/videos/insert"),
    "INSTAGRAM": ("PUBLIC_URL", "INSTAGRAM_LOGIN_PROFESSIONAL", "ACCOUNT_AUDIENCE", "PUBLISHED_MEDIA_ID",
                  "https://developers.facebook.com/documentation/instagram-platform/content-publishing"),
    "TIKTOK": ("FILE_UPLOAD", "OAUTH2_CREATOR_INFO", "CREATOR_SELECTED", "FINAL_POST_ID_IF_AVAILABLE",
               "https://developers.tiktok.com/doc/content-posting-api-reference-direct-post"),
    "THREADS": ("PUBLIC_URL", "THREADS_USER_ACCESS", "ACCOUNT_AUDIENCE", "PUBLISHED_THREADS_ID",
                "https://developers.facebook.com/documentation/threads/posts"),
    "BLUESKY": ("PDS_BLOB", "ATP_OAUTH_DPOP", "PUBLIC", "AT_URI_AND_CID",
                "https://bsky.network/docs/about-bluesky-content/video/"),
}


def policy(platform: str) -> dict:
    transport, auth, visibility, receipt, url = _DOCS[platform]
    low, high = _DURATION.get(platform, (1, None))
    return {
        "mode": "MOCK_ONLY",
        "mock": {"max_bytes": MAX_BYTES, "max_caption_chars": MAX_CAPTION, "mime": "video/mp4",
                 "codec": "h264", "audio_codec": "aac", "min_duration_us": low, "max_duration_us": high,
                 "settings": _SETTINGS[platform]},
        "live": {"transport": transport, "auth": auth, "visibility": visibility, "external_receipt": receipt,
                 "media_requirements": "RECHECK_PLATFORM_AND_ACCOUNT", "quota": "UNKNOWN",
                 "cost": "UNKNOWN", "docs": url},
    }


def validate_settings(platform: str, settings: object) -> bool:
    if platform not in _SETTINGS or not isinstance(settings, dict):
        return False
    allowed = _SETTINGS[platform]
    return all(key in allowed and isinstance(value, str) and value in allowed[key] for key, value in settings.items())


def validate_media_profile(platform: str, media_info: object, size_bytes: int) -> bool:
    """Consume render._checked's ffprobe evidence after the caller checks the exact approved bytes."""
    if platform not in _DOCS or not isinstance(media_info, Mapping) or type(size_bytes) is not int:
        return False
    if not 0 < size_bytes <= MAX_BYTES:
        return False
    format_name = media_info.get("format_name")
    if (not isinstance(format_name, str) or "mp4" not in format_name.split(",")
            or media_info.get("video_codec") != "h264" or media_info.get("audio_codec") != "aac"):
        return False
    duration, width, height, fps = (media_info.get(key) for key in ("duration_us", "width", "height", "fps"))
    if any(type(v) is not int or v <= 0 for v in (duration, width, height, fps)):
        return False
    low, high = _DURATION.get(platform, (1, None))
    if duration < low or (high is not None and duration > high):
        return False
    if platform in ("INSTAGRAM", "THREADS", "TIKTOK") and not 23 <= fps <= 60:
        return False
    if platform == "TIKTOK":
        return 360 <= min(width, height) and max(width, height) <= 4096
    if platform in ("INSTAGRAM", "THREADS"):
        return width <= 1920 and height <= width * 100 and width <= height * 10
    if platform == "X":
        return height <= width * 3 and width <= height * 3
    return True
