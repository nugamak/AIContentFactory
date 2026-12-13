from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{0,79}$")]
VoiceProfile = Literal["espeak-ru/1", "espeak-en-us/1", "piper-denis-ru/1", "piper-joe-en-us/1"]


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Pointer(Document):
    id: UUID
    version: int = Field(ge=1)


class Reference(Document):
    role: Literal["front", "three_quarter", "profile", "expression", "full_body", "wardrobe", "environment","prop","style","motion","action","voice","ambience","first_frame","last_frame"]
    media: Literal["image","video","audio"] = "image"
    exclusions: Text = ""
    depicts_real_person: bool = False
    duration_s: float | None = Field(default=None, gt=0, le=86400)
    digest: Digest
    rights: Literal["OWN", "LICENSED"]
    evidence: Name


class Character(Document):
    avatar_rig: Literal["mira/1", "tavi/1"] | None = None
    avatar_voice: VoiceProfile | None = None
    name: Name
    person: Literal["fictional", "real"]
    consent: UUID | None = None
    traits: dict[Key, Text] = Field(max_length=160)
    references: list[Reference] = Field(default_factory=list, max_length=32)

    @field_validator("references")
    @classmethod
    def unique_bindings(cls, values):
        if len({(r.role,r.digest) for r in values})!=len(values):
            raise ValueError("The same reference already has this role")
        for ref in values:
            if ref.role in ("voice","ambience") and ref.media!="audio":
                raise ValueError("Voice and ambience require audio")
            if ref.role in ("first_frame","last_frame") and ref.media!="image":
                raise ValueError("Frame references require images")
        return values

    @field_validator("traits")
    @classmethod
    def known_fields(cls, values):
        from .compiler import trait_ids
        if not values.keys() <= trait_ids:
            raise ValueError("Unknown identity field")
        return values


class Consent(Document):
    expires_at: AwareDatetime | None = None
    subject: UUID
    evidence: Name
    status: Literal["ACTIVE", "REVOKED"]
    scope: Literal["LOCAL_PLANNING"] = "LOCAL_PLANNING"


DirectorGroup = Literal["camera", "frame", "light", "performance", "edit", "world"]


class DirectorSettings(Document):
    enabled: bool = True
    strength: Literal["subtle", "standard", "strong"] = "standard"
    disabled: list[DirectorGroup] = Field(default_factory=list, max_length=6)


class ShotDirection(Document):
    continues_scene: bool = False
    axis: Literal["left", "right", "reestablish_left", "reestablish_right"] | None = None
    move_cue: Name | None = None
    focal_subject: Name | None = None
    light_source: Name | None = None
    light_side: Literal["left", "right", "front", "back"] | None = None
    animate_performance: bool = False
    hold_after_line: bool = False
    world_anchor: Name | None = None


class StagePoint(Document):
    x: float = Field(ge=-4, le=4, allow_inf_nan=False)
    z: float = Field(ge=-4, le=4, allow_inf_nan=False)


class StageLayout(Document):
    primary: StagePoint
    secondary: StagePoint | None = None
    prop: StagePoint
    prop_name: Name
    camera: StagePoint
    focus: Literal["primary", "secondary", "prop"]


class SourceFrameRange(Document):
    analysis_id: Annotated[str, StringConstraints(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]
    source_sha256: Digest
    start_frame: int = Field(ge=0)
    end_frame_exclusive: int = Field(gt=0)
    start_us: int = Field(ge=0)
    end_us: int = Field(gt=0)


class Shot(Document):
    stage: StageLayout | None = None
    scene_id: Annotated[str, StringConstraints(pattern=r"^(?:[a-f0-9-]{36}|legacy:[a-f0-9-]{36}:[1-9][0-9]*:[1-9][0-9]*)$")] | None = None
    sensor: Literal["full_frame_spherical"] | None = None
    director: ShotDirection | None = None
    reference_source: SourceFrameRange | None = None
    scene: Name
    action: Name
    camera: Key
    light: Key
    style: Key
    recipe: Key
    duration: int = Field(ge=1, le=60)
    outfit: Text = ""
    emotion: Text = ""
    dialogue: Text = ""
    note: Text = ""
    # Editable direction belongs to this shot, never to its character or seed card.
    lens_mm: int | None = Field(default=None, ge=1, le=1000)
    camera_direction: Text = ""
    lighting_direction: Text = ""
    style_direction: Text = ""
    start_pose: Text = ""
    end_state: Text = ""
    target: Text = ""
    preservation: Text = ""
    easing: Text = ""
    spatial_position: Text = ""
    bindings: list[Annotated[str, StringConstraints(max_length=150)]] | None = Field(default=None,max_length=64)


class Plan(Document):
    director: DirectorSettings | None = None
    name: Name
    goal: Name
    character: Pointer
    shots: list[Shot] = Field(min_length=1, max_length=20)
    ratio: Literal["9:16", "16:9", "1:1","adaptive"]
    resolution: Literal["480p","720p","1080p","4K"] = "720p"
    second_character: Pointer | None = None
    music: Literal["unspecified","include","exclude"] = "unspecified"
    captions: Literal["unspecified","include","exclude"] = "unspecified"
    language: Literal["en", "ru"]
    profile: Literal["structured_previs", "text_brief", "image_brief","ark20","ark25","ark25flash","dreamina_ui","gateway_unknown"]
    workflow: Key | None = None

    @field_validator("shots")
    @classmethod
    def unique_scene_ids(cls, shots):
        ids = [shot.scene_id for shot in shots if shot.scene_id]
        if len(set(ids)) != len(ids):
            raise ValueError("Repeated scene ID")
        return shots
