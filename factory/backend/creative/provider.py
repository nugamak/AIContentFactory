"""Planning profiles only. Documentation describes model capabilities, not a working connection."""
MODEL_LIST = "https://docs.byteplus.com/en/docs/modelark/model-list"
TUTORIAL = "https://docs.byteplus.com/en/docs/ModelArk/seedance-2-5"

COMMON = {"numeric_camera": "APPROXIMATED", "inference": "UNAVAILABLE", "price": None,
          "text_limit": None, "verified_at": "2026-11-26", "source": MODEL_LIST}
PROFILES = {
    "structured_previs":{"numeric_camera":"SUPPORTED_FOR_EXPORT","inference":"UNAVAILABLE"},
    "text_brief":{"numeric_camera":"APPROXIMATED","inference":"UNAVAILABLE"},
    "image_brief":{"numeric_camera":"UNSUPPORTED","inference":"UNAVAILABLE"},
    "ark20":{**COMMON,"provider":"BytePlus ModelArk","model":"dreamina-seedance-2-0-260128",
             "image_count":9, "video_count":3, "audio_count":3, "total_count":15,
             "duration":[4,15],"resolutions":["480p","720p","1080p","4K"]},
    "ark25":{**COMMON,"provider":"BytePlus ModelArk","model":"dreamina-seedance-2-5-260628",
             "duration":[4,30],"resolutions":["480p","720p","1080p","4K"],"image_count":30,"audio_count":10,"total_count":50,"video_count":10,"video_total_s":30},
    "ark25flash":{**COMMON,"provider":"BytePlus ModelArk","model":"dreamina-seedance-2-5-flash-261115",
             "duration":[4,30],"resolutions":["480p","720p"],"image_count":10,"audio_count":5,"total_count":20,"video_count":5,"video_total_s":30},
    "dreamina_ui":{"numeric_camera":"APPROXIMATED","inference":"UNAVAILABLE","provider":"Dreamina UI","model":None},
    "gateway_unknown":{"numeric_camera":"UNVERIFIED","inference":"UNAVAILABLE","provider":"Unverified gateway","model":None},
}


def export_bindings(profile, bindings):
    """Aliases exist only in the selected provider's output, never in saved reference keys."""
    counts = {}
    result = []
    for ref in bindings:
        media = ref["media"]
        counts[media] = counts.get(media, 0) + 1
        alias = None
        if profile in ("ark25", "ark25flash") and media in ("image", "video"):
            alias = f"@{media.title()} {counts[media]}"
        result.append({**ref, "alias":alias})
    return result


def assess(plan, shot, operation, identities, prompt, bindings):
    profile = PROFILES[plan.profile]
    warnings = []
    if plan.profile in ("dreamina_ui","gateway_unknown"):
        warnings.append("PROFILE_UNVERIFIED")
    if plan.profile.startswith("ark"):
        if plan.resolution not in profile["resolutions"]:
            warnings.append("RESOLUTION_UNSUPPORTED")
        lo,hi=profile["duration"]
        if not lo <= shot.duration <= hi:
            warnings.append("DURATION_UNSUPPORTED")
        if plan.profile in ("ark25","ark25flash") and operation in ("image_to_video","first_last","edit","extend") and plan.ratio != "adaptive":
            warnings.append("ADAPTIVE_RATIO_REQUIRED")
        if operation == "still":
            warnings.append("STILL_MODEL_REQUIRED")
        if any(r.get("depicts_real_person") for r in bindings) or any(person["payload"]["person"]=="real" and any(r["character_id"]==person["id"] and r["media"] in ("image","video") for r in bindings) for person in identities):
            warnings.append("PORTRAIT_PROVIDER_AUTHORIZATION_REQUIRED")
        if operation in ("transition","multi_character") or (plan.profile=="ark20" and operation in ("edit","extend")):
            warnings.append("MODE_UNVERIFIED")
        if profile["text_limit"] is None:
            warnings.append("TEXT_LIMIT_UNVERIFIED")
        if len(prompt)>16000:
            warnings.append("LONG_DRAFT_REVIEW")
        refs=[r for r in bindings if r["media"]=="video"]
        if operation=="edit" and plan.profile in ("ark25","ark25flash"):
            warnings.append("EDIT_AUTO_DURATION_REQUIRED")
        for media in ("image", "audio"):
            if sum(ref["media"] == media for ref in bindings) > profile[media+"_count"]:
                warnings.append(media.upper()+"_COUNT_EXCEEDED")
        if len(bindings) > profile["total_count"]:
            warnings.append("REFERENCE_COUNT_EXCEEDED")
        if len(refs) > profile["video_count"]:
            warnings.append("VIDEO_COUNT_EXCEEDED")
        if "video_total_s" in profile:
            if any(r["duration_s"] is None for r in refs): warnings.append("REFERENCE_DURATION_UNKNOWN")
            elif sum(r["duration_s"] for r in refs)>profile["video_total_s"]: warnings.append("REFERENCE_DURATION_EXCEEDED")
    return warnings
