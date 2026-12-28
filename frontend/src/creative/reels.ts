export type Label = { ru: string; en: string };
export type Origin = "REFERENCE_ONLY" | "LICENSED_DEMO" | "KADRDECK_GENERATED";
export interface Reel {
  id: string;
  title: Label;
  category: Label;
  note?: Label;
  origin: Origin;
  seconds: number;
  ratio: "portrait" | "wide" | "square";
  recipe?: string;
  source?: string;
  author?: string;
  license?: string;
  evidence?: string;
  publicDisplay?: boolean;
  // Release approval is separate from rights evidence and local review.
  landing_approved?: boolean;
  preview?: string;
  poster?: string;
  previewHash?: string;
  posterHash?: string;
  disabled?: boolean;
}

export function link(value?: string) {
  try {
    const url = new URL(value ?? "");
    if (url.protocol === "https:" && !url.username && !url.password) return url.href;
  } catch { /* a pointer is optional */ }
  return undefined;
}

const digest = /^[0-9a-f]{64}$/;
export function asset(value: unknown, ext: "mp4" | "webp"): value is string {
  return typeof value === "string" && /^(?:[a-z0-9_-]+\/)?[a-z0-9_-]+(?:\.[a-z0-9_-]+)?\.(?:mp4|webp)$/i.test(value)
    && value.endsWith("." + ext);
}

function localized(value: unknown): value is Label {
  const x = value as Label | null;
  return !!x && [x.en, x.ru].every(s => typeof s === "string" && s.trim() && s.length <= 120);
}

// Only the publisher's reviewed, packaged manifest can use this path.
// No browser preference, dropped file or account manifest grants public rights.
export function showcase(value: unknown, surface: "landing" | "local-review" = "landing"): Reel[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const local = surface === "local-review";
  return value.filter((r: Reel) => {
    if (!r || r.disabled !== false || r.publicDisplay !== true ||
        (!local && r.landing_approved !== true) ||
        !["LICENSED_DEMO", "KADRDECK_GENERATED"].includes(r.origin) ||
        typeof r.id !== "string" || !/^[a-z0-9-]{1,60}$/.test(r.id) || seen.has(r.id) ||
        !localized(r.title) || !localized(r.category) ||
        !Number.isFinite(r.seconds) || r.seconds <= 0 ||
        !["wide","square","portrait"].includes(r.ratio) ||
        !asset(r.preview, "mp4") || !asset(r.poster, "webp") ||
        ![r.previewHash,r.posterHash].every(h => typeof h === "string" && digest.test(h)) ||
        !link(r.source) || !link(r.license) ||
        ![r.author,r.evidence].every(s => typeof s === "string" && s.trim().length)) return false;
    seen.add(r.id);
    return true;
  }).slice(0, local ? 12 : 8);
}

export function localFile(file: { type: string; size: number; name: string }) {
  return file.size > 0 && file.size <= 100 * 1024 * 1024 &&
    ((file.type === "video/mp4" && /\.mp4$/i.test(file.name)) ||
     (file.type === "video/webm" && /\.webm$/i.test(file.name)));
}

export function rearrange<T>(list: T[], i: number, step: number) {
  const j = i + step;
  if (i < 0 || j < 0 || i >= list.length || j >= list.length) return list;
  const copy = [...list];
  const [picked] = copy.splice(i, 1);
  copy.splice(j, 0, picked!);
  return copy;
}

// Restore an owner's local edit list without accepting source URLs for players,
// rights, author identity, template bindings or cooked browser blob URLs from JSON.
export function restore(order: unknown, supplied: Reel[]): Reel[] {
  if (!Array.isArray(order) || order.length > 200) throw Error("manifest");
  const source = new Map(supplied.map(r => [r.id, r]));
  const used = new Set<string>();
  return order.map(row => {
    if (!row || typeof row.id !== "string" || used.has(row.id) || !localized(row.title)) throw Error("entry");
    used.add(row.id);
    const original = source.get(row.id);
    const local: Reel = {
      id: row.id, title: {ru: row.title.ru, en: row.title.en}, origin: "REFERENCE_ONLY",
      category: {ru: "Мои материалы", en: "My references"}, seconds: 0, ratio: "portrait",
      source: link(row.source),
    };
    if (!original && !/^user-[a-f0-9-]{36}$/.test(row.id)) throw Error("missing");
    return { ...(original ?? local), disabled: row.disabled === true, publicDisplay: false };
  });
}

// Private folders can supply illustrative clips, never trusted origin or job status.
export async function folderRows(
  files: File[], recipes: string[], createUrl: (file: File) => string,
  view: "library" | "wide-preview" = "library",
) {
  const relative = new Map(files.map(f => [f.webkitRelativePath.split("/").slice(1).join("/"), f]));
  const manifest = relative.get("Collection.json");
  if (!manifest || manifest.size > 200000) throw Error("manifest");
  const values: unknown = JSON.parse(await manifest.text());
  if (!Array.isArray(values) || !values.length || values.length > 100) throw Error("entries");
  const seen = new Set<string>();
  const entries = values.map((value: Reel) => {
    if (!value || typeof value.id !== "string" || seen.has(value.id) ||
        !/^[a-z0-9._-]{1,60}$/.test(value.id) || !localized(value.title) || !localized(value.category) ||
        !asset(value.preview,"mp4") || !asset(value.poster,"webp")) throw Error("entry");
    seen.add(value.id);
    const video = relative.get(value.preview), image = relative.get(value.poster);
    if (!video || !localFile(video) || !image || image.type !== "image/webp" || image.size > 4000000) throw Error("files");
    const recipe = value.recipe === value.id && recipes.includes(value.id) ? value.id : undefined;
    if (value.id.startsWith("user-") || (recipes.includes(value.id) && !recipe)) throw Error("binding");
    const ref: Reel = {
      id: value.id, title: value.title, category: value.category, recipe,
      note: localized(value.note) ? {ru:value.note.ru,en:value.note.en} : undefined,
      ratio: value.ratio === "wide" || value.ratio === "square" ? value.ratio : "portrait",
      origin:"REFERENCE_ONLY", source:link(value.source), publicDisplay:false,
      seconds: Number.isFinite(value.seconds) && value.seconds > 0 ? value.seconds : 0,
    };
    return {ref,video,image,enabled:value.disabled === false};
  });
  // Limit private previews before minting any object URLs. Library behavior is unchanged.
  const selected = view === "wide-preview"
    ? entries.filter(e => e.enabled && e.ref.ratio === "wide").slice(0,5)
    : entries;
  return selected.map(({ref,video,image}) => ({...ref,preview:createUrl(video),poster:createUrl(image)}));
}
