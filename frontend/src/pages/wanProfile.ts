export const previewProfile = "wan-gguf-144x256/1";
export const detailProfile = "wan-gguf-288x512/1";
export type WanProfile = typeof previewProfile | typeof detailProfile;

export function wanDimensions(profile?: WanProfile | null) {
  return profile === detailProfile ? "288 × 512" : "144 × 256";
}
