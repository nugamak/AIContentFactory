"""Contextual bilingual shot direction for Factory's local planning exports."""
from .contracts import Plan

_DRAFTS = {"structured_previs", "text_brief", "image_brief"}
_STRENGTH = {
    "subtle": ("Optional refinement", "Необязательное уточнение"),
    "standard": ("Direction", "Указание режиссёра"),
    "strong": ("Prioritize in this shot", "Приоритет для кадра"),
}
_SIDE = {
    "left": ("left", "слева"),
    "right": ("right", "справа"),
    "front": ("front", "спереди"),
    "back": ("back", "сзади"),
}


def direct_shots(plan: Plan, operations: list[str], camera_support: str):
    """Emit directions, while preserving continuity only across explicitly linked shots."""
    if plan.director is None or not plan.director.enabled:
        return
    lang = int(plan.language == "ru")
    settings = plan.director
    disabled = set(settings.disabled)
    previous_scene = None
    axis = light_side = light_source = anchor = None
    for shot, operation in zip(plan.shots, operations, strict=True):
        ctx = shot.director
        linked = ctx is not None and ctx.continues_scene and previous_scene == shot.scene
        if not linked:
            axis = light_side = light_source = anchor = None
        previous_scene = shot.scene
        cues: dict[str, str] = {}
        warnings: list[str] = []

        def cue(group: str, en: str, ru: str):
            cues[group] = (en, ru)[lang]

        if ctx is None or disabled == {"camera", "frame", "light", "performance", "edit", "world"}:
            yield cues, warnings
            continue
        if plan.profile not in _DRAFTS:
            yield cues, ["DIRECTOR_PROFILE_UNVERIFIED"]
            continue
        still = operation == "still" or plan.profile == "image_brief"
        if ctx.continues_scene and not linked:
            warnings.append("DIRECTOR_SCENE_LINK_UNAVAILABLE")
        if "camera" not in disabled:
            camera_parts = []
            if ctx.axis:
                requested = ctx.axis.rsplit("_", 1)[-1]
                reestablish = ctx.axis.startswith("reestablish_")
                if axis and axis != requested and not reestablish:
                    warnings.append("DIRECTOR_AXIS_CONFLICT")
                else:
                    axis = requested
                if reestablish and not still:
                    camera_parts.append((
                        "Show a neutral angle before establishing the new eyelines.",
                        "Покажите нейтральный ракурс, затем заново установите направления взглядов.",
                    )[lang])
            if axis:
                side = _SIDE[axis][lang]
                camera_parts.append((
                    f"Stay {side} of the action axis and preserve each person's screen direction.",
                    f"Сохраняйте позицию {side} от оси действия и экранное направление каждого персонажа.",
                )[lang])
            if ctx.move_cue and not still and camera_support != "UNSUPPORTED":
                if shot.camera == "camera.static" or shot.camera_direction:
                    warnings.append("DIRECTOR_CAMERA_CUE_CONFLICT")
                else:
                    camera_parts.append((
                        f"Let this event trigger the chosen camera move: {ctx.move_cue}. Start from rest and settle after the event.",
                        f"Свяжите выбранное движение камеры с событием: {ctx.move_cue}. Начните из покоя и плавно остановитесь после события.",
                    )[lang])
            if camera_parts:
                cues["camera"] = " ".join(camera_parts)

        if "frame" not in disabled and ctx.focal_subject:
            cue("frame",
                f"Keep the viewer's attention on {ctx.focal_subject}; subordinate other details in the composition.",
                f"Сосредоточьте внимание на элементе «{ctx.focal_subject}», а остальные детали подчините композиции.")
        if "light" not in disabled:
            if linked and ((light_side and ctx.light_side and light_side != ctx.light_side)
                           or (light_source and ctx.light_source and light_source != ctx.light_source)):
                warnings.append("DIRECTOR_LIGHT_CONFLICT")
            elif not shot.lighting_direction:
                light_source = ctx.light_source or light_source
                light_side = ctx.light_side or light_side
            if shot.lighting_direction:
                if linked or ctx.light_source or ctx.light_side:
                    warnings.append("DIRECTOR_LIGHT_OVERRIDE")
                # The free-form override is opaque. It cannot certify continuity into the next shot.
                light_source = light_side = None
            else:
                if light_side and not light_source:
                    warnings.append("DIRECTOR_LIGHT_SOURCE_REQUIRED")
                if light_source:
                    position = (" on the " + light_side) if light_side else ""
                    position_ru = (" " + _SIDE[light_side][1]) if light_side else ""
                    cue("light", f"Use {light_source}{position} as the visible reason for the key light.",
                        f"Обоснуйте рисующий свет источником «{light_source}»{position_ru}.")

        if "performance" not in disabled and not still and ctx.animate_performance:
            if shot.dialogue and shot.duration >= 3:
                cue("performance", "Leave room for a breath before the line; let the face respond to what is being said.",
                    "Оставьте место для вдоха перед репликой; мимика должна реагировать на смысл слов.")
            elif shot.duration >= 3:
                cue("performance", "Let a small adjustment in posture and a natural blink interrupt the held pose.",
                    "Пусть небольшая смена позы и естественное моргание прервут неподвижность.")
        if "edit" not in disabled and not still and ctx.hold_after_line and shot.dialogue:
            if shot.duration < 3:
                warnings.append("DIRECTOR_EDIT_HOLD_TOO_SHORT")
            else:
                cue("edit", "Let the reaction begin after the last word; cut only once it reads.",
                    "После последнего слова покажите начало реакции и режьте только когда она считывается.")
        if "world" not in disabled:
            if anchor and ctx.world_anchor and anchor != ctx.world_anchor:
                warnings.append("DIRECTOR_WORLD_CONFLICT")
            else:
                anchor = ctx.world_anchor or anchor
            if anchor:
                cue("world", f"Use {anchor} as a fixed spatial reference; preserve positions of the surrounding props.",
                    f"Используйте ориентир «{anchor}» как неподвижную точку и сохраняйте положение окружающих предметов.")
        if cues:
            label = _STRENGTH[settings.strength][lang]
            cues = {group: f"{label} · {value}" for group, value in cues.items()}
        yield cues, warnings
