/** Abstract placeholder art for demo previews: no real frames, no third-party imagery. */
export function ClipArt({ hue, label }: { hue: number; label?: string }) {
  return (
    <svg className="clip__art" viewBox="0 0 90 160" preserveAspectRatio="xMidYMid slice" role="img" aria-label={label ?? "Demo preview"}>
      <defs>
        <linearGradient id={`g${hue}`} x1="0" y1="0" x2="0.4" y2="1">
          <stop offset="0" stopColor={`hsl(${hue} 45% 26%)`} />
          <stop offset="1" stopColor={`hsl(${(hue + 40) % 360} 35% 9%)`} />
        </linearGradient>
      </defs>
      <rect width="90" height="160" fill={`url(#g${hue})`} />
      <circle cx="64" cy="48" r="30" fill={`hsl(${hue} 60% 60% / 0.14)`} />
      <rect x="10" y="92" width="70" height="30" rx="4" fill="rgba(0,0,0,0.25)" />
      <path d="M0 132 Q 30 118 50 128 T 90 122 V160 H0Z" fill="rgba(0,0,0,0.35)" />
    </svg>
  );
}
