from uuid import uuid4
import pytest

from factory.backend.core.ids import hash_payload
from factory.backend.creative.compiler import compile_plan, groups
from factory.backend.creative.contracts import Character, Plan
from pydantic import ValidationError


def person(label, refs):
    return {"id":str(uuid4()),"version":1,"sha256":"0"*64,
            "payload":{"name":label,"person":"fictional","traits":{"iris_pattern":"UNKNOWN"},
                       "references":refs,"consent":None}}


def binding(role, media, digit, duration=None):
    return {"role":role,"media":media,"digest":digit*64,"rights":"OWN","evidence":"Original test material",
            "exclusions":"Never reuse voice","duration_s":duration}


def compile_for(primary,secondary,profile,refs=None,recipe="recipe.ensemble",resolution="720p",ratio="9:16",duration=5):
    ptr=lambda p:{"id":p["id"],"version":p["version"]}
    shot={"scene":"One studio","action":"Exchange a note","camera":"camera.static","light":"light.soft_window",
          "style":"style.cinema","recipe":recipe,"duration":duration,"bindings":refs}
    plan=Plan(name="Example",goal="Show a handover",character=ptr(primary),second_character=ptr(secondary),shots=[shot],
              resolution=resolution,ratio=ratio,language="en",profile=profile)
    return compile_plan(plan,"gaming",primary,[None,None],secondary)


def test_separate_cast_reference_aliases_subset_and_complete_frozen_cards():
    a=person("A",[binding("front","image","a"),binding("motion","video","c",18)])
    b=person("B",[binding("front","image","b"),binding("action","video","d",17)])
    full=compile_for(a,b,"ark25")
    row=full["document"]["shots"][0]
    assert [r["alias"] for r in row["provider_bindings"]]==["@Image 1","@Video 1","@Image 2","@Video 2"]
    assert row["provider_bindings"][2]["character_id"]==b["id"]
    assert "@Image 2 / B (v1) / front [Exclude: Never reuse voice]" in row["prompt"]
    assert "@Image 1 / A (v1) / front [Exclude: Never reuse voice]" in row["prompt"]
    assert "REFERENCE_DURATION_EXCEEDED" in row["warnings"]
    assert all(hash_payload(c["snapshot"])==c["sha256"] for c in full["document"]["cards"].values())
    key=b["id"]+":front:"+("b"*64)
    single=compile_for(a,b,"ark25",[key])
    selected=single["document"]["shots"][0]
    assert len(selected["references"])==1 and selected["references"][0]["digest"]=="b"*64
    assert "REFERENCE_DURATION_EXCEEDED" not in selected["warnings"]
    assert single==compile_for(a,b,"ark25",[key])
    unknown=compile_for(a,b,"gateway_unknown",[key])["document"]["shots"][0]
    assert unknown["camera_status"] == "UNVERIFIED"
    assert unknown["provider_bindings"][0]["alias"] is None and "PROFILE_UNVERIFIED" in unknown["warnings"]
    with pytest.raises(ValueError,match="reference"):
        compile_for(a,b,"ark25",[key.replace(b["id"],str(uuid4()))])


def test_edition_capabilities_are_operation_specific():
    a,b=person("A",[]),person("B",[])
    for profile,expected in [("ark25",False),("ark25flash",True)]:
        result=compile_for(a,b,profile,recipe="recipe.first_last",resolution="4K")
        notes=result["document"]["shots"][0]["warnings"]
        assert ("RESOLUTION_UNSUPPORTED" in notes)==expected
        assert "ADAPTIVE_RATIO_REQUIRED" in notes and "FRAME_BINDINGS_REQUIRED" in notes
    edited=compile_for(a,b,"ark25",recipe="recipe.replace_product",ratio="adaptive")
    assert "EDIT_AUTO_DURATION_REQUIRED" in edited["document"]["shots"][0]["warnings"]
    assert "ADAPTIVE_RATIO_REQUIRED" not in edited["document"]["shots"][0]["warnings"]


def test_unknown_traits_and_role_constraints():
    labels={f["id"] for g in groups for f in g["fields"]}
    assert {"iris_hues","limbal_ring","upper_lid","pores","moles","scars","crow_feet","line_asymmetry","hairline","gait"}<=labels
    p=person("A",[])["payload"]
    assert Character.model_validate(p).traits=={"iris_pattern":"UNKNOWN"}
    for refs in [[binding("voice","image","a")],[binding("first_frame","video","b")],
                 [binding("front","image","a"),binding("front","image","a")]]:
        with pytest.raises(ValidationError):Character.model_validate({**p,"references":refs})


def test_full_and_flash_media_counts_are_independent():
    front_views = [binding("front", "image", format(i, "x")) for i in range(11)]
    actor, other = person("A", front_views), person("B", [])
    for profile, expected in [("ark20", True), ("ark25", False), ("ark25flash", True)]:
        row = compile_for(actor, other, profile)["document"]["shots"][0]
        assert ("IMAGE_COUNT_EXCEEDED" in row["warnings"]) is expected
