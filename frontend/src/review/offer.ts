// Compare operator-supplied values literally. Neither URL is ever resolved, normalized for comparison or sent.
export type Offer = {
  program: string; offerId: string; creativeId: string; placement: string; evidence: string;
  issued: string; proposed: string; until: string;
  commercial: boolean; terms: boolean;
};

export function looksLikeHttps(raw: string): boolean {
  if (raw.length > 4096 || !/^https:\/\//.test(raw) || /[\s\\\p{C}]/u.test(raw) || /%(?![0-9a-f]{2})/i.test(raw)) return false;
  const authority = raw.slice(8).split(/[/?#]/, 1)[0];
  if (!authority || /[@%:]/.test(authority)) return false;
  try {
    const { hostname } = new URL(raw);
    return hostname.length <= 253 && hostname.includes(".") && !/\.(local|internal|localhost|invalid|lan|home|test|\d+)$/.test(hostname) &&
      hostname.split(".").every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label));
  } catch {
    return false;
  }
}

export function offerProblems(draft: Offer, now: number) {
  const issues: ("details" | "offer" | "rights" | "terms" | "expired" | "format" | "link")[] = [];
  if (![draft.program, draft.placement, draft.evidence].every(s => s.trim())) issues.push("details");
  if (!draft.offerId.trim() || draft.offerId !== draft.creativeId) issues.push("offer");
  if (!draft.commercial) issues.push("rights");
  if (!draft.terms) issues.push("terms");
  if (!(Date.parse(draft.until) > now)) issues.push("expired");
  if (!looksLikeHttps(draft.issued)) issues.push("format");
  if (draft.issued !== draft.proposed) issues.push("link");
  return issues;
}

// One-based position in Unicode code points, even when one link is a prefix of the other.
export function firstDifference(left: string, right: string) {
  if (left === right) return 0;
  const other = right[Symbol.iterator]();
  let index = 0;
  for (const c of left) {
    if (c !== other.next().value) return index + 1;
    index++;
  }
  return index + 1;
}

export async function fingerprint(text: string) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}
