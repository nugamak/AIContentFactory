"""CPU speech via the operator's standalone Piper CLI and two fixed ONNX releases."""
import os
import re
from pathlib import Path
from threading import Lock

from factory.backend.avatar.service import AvatarError
from factory.backend.avatar.speech_paths import local_speech_file
from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.settings import Settings

# Profiles pin both the neural weights and the adjacent phoneme/configuration file.
VOICES = {
    "piper-denis-ru/1": ("ru_RU-denis-medium", "879bc365cb14d1380e3f5ed6044162ccf54c99f6161871569b7f830aec3ce841",
                         "5891b94580ae739a8cdc5d17591db6800333f85164d13599aca893883d99b9eb"),
    "piper-joe-en-us/1": ("en_US-joe-medium", "abf4b998e34045cbd00eaf050de2de620f81ded6eb8b85a24b022a1c2b3f08d2",
                          "9b91a652090ffa8a49e36569afa9acc8ead2b3a22a950e8e6ca11914f3e85d56"),
}
_slot = Lock()


def paths(settings: Settings, profile: str) -> tuple[Path, Path, Path]:
    exe, folder = settings.avatar_piper_bin, settings.avatar_piper_models
    if (exe is None or not exe.is_absolute() or (os.name == "nt" and exe.suffix.lower() != ".exe")
            or not re.fullmatch(r"[a-f0-9]{64}", settings.avatar_piper_sha256 or "")
            or folder is None or not folder.is_absolute()):
        raise AvatarError("AVATAR_TTS_UNCONFIGURED", 503)
    stem = VOICES[profile][0]
    model, config = folder / (stem + ".onnx"), folder / (stem + ".onnx.json")
    if not all(local_speech_file(p) for p in (exe, model, config)):
        raise AvatarError("AVATAR_TTS_UNCONFIGURED", 503)
    return exe, model, config


def verified_paths(settings: Settings, profile: str) -> tuple[Path, Path, Path]:
    exe, model, config = paths(settings, profile)
    _, model_sha, config_sha = VOICES[profile]
    if (sha256_file(exe), sha256_file(model), sha256_file(config)) != (
            settings.avatar_piper_sha256, model_sha, config_sha):
        raise AvatarError("AVATAR_TTS_RUNTIME_CHANGED", 503)
    return exe, model, config


STABLE_LINE = "piper-denis-stable/1"
CLEAR_LINE = "piper-denis-clear/1"
ARTICULATE_LINE = "piper-denis-articulate/1"
NORMAL_PACE = "piper-denis-articulate-normal/1"

# Narrow pronunciation overrides for the pinned Denis release. Combining acute
# is eSpeak stress, [[...]] is a fixed Piper phoneme hint for a swallowed onset.
# Never write these into a storyboard, a caption or a publication description.
_DENIS_WORDS = {word.replace("\u0301", ""): word for word in (
    "лиса́", "вода́", "земля́", "волна́", "трава́", "тропа́", "река́", "весна́",
    "гора́", "сосна́", "луна́", "зима́", "скала́", "звезда́", "тишина́",
)}
_DENIS_WORDS.update({
    "замерла": "за́меррла", "замерло": "за́меррло", "замерли": "за́меррли",
    "вглядываясь": "[[vgɡː]]ля́дываясь", "вглядывается": "[[vgɡː]]ля́дывается",
    "вглядываются": "[[vgɡː]]ля́дываются",
})


# Only the pinned Denis voice interprets these hints. Keep the ending with
# eSpeak where possible so punctuation and stress on the next word survive.
_ARTICULATION = {word.replace("\u0301", ""): word for word in (
    "звони́т", "звоня́т", "поняла́", "приняла́", "начала́сь",
    "догово́р", "кварта́л", "краси́вее", "то́рты", "щаве́ль",
)}
_ARTICULATION.update({
    "завихряется": "[[zʌvʲˌixː]]ря́ется",
    "завихряются": "[[zʌvʲˌixː]]ря́ются",
})


_ONSET = "[бвгджзклмнпрстфхцчшщ]"


def clear_input(text: str) -> str:
    return _project(text, articulate=False)


def articulate_input(text: str) -> str:
    return _project(text, articulate=True)


def project(text: str, recipe: str) -> str:
    return {CLEAR_LINE: clear_input, ARTICULATE_LINE: articulate_input, NORMAL_PACE: articulate_input}[recipe](text)


def _project(text: str, *, articulate: bool) -> str:
    """Project a short Russian utterance for synthesis only."""
    if "[[" in text or "]]" in text:
        raise AvatarError("AVATAR_TTS_TEXT_INVALID", 422)

    def word(match: re.Match) -> str:
        value = match.group()
        if not (value.islower() or value.istitle()) or "\u0301" in value:
            return value
        key = value.lower()
        hint = _DENIS_WORDS.get(key, value)
        if articulate:
            hint = _ARTICULATION.get(key, hint)
            tail = text[match.end():]
            # Do not let a full phoneme override eat an adjacent punctuation
            # break. Limit it to a terminal statement or a following word.
            if key == "вглядываясь" and tail.strip() in ("", "."):
                hint = "[[vgɡːɭʲˈɑdyvʌjʌsʲ]]"
            elif key == "шар" and re.match(rf"\s+{_ONSET}{{2}}", tail, re.IGNORECASE):
                hint = "[[ʃˈɑɹr]]"
        return hint[:1].upper() + hint[1:] if value.istitle() else hint

    text = re.sub(r"[\w\u0301-]+", word, text)
    text = re.sub(r"(?:\.\s*){2,}$", ".", text)
    # Separate sibilants across a liquid and give a short opening word
    # room before a consonant cluster. Never divide arbitrary long phrases.
    text = re.sub(r"([шжШЖ][ауоы]р)(?=[жш])", r"\1-", text)
    return re.sub(rf"^((?i:{_ONSET})[аоуыиэяёюе]р) (?={_ONSET}{{2}})", r"\1. ", text)


def render(settings: Settings, profile: str, text: str, output: Path, *, recipe: str | None = None) -> None:
    if not _slot.acquire(blocking=False):
        raise AvatarError("AVATAR_TTS_BUSY", 409)
    try:
        exe, model, _ = verified_paths(settings, profile)
        # A UTF-8 input file avoids Windows console encoding and keeps speech out of process arguments.
        source = output.with_name("line.txt")
        args = ["--model", str(model), "--input-file", source.name, "--output-file", output.name]
        if recipe is not None:
            if recipe not in (STABLE_LINE, CLEAR_LINE, ARTICULATE_LINE, NORMAL_PACE) or profile != "piper-denis-ru/1":
                raise AvatarError("AVATAR_TTS_UNCONFIGURED", 422)
            # Fixed phoneme durations and noise. Leave headroom for resampling and AAC.
            args.extend(["--noise-scale", "0", "--noise-w-scale", "0", "--volume", "0.60"])
            if recipe in (CLEAR_LINE, ARTICULATE_LINE, NORMAL_PACE):
                text = project(text, recipe)
                args.extend(["--length-scale", "1.0" if recipe == NORMAL_PACE else "1.06"])
        source.write_text(text, encoding="utf-8")
        result = ffmpeg.run(exe, args, cwd=output.parent, timeout=45)
        if not result.ok:
            raise AvatarError("AVATAR_TTS_FAILED", 503)
    finally:
        _slot.release()
