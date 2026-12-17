import type { EditView, ReviewItem } from "./types";

function tokens(text: string) {
  return text.normalize("NFC").toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
}

// Search the actual saved range, never the truncated card label, context, corrected subtitles or an unsaved draft.
export function topicMatches(query: string, clips: ReviewItem[], edits: (EditView | undefined)[]) {
  const terms = new Set(tokens(query));
  const hits: { id: string; version: number; rank: number; words: string[]; start: number }[] = [];
  let incomplete = false;
  clips.forEach((clip, index) => {
    const edit = edits[index];
    if (!edit || edit.item_id !== clip.id || edit.item_version !== clip.item_version ||
        (edit.version?.id ?? null) !== clip.current_edit_version_id ||
        edit.range.first_word === undefined || edit.range.last_word === undefined) {
      incomplete = true;
      return;
    }
    const seen = new Set<string>();
    let start: number | undefined;
    for (const word of edit.words) {
      if (word.index < edit.range.first_word || word.index > edit.range.last_word ||
          word.start_us < edit.range.start_us || word.end_us > edit.range.end_us || word.end_us <= word.start_us) continue;
      for (const token of tokens(word.text)) {
        if (!terms.has(token)) continue;
        seen.add(token);
        start ??= word.start_us;
      }
    }
    if (start !== undefined) hits.push({ id: clip.id, version: clip.item_version, rank: clip.rank, start, words: [...seen] });
  });
  hits.sort((a, b) => b.words.length - a.words.length || a.rank - b.rank);
  return { hits, incomplete };
}
