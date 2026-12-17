import type { EditView } from "./types";

type Word = EditView["words"][number];
export type PhraseHit = {
  first: Word; last: Word;
  timing: "continuous" | "gap" | "overlap" | "unavailable";
};

const units = (s: string) => s.normalize("NFC").toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu) ?? [];

// Match whole ASR words in the loaded source window. A corrected caption is not evidence of speech.
// A partial match inside a hyphenated word cannot provide an independent time boundary.
export function phraseHits(words: Word[], query: string): PhraseHit[] {
  const wanted = units(query);
  if (!wanted.length || query.length > 160) return [];
  const tokens = words.map(w => units(w.text));
  const hits: PhraseHit[] = [];
  for (let i=0; i<words.length; i++) {
    let at = 0;
    let timing: PhraseHit["timing"] = "continuous";
    for (let j=i; j<words.length; j++) {
      const row = tokens[j]!;
      const w = words[j]!, prior = j>i ? words[j-1] : undefined;
      if (!row.length || row.some((value, k) => value !== wanted[at+k])) break;
      if (prior && w.index !== prior.index+1) break;
      if (w.start_us < 0 || w.end_us <= w.start_us || (prior && w.start_us < prior.start_us))
        timing = "unavailable";
      else if (prior && timing !== "unavailable") {
        if (w.start_us < prior.end_us) timing = "overlap";
        // Same break as caption grouping. A pause is a listening cue, not a sentence label.
        else if (w.start_us - prior.end_us >= 500_000 && timing === "continuous") timing = "gap";
      }
      at += row.length;
      if (at === wanted.length) {
        hits.push({ first:words[i]!, last:w, timing });
        break;
      }
    }
  }
  return hits;
}
