import { asset, type Reel } from "../../src/creative/reels.ts";

// This projection is only used by the file-based design study.
// Never infer redistribution, attribution, model or recipe from owner files.
export function privateStudy(input: unknown, order: unknown, shape: 'portrait' | 'wide' = 'portrait') {
  if (!Array.isArray(input) || !Array.isArray(order) || input.length > 100 ||
      order.length < 3 || order.length > 12 || new Set(order).size !== order.length) throw Error("Selection");
  const ids = new Set<string>();
  const collection = input.map((r: Reel): Reel => {
    if (!r || r.origin !== "REFERENCE_ONLY" || r.publicDisplay !== false || r.landing_approved !== false ||
        r.disabled !== false || typeof r.id !== "string" || !/^[a-z0-9-]{1,60}$/.test(r.id) || ids.has(r.id) ||
        !asset(r.preview, "mp4") || !asset(r.poster, "webp") || !["wide","portrait","square"].includes(r.ratio) ||
        ![r.previewHash,r.posterHash].every(h => typeof h === "string" && /^[a-f0-9]{64}$/.test(h)) ||
        ![r.title?.ru,r.title?.en,r.category?.ru,r.category?.en].every(s => typeof s === "string" &&
          s.trim() && s.length <= 120 && !/[\\/:]/.test(s)) ||
        !Number.isFinite(r.seconds) || r.seconds <= 0) throw Error("Private reference");
    if (r.note && ![r.note.ru,r.note.en].every(s => typeof s === "string" && s.trim() &&
        s.length <= 120 && !/[\\/:]/.test(s))) throw Error("Caption");
    ids.add(r.id);
    return {
      id:r.id, title:{en:r.title.en,ru:r.title.ru}, category:{en:r.category.en,ru:r.category.ru},
      note:r.note && {ru:r.note.ru,en:r.note.en},
      seconds:r.seconds, ratio:r.ratio, preview:r.preview, poster:r.poster,
      previewHash:r.previewHash, posterHash:r.posterHash, origin:"REFERENCE_ONLY",
      publicDisplay:false, landing_approved:false, disabled:false,
    };
  });
  const arc = order.map(id => {
    const row = collection.find(c => c.id === id);
    if (!row || row.ratio !== shape) throw Error("Choose studies with the requested shape");
    return row;
  });
  return {collection,arc};
}

// Project only a short distance. Velocity is in pixels per millisecond.
export function snap(distance: number, velocity: number, width: number) {
  const offset = (distance + Math.min(1.7,Math.max(-1.7,velocity))*115) / Math.max(1,width);
  return Math.sign(offset) * Math.min(2,Math.floor(Math.abs(offset) + .62));
}
