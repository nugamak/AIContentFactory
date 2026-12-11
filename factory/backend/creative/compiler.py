"""A deterministic authoring compiler. All inputs are local data, including user text."""
import json
import math
import re
from importlib.resources import files

from factory.backend.core.ids import hash_payload
from .contracts import Plan
from .director import direct_shots
from .provider import PROFILES as profiles, assess, export_bindings


def load_asset(name):
    return json.loads(files(__package__).joinpath(name).read_text(encoding="utf-8"))


catalog = load_asset("catalog.json")
groups = load_asset("identity_fields.json")
cards = {c["id"]: c for c in catalog["cards"]}
trait_ids = {f["id"] for g in groups for f in g["fields"]}
slots = re.compile(r"\{\{([\w.]+)\}\}")


def card_for(identifier, kind):
    card = cards.get(identifier)
    if not card or card["kind"] != kind:
        raise ValueError(f"Unknown {kind} card")
    return card


def actor_facing(actor, camera):
    if actor.facing_deg is None or (actor.x, actor.z) == (camera.x, camera.z):
        return None
    # Adapt Open Story rotTo, wrapA and toward. Actor heading starts at +Z.
    bearing = math.atan2(camera.x - actor.x, camera.z - actor.z)
    delta = bearing - math.radians(actor.facing_deg)
    angle = abs(math.atan2(math.sin(delta), math.cos(delta)))
    if angle < 0.7:
        return "front"
    if angle > 2.4:
        return "back"
    return "side"


def stage_direction(stage, plan, primary, secondary):
    cast = {"primary": plan.character.model_dump(mode="json")}
    names = {"primary": primary["payload"]["name"], "prop": stage.prop_name,
             "camera": "Камера" if plan.language == "ru" else "Camera"}
    if stage.secondary:
        if not secondary:
            raise ValueError("Stage placement requires a secondary character")
        cast["secondary"] = plan.second_character.model_dump(mode="json")
        names["secondary"] = secondary["payload"]["name"]
    target = getattr(stage, stage.focus)
    if target is None or (target.x, target.z) == (stage.camera.x, stage.camera.z):
        raise ValueError("Place the camera and its focus at different points")
    # open-story aimAt, horizontal plane. Zero points towards negative Z.
    yaw = math.atan2(target.x - stage.camera.x, stage.camera.z - target.z)
    layout = stage.model_dump(mode="json", exclude_none=True)
    direction = {"units": "m", "layout": layout, "cast": cast, "yaw_deg": round(math.degrees(yaw), 4)}
    points = [f"{name} ({layout[key]['x']:g}, {layout[key]['z']:g})" for key, name in names.items()]
    heading, focus = ("Расстановка (X, Z в м)", "Цель камеры") if plan.language == "ru" else (
        "Stage placement (X, Z in metres)", "Camera target")
    lines = [f"{heading}: {', '.join(points)}. {focus}: {names[stage.focus]}."]
    facing_text = (
        {"front": "лицом к камере", "back": "спиной к камере", "side": "боком к камере"}
        if plan.language == "ru" else
        {"front": "faces the camera", "back": "has their back to the camera", "side": "is side-on to the camera"}
    )
    cast_labels = names
    if "secondary" in cast and names["primary"] == names["secondary"]:
        primary_label, secondary_label = ("первый персонаж", "второй персонаж") if plan.language == "ru" else (
            "first character", "second character")
        cast_labels = {
            "primary": f"{names['primary']} ({primary_label})",
            "secondary": f"{names['secondary']} ({secondary_label})",
        }
    separator = " — " if plan.language == "ru" else " "
    for role in cast:
        facing = actor_facing(getattr(stage, role), stage.camera)
        if facing:
            lines.append(f"{cast_labels[role]}{separator}{facing_text[facing]}.")
    return direction, " ".join(lines)


def compile_plan(plan: Plan, account, character, consent, secondary=None):
    identity = character["payload"]
    locale = plan.language
    unknown = "Не указано" if locale == "ru" else "Not specified"
    labels = {field["id"]: field[locale] for group in groups for field in group["fields"]}
    traits = ", ".join(f"{labels[key]}: {value}" for key, value in sorted(identity["traits"].items()) if value)
    subject = identity["name"] + (" — " + traits if traits else "")
    identities = [character] + ([secondary] if secondary else [])
    available = [{"character_id":p["id"],"character_version":p["version"],**r}
                for p in identities for r in p["payload"]["references"]]
    compiled = []
    provenance = {}
    def select(identifier, kind):
        c = card_for(identifier, kind)
        provenance[identifier] = {"version":c["version"], "sha256":hash_payload(c), "origin":c["provenance"],
                                  "origin_id":c["origin_id"], "source":catalog["origins"][c["provenance"]],"snapshot":c}
        return c
    if plan.workflow:
        select(plan.workflow, "workflow")
    position = 0
    operations = [card_for(shot.recipe, "recipe")["details"]["operation"] for shot in plan.shots]
    directions = iter(direct_shots(plan, operations, profiles[plan.profile]["numeric_camera"]))
    for index, shot in enumerate(plan.shots, 1):
        lookup = {f"{r['character_id']}:{r['role']}:{r['digest']}":r for r in available}
        if shot.bindings is not None and (len(set(shot.bindings))!=len(shot.bindings) or not set(shot.bindings)<=lookup.keys()):
            raise ValueError("Invalid shot reference")
        bindings = list(lookup.values()) if shot.bindings is None else [lookup[k] for k in shot.bindings]
        provider_map = export_bindings(plan.profile, bindings)
        names = {p["id"]:p["payload"]["name"] for p in identities}
        ref_lines = []
        for ref in provider_map:
            label = ref["alias"] or ref["digest"]
            line = f"{label} / {names[ref['character_id']]} (v{ref['character_version']}) / {ref['role']}"
            if ref["exclusions"]:
                prefix = "Исключить" if locale == "ru" else "Exclude"
                line += f" [{prefix}: {ref['exclusions']}]"
            ref_lines.append(line)
        refs = "; ".join(ref_lines) or unknown
        camera = select(shot.camera, "camera")
        light = select(shot.light, "light")
        style = select(shot.style, "style")
        recipe = select(shot.recipe, "recipe")
        direction = shot.camera_direction or camera["text"][locale]
        cues, director_warnings = next(directions, ({}, []))
        lighting = cues.get("light") or shot.lighting_direction or light["text"][locale]
        look = shot.style_direction or style["text"][locale]
        fields = {"character.identity_summary":subject, "character.body_summary":identity["traits"].get("build") or unknown,
                  "lighting.description":lighting, "style.description":look, "scene.outfit":shot.outfit or unknown,
                  "aspect_ratio":plan.ratio, "duration_s":str(shot.duration), "references.roles":refs,
                  "scene.action":shot.action, "scene.location":shot.scene, "shot.camera_description":direction,
                  "scene.topic":plan.goal, "scene.product":plan.goal, "scene.shot_id":str(index),
                  "scene.change_request":shot.note or unknown}
        text = slots.sub(lambda match: fields[match[1]], recipe["text"][locale])
        instruction = [plan.goal,subject,shot.scene,shot.action,lighting,look,shot.outfit,shot.emotion,shot.dialogue,shot.note,
                       shot.start_pose,shot.end_state,shot.target,shot.preservation,shot.easing,shot.spatial_position]
        if secondary:
            actor = secondary["payload"]
            instruction.append(actor["name"]+" — "+", ".join(f"{labels[k]}: {v}" for k,v in sorted(actor["traits"].items()) if v))
        if bindings:
            instruction.append(refs)
        for setting in ("music","captions"):
            value = getattr(plan,setting)
            if value!="unspecified":
                instruction.append(f"{setting}: {value}")
        status = profiles[plan.profile]["numeric_camera"]
        if status in ("SUPPORTED_FOR_EXPORT","APPROXIMATED"):
            instruction.append(direction)
            if shot.lens_mm is not None:
                instruction.append(f"{shot.lens_mm} mm")
        # A still-image brief exposes motion requests as unsupported, not as applied parameters.
        if status in ("UNSUPPORTED","UNVERIFIED") and "shot.camera_description" in slots.findall(recipe["text"][locale]):
            text = slots.sub(lambda m: (unknown if m[1]=="shot.camera_description" else fields[m[1]]), recipe["text"][locale])
        row = {"number":index, "start_s":position, "end_s":position+shot.duration, "recipe_text":text,
               "prompt":"\n".join([text,*filter(None,instruction),f"{shot.duration} s · {plan.ratio}"]),
               "camera_status":status,"references":bindings,"identity_locked":True}
        operation = recipe["details"]["operation"]
        row["operation"] = operation
        row["provider_bindings"] = provider_map
        if cues:
            row["director"] = {"schema": 1, "mode": "PLANNING_TEXT", "cues": cues}
            row["prompt"] = "\n".join([row["prompt"], *(value for group, value in cues.items() if group != "light")])
        if shot.stage:
            row["stage_plan"], line = stage_direction(shot.stage, plan, character, secondary)
            row["prompt"] += "\n" + line
        row["warnings"] = assess(plan, shot, operation, identities, row["prompt"], bindings) + director_warnings
        for field in recipe["details"].get("requires", []):
            if field in ("target", "preservation", "end_state", "start_pose", "spatial_position") and not getattr(shot, field):
                row["warnings"].append(field.upper()+"_REQUIRED")
        if operation == "image_to_video" and not any(ref["media"] == "image" for ref in bindings):
            row["warnings"].append("IMAGE_REFERENCE_REQUIRED")
        if operation == "multi_character" and not secondary:
            row["warnings"].append("SECOND_CHARACTER_REQUIRED")
        roles = {r["role"] for r in bindings}
        if operation == "first_last" and not {"first_frame","last_frame"} <= roles:
            row["warnings"].append("FRAME_BINDINGS_REQUIRED")
        if operation == "first_last" and plan.profile in ("ark25","ark25flash") and bindings:
            if len(bindings) != 2 or {ref["role"] for ref in bindings} != {"first_frame","last_frame"}:
                row["warnings"].append("EXACT_FRAME_PAIR_REQUIRED")
        if operation in ("extend","motion_reference","edit","transition") and not any(r["media"]=="video" for r in bindings):
            row["warnings"].append("VIDEO_REFERENCE_REQUIRED")
        if plan.profile == "structured_previs":
            camera_plan = {**camera["details"], "direction":direction, "duration":shot.duration}
            overrides = {"lens_mm":shot.lens_mm, "start_pose":shot.start_pose, "end_pose":shot.end_state,
                         "easing":shot.easing, "target":shot.target}
            camera_plan.update({key:value for key,value in overrides.items() if value})
            if shot.sensor and shot.lens_mm and plan.ratio != "adaptive":
                # Spherical-lens adaptation of open-story usedFor/opt. See the bundled license.
                a, b = map(int, plan.ratio.split(":"))
                gate = [min(36, 24*a/b), min(24, 36*b/a)]
                angles = [round(math.degrees(2*math.atan(mm/(2*shot.lens_mm))), 2) for mm in gate]
                camera_plan["optics"] = {"sensor_mm": [36, 24], "active_gate_mm": gate,
                                         "horizontal_fov_deg": angles[0], "vertical_fov_deg": angles[1]}
            row["camera_plan"] = camera_plan
        compiled.append(row)
        position += shot.duration
    # Keep the canonical representation and SHA of plans saved before Director.
    if plan.director is None:
        plan_data = plan.model_dump(mode="json", exclude={"director": True, "shots": {"__all__": {"director"}}})
    else:
        plan_data = plan.model_dump(mode="json")
    for saved in plan_data["shots"]:
        for field in ("scene_id", "sensor", "stage"):
            if saved[field] is None:
                del saved[field]
    data={"schema":1,"compiler":"factory-planner/1","account":account,"plan":plan_data,
          "character":character,"second_character":secondary,"consent":consent,"cards":provenance,"capabilities":profiles[plan.profile],
          "local_inference_cost":0,"provider_estimate":None,
          "duration_s":position,"shots":compiled,"external_calls":False,"publication_authorized":False}
    return {"document":data,"sha256":hash_payload(data)}
