"""Small authored counterexamples for the Daily integrator. Requires Node with TS type stripping."""
from collections import Counter
import itertools
import json
from pathlib import Path
import subprocess


def boards():
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    code = """
      import {recipes} from './src/creative/recipes.ts';
      const make = language => recipes((ru,en)=>language==='ru'?ru:en)
        .filter(item=>item.category==='OWN_PRODUCT');
      console.log(JSON.stringify({ru:make('ru'),en:make('en')}));
    """
    raw = subprocess.check_output(["node", "--experimental-strip-types", "--input-type=module", "-e", code],
                                  cwd=frontend, timeout=30)
    fields = ("scene", "action", "dialogue", "camera")
    return {lang: {r["angle"]: [dict(zip(fields, beat, strict=True)) for beat in r["beats"]] for r in items}
            for lang, items in json.loads(raw).items()}


def cases(data):
    for lang, entries in data.items():
        for i, j in itertools.combinations(entries, 2):
            yield lang, "distinct", entries[i], entries[j], True
        names = list(entries)
        for i, j in zip(names, names[1:] + names[:1]):
            a, b = entries[i], entries[j]
            yield lang, "cta", a, [*b[:2], dict(b[2], dialogue=a[2]["dialogue"])], True
            yield lang, "opening", a, [dict(a[0], dialogue=b[0]["dialogue"]), *a[1:]], False
            yield lang, "shuffle", a, [a[2], a[0], a[1]], False
            copy = [{k: v.upper() + " ?!" for k, v in row.items()} for row in a]
            yield lang, "copy", a, copy, False
            same = [dict(new, scene=old["scene"]) for new, old in zip(b, a, strict=True)]
            yield lang, "same_locations", a, same, True
            yield lang, "translation", a, data["en" if lang == "ru" else "ru"][i], False


def compare(predicate):
    summary = Counter((lang, category, expected, predicate(current, prior))
                      for lang, category, prior, current, expected in cases(boards()))
    for key, count in sorted(summary.items()):
        print(*key, count)
    return summary


if __name__ == "__main__":
    # Only in a checkout with the integrator's slot predicate on PYTHONPATH. No fallback implementation.
    from factory.backend.services.daily_episode import _distinct_story

    compare(_distinct_story)
