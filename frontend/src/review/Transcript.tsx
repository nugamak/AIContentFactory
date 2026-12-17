import { useEffect, useId, useMemo, useRef, useState } from "react";
import { phraseHits, type PhraseHit } from "./phraseHits";
import type { EditView } from "./types";
import { time } from "./types";
import { nextWordIndex } from "./navigation";
import { Button } from "../components/primitives";
import type { reviewCopy } from "./messages";

type Copy = ReturnType<typeof reviewCopy>;

/** A single-select listbox. Roving focus is independent from explicit selection/seek.
 * Native buttons provide Enter/Space activation; option roles expose selection and position.
 * No interactive descendants live inside an option. Scrolling stays inside the transcript.
 */
export function Transcript({ words, first, last, selected, total, onSelect, preview, onCue, onRange, c }: {
  words: EditView["words"]; first: number; last: number; selected: number | null; total: number;
  preview: { start_us: number; end_us: number } | null;
  onCue: (start: number) => void; onRange?: (first: number, last: number) => void;
  onSelect: (index: number) => void; c: Copy;
}) {
  const id = useId();
  const container = useRef<HTMLDivElement>(null);
  const nodes = useRef(new Map<number, HTMLButtonElement>());
  const [active, setActive] = useState(first);
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const hits = useMemo(() => phraseHits(words, search), [words, search]);
  const position = offset < hits.length ? offset : 0;
  const hit: PhraseHit | undefined = hits[position];
  const canCue = hit && preview && hit.timing !== "unavailable" &&
    hit.first.start_us >= preview.start_us && hit.first.start_us < preview.end_us;
  function step(delta: number) {
    const next = (position + delta + hits.length) % hits.length;
    setOffset(next);
    setActive(hits[next]!.first.index);
  }
  const resolved = words.find(w => w.index === active) ?? words.find(w => w.index === first) ?? words[0];
  const keepVisible = (index: number) => {
    const box = container.current, node = nodes.current.get(index);
    if (!box || !node) return;
    const top = node.offsetTop, bottom = top + node.offsetHeight;
    if (top < box.scrollTop) box.scrollTop = top - 8;
    else if (bottom > box.scrollTop + box.clientHeight) box.scrollTop = bottom - box.clientHeight + 8;
  };
  useEffect(() => { if (resolved) keepVisible(resolved.index); }, [resolved?.index, words]);
  function focus(index: number) {
    setActive(index);
    nodes.current.get(index)?.focus({ preventScroll: true });
    keepVisible(index);
  }
  return <div className="review-transcript-field">
    <p id={id + "-help"} className="review-muted review-key-help">{c.wordHelp}</p>
    <label className="review-word-search">{c.findWord}
      <input type="search" maxLength={160} value={search} onChange={e => { setSearch(e.target.value); setOffset(0); }} onKeyDown={e => {
        if (e.key !== "Enter" || !search.trim()) return;
        e.preventDefault();
        const match = hit?.first ?? words.find(w => w.text.toLocaleLowerCase().startsWith(search.trim().toLocaleLowerCase()));
        if (match) focus(match.index);
      }} aria-describedby={id + "-search"} />
    </label>
    <span id={id + "-search"} className="review-muted">{c.findWordHint}</span>
    {search.trim() && <>
      <div role="status" className="review-muted">{hit
        ? <>{c.matches} {position+1} / {hits.length} · {c.source} {time(hit.first.start_us)} – {time(hit.last.end_us)}
          {hit.timing !== "continuous" && <> · {hit.timing === 'gap' ? c.phraseGap : hit.timing === 'overlap' ? c.phraseOverlap : c.phraseUntimed}</>}
          {!canCue && <> · {c.noPhraseCue}</>}</>
        : c.noPhrase}</div>
      {hit && <div className="review-inline">
        {hits.length>1 && <>
          <Button variant="ghost" size="sm" onClick={()=>step(-1)}>{c.previousMatch}</Button>
          <Button variant="ghost" size="sm" onClick={()=>step(1)}>{c.nextMatch}</Button>
        </>}
        <Button variant="ghost" size="sm" disabled={!canCue} onClick={()=>onCue(hit.first.start_us)}>{c.playPhrase}</Button>
        <Button variant="ghost" size="sm"
          disabled={!onRange || hit.timing !== "continuous" || hit.first.index===hit.last.index}
          onClick={()=>onRange?.(hit.first.index, hit.last.index)}>{c.draftPhrase}</Button>
      </div>}
    </>}
    <div ref={container} className="review-transcript" role="listbox" aria-label={c.transcript}
      aria-describedby={id + "-help"} aria-orientation="vertical">
      {words.map((word, index) => <button type="button" role="option" key={word.index}
        ref={node => { if (node) nodes.current.set(word.index, node); else nodes.current.delete(word.index); }}
        tabIndex={resolved?.index === word.index ? 0 : -1}
        data-word-index={word.index}
        aria-selected={selected === word.index} aria-posinset={word.index + 1} aria-setsize={total}
        aria-label={word.text + (word.index === first ? ", " + c.first : "") + (word.index === last ? ", " + c.last : "")}
        title={c.source + " " + time(word.start_us)}
        className={[(word.index >= first && word.index <= last) ? "in-cut" : "", word.index === first ? "is-first-word" : "", word.index === last ? "is-last-word" : "", selected === word.index ? "is-word-selected" : ""].join(" ")}
        onFocus={() => { setActive(word.index); keepVisible(word.index); }}
        onClick={() => { setActive(word.index); onSelect(word.index); }}
        onKeyDown={e => {
          const next = nextWordIndex(words.length, index, e.key);
          if (next !== null) { e.preventDefault(); focus(words[next]!.index); }
        }}>{hit && word.index >= hit.first.index && word.index <= hit.last.index ? <mark style={{ background:"transparent", color:"inherit", textDecoration:"underline 2px var(--accent-2)" }}>{word.text}</mark> : word.text}</button>)}
    </div>
    <div className="review-word-legend"><span className="review-first-key">{c.first}</span><span className="review-last-key">{c.last}</span></div>
  </div>;
}
