// Only discard the single search (pp) or share (si) tag from a known URL shape.
// Unknown parameters, a second identity, credentials or a fragment fail closed.
export function youtubeReference(value: string) {
  const url = value.trim();
  if (url.length > 2048) return;
  const match = /^(https:\/\/(?:www\.)?youtube\.com\/watch\?v=)([A-Za-z0-9_-]{11})(?:&(?:pp|si)=[A-Za-z0-9_-]+(?:(?:=|%3[Dd]){1,2})?)?$/.exec(url)
    ?? /^(https:\/\/(?:(?:www\.)?youtube\.com\/shorts\/|youtu\.be\/))([A-Za-z0-9_-]{11})(?:\?si=[A-Za-z0-9_-]+)?$/.exec(url);
  if (match?.[1] && match[2]) return { id: match[2], url: match[1] + match[2] };
}
