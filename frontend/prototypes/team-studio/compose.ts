import type { ProvidersResponse } from "../../src/api/types";
import type { Feed } from "./data.ts";
import type { Text } from "./graph.ts";

// This is a local viewer. Never attach these objects to a proposal or persistent draft.
export const maxBytes = 8 * 1024 * 1024;
export const formats = [
  "image/png",
  "image/jpeg",
  "image/webp",
  "video/mp4",
  "audio/mpeg",
  "application/pdf",
];

export function matchesHeader(type: string, head: Uint8Array) {
  const has = (at: number, ...bytes: number[]) => bytes.every((b, i) => head[at + i] === b);
  switch (type) {
    case "image/png":
      return has(0, 137, 80, 78, 71, 13, 10, 26, 10);
    case "image/jpeg":
      return has(0, 255, 216, 255);
    case "image/webp":
      return has(0, 82, 73, 70, 70) && has(8, 87, 69, 66, 80);
    case "video/mp4":
      return has(4, 102, 116, 121, 112);
    case "audio/mpeg":
      return has(0, 73, 68, 51) || (head[0] === 255 && ((head[1] ?? 0) & 224) === 224);
    case "application/pdf":
      return has(0, 37, 80, 68, 70, 45);
    default:
      return false;
  }
}
export async function inspect(files: File[], count: number, t: Text, signal: AbortSignal) {
  if (count + files.length > 3) throw Error(t("До трёх файлов за раз.", "Up to three files at once."));
  for (const file of files) {
    signal.throwIfAborted();
    if (!file.size || file.size > maxBytes || !formats.includes(file.type))
      throw Error(
        t(
          "Выберите PNG, JPG, WebP, MP4, MP3 или PDF до 8 МБ.",
          "Choose a PNG, JPG, WebP, MP4, MP3 or PDF up to 8 MB.",
        ),
      );
    const bytes = await file.slice(0, 16).arrayBuffer();
    signal.throwIfAborted();
    if (!matchesHeader(file.type, new Uint8Array(bytes)))
      throw Error(
        t("Содержимое не совпадает с форматом файла.", "The file contents do not match the format."),
      );
  }
}

// The roles catalog can establish candidates for planning, never chat access.
export function modelList(p: ProvidersResponse | undefined, blocked: boolean) {
  const roles = p?.roles;
  if (!roles || !Array.isArray(roles.models) || !Array.isArray(roles.providers)) return [];
  return roles.models
    .filter(
      (m) =>
        m &&
        typeof m.id === "string" &&
        typeof m.label === "string" &&
        typeof m.provider === "string" &&
        Array.isArray(m.capabilities) &&
        m.capabilities.includes("text"),
    )
    .map((m) => {
      const provider = roles.providers.find((item) => item?.id === m.provider);
      const reason =
        m.status !== "active"
          ? "UNAVAILABLE"
          : provider?.available !== true
            ? "NEEDS_SETUP"
            : m.paid || provider.paid
              ? "PAID"
              : m.paid !== false || provider.paid !== false
                ? "UNAVAILABLE"
                : blocked
                  ? "GPU"
                  : null;
      return { key: JSON.stringify([m.provider, m.id]), label: m.label, provider: m.provider, reason };
    });
}
export function gpuGuard(f: Feed, now: number) {
  const g = f.tel?.gpu;
  return (
    !f.clock ||
    now - f.clock > 30000 ||
    g?.available !== true ||
    g.utilization_pct == null ||
    !Number.isFinite(g.utilization_pct) ||
    g.utilization_pct < 0 ||
    g.utilization_pct > 80 ||
    f.gpuReserved !== false
  );
}
export function latestDuration(f: Feed) {
  const done = f.jobs
    ?.filter((j) => j.state === "COMPLETED" && j.finished_at && j.started_at)
    .sort((a, b) => Date.parse(b.finished_at!) - Date.parse(a.finished_at!))[0];
  if (!done) return;
  const ms = Date.parse(done.finished_at!) - Date.parse(done.started_at!);
  return ms >= 0 ? { id: done.id, seconds: Math.ceil(ms / 1000) } : undefined;
}
export function knownSpend(f: Feed, lang: string) {
  const today = f.costs?.today;
  if (!today?.spent?.length) return;
  const sum = today.spent
    .map(
      (x) =>
        new Intl.NumberFormat(lang, { maximumFractionDigits: 6 }).format(x.amount_micros / 1e6) +
        " " +
        x.currency,
    )
    .join(" + ");
  return today.unknown_cost_calls ? sum + " + ?" : sum;
}
