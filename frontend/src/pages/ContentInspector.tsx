import { ArrowLeft, Check, CircleCheck, CircleX, Crop, Image, Pause, Play, RefreshCw, Send, Type, Wand2, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useParams } from "react-router-dom";
import { ClipArt } from "../components/ClipArt";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, ButtonLink, Callout, Card, DemoBadge, PlatformMark, Segmented, Tooltip } from "../components/primitives";
import { EmptyState } from "../components/states";
import { type DemoClip, findDemoClip } from "../demo/content";
import { MODE_LABEL } from "../lib/format";
import { CLIP_LABEL, CLIP_TONE } from "./ContentLibrary";

type Zone = "off" | "youtube" | "tiktok" | "instagram";

/** Areas covered by each app's own buttons and captions, as fractions of the 9:16 frame. */
const SAFE: Record<Exclude<Zone, "off">, { top: number; bottom: number; right: number; label: string }> = {
  youtube: { top: 0.08, bottom: 0.2, right: 0.14, label: "YouTube Shorts UI" },
  tiktok: { top: 0.1, bottom: 0.22, right: 0.16, label: "TikTok UI" },
  instagram: { top: 0.1, bottom: 0.24, right: 0.13, label: "Instagram Reels UI" },
};

const PANELS = ["Clip", "Hook", "Subtitles", "Crop", "Audio", "Branding", "Thumbnail", "Metadata", "Quality Gate"] as const;
type Panel = (typeof PANELS)[number];

function Future({ icon, label, phase }: { icon: ReactNode; label: string; phase: string }) {
  return (
    <Tooltip content={`Arrives in ${phase}`}>
      <Button size="sm" icon={icon} disabled>
        {label}
      </Button>
    </Tooltip>
  );
}

function SafeZone({ zone }: { zone: Zone }) {
  if (zone === "off") return null;
  const z = SAFE[zone];
  return (
    <>
      <div className="safe-zone" style={{ left: 0, right: 0, top: 0, height: `${z.top * 100}%` }} />
      <div className="safe-zone" style={{ left: 0, right: 0, bottom: 0, height: `${z.bottom * 100}%` }}>
        <span className="safe-zone__label" style={{ left: 4, top: 2 }}>{z.label}</span>
      </div>
      <div className="safe-zone" style={{ right: 0, top: `${z.top * 100}%`, bottom: `${z.bottom * 100}%`, width: `${z.right * 100}%` }} />
    </>
  );
}

function PanelBody({ panel, clip }: { panel: Panel; clip: DemoClip }) {
  switch (panel) {
    case "Clip":
      return (
        <div className="stack">
          <dl className="kv">
            <dt>Source</dt><dd>{clip.source}</dd>
            <dt>Source range</dt><dd className="mono">{clip.clip.sourceStart} → {clip.clip.sourceEnd}</dd>
            <dt>Length</dt><dd className="mono">{clip.durationS}s</dd>
            <dt>Moment score</dt><dd className="mono">{clip.clip.score.toFixed(2)}</dd>
            <dt>Discovery</dt><dd>{clip.topic ?? MODE_LABEL[clip.mode]}</dd>
          </dl>
          <div className="btn-row"><Future icon={<RefreshCw />} label="Pick another moment" phase="Phase 8" /></div>
        </div>
      );
    case "Hook":
      return (
        <div className="stack">
          <p style={{ fontSize: "var(--fs-lg)", fontWeight: 600 }}>“{clip.hook}”</p>
          <div className="btn-row"><Future icon={<Wand2 />} label="Regenerate hook" phase="Phase 8" /></div>
        </div>
      );
    case "Subtitles":
      return (
        <div className="stack">
          <div className="chip-list">{clip.subtitle.map((w, i) => <span key={i} className="chip mono">{w}</span>)}</div>
          <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>Word timings map from the source transcript to the final clip through the TimelineMap.</p>
          <div className="btn-row"><Future icon={<Type />} label="Edit words" phase="Phase 9" /></div>
        </div>
      );
    case "Crop":
      return <div className="btn-row"><Future icon={<Crop />} label="Re-crop" phase="Phase 9" /></div>;
    case "Audio":
      return (
        <dl className="kv">
          <dt>Target</dt><dd className="mono">-14 LUFS, two-pass loudnorm</dd>
          <dt>Ducking</dt><dd>Music under speech</dd>
        </dl>
      );
    case "Branding":
      return (
        <dl className="kv">
          <dt>Profile</dt><dd>{clip.branding}</dd>
          <dt>Watermark</dt><dd>Top right, 80%</dd>
        </dl>
      );
    case "Thumbnail":
      return (
        <div className="row" style={{ gap: 16, alignItems: "flex-start" }}>
          <div style={{ position: "relative", width: 72, aspectRatio: "9 / 16", borderRadius: 6, overflow: "hidden", border: "1px solid var(--line-2)" }}>
            <ClipArt hue={clip.hue} />
          </div>
          <Future icon={<Image />} label="Regenerate thumbnail" phase="Phase 11" />
        </div>
      );
    case "Metadata":
      return (
        <div className="stack">
          <dl className="kv">
            <dt>Title</dt><dd>{clip.title}</dd>
            <dt>Platforms</dt><dd className="row">{clip.platforms.map((p) => <PlatformMark key={p} platform={p} withLabel />)}</dd>
          </dl>
          <div className="btn-row"><Future icon={<Type />} label="Retitle" phase="Phase 11" /></div>
        </div>
      );
    case "Quality Gate":
      return (
        <div className="stack-sm">
          {clip.quality.map((q) => (
            <div key={q.check} className="row-between" style={{ padding: "6px 0", borderBottom: "1px solid var(--line)" }}>
              <span className="row">
                {q.ok ? <CircleCheck size={15} style={{ color: "var(--ok)" }} /> : <CircleX size={15} style={{ color: "var(--danger)" }} />}
                {q.check}
              </span>
              <span className="faint mono" style={{ fontSize: "var(--fs-xs)" }}>{q.detail}</span>
            </div>
          ))}
        </div>
      );
  }
}

export function ContentInspector() {
  const { id = "" } = useParams();
  const clip = findDemoClip(id);
  const [zone, setZone] = useState<Zone>("off");
  const [panel, setPanel] = useState<Panel>("Clip");

  if (!clip) {
    return (
      <EmptyState title="Clip not found" action={<ButtonLink to="/content" icon={<ArrowLeft />}>Back to the library</ButtonLink>}>
        No clip with this ID exists. Clips appear once rendering produces them.
      </EmptyState>
    );
  }

  const unknownRights = clip.quality.some((q) => q.check === "Rights" && !q.ok);

  return (
    <>
      <PageHeader
        eyebrow={
          <span className="row">
            <ButtonLink to="/content" size="sm" variant="ghost" icon={<ArrowLeft />}>Library</ButtonLink>
            <DemoBadge />
          </span>
        }
        title={clip.title}
        description={`${clip.account} · ${clip.source}`}
        actions={
          <>
            <Badge tone={CLIP_TONE[clip.status]}>{CLIP_LABEL[clip.status]}</Badge>
            <Future icon={<X />} label="Reject" phase="Phase 11" />
            <Future icon={<Check />} label="Approve" phase="Phase 11" />
            <Future icon={<Send />} label="Publish" phase="Phase 12" />
          </>
        }
      />
      <Callout tone="demo" icon={<Wand2 />}>
        <strong>Demo clip.</strong> This screen shows how the inspector is organised. Editing actions arrive with the phases shown on each button.
      </Callout>
      <div className="inspector" style={{ marginTop: "var(--s-4)" }}>
        <div className="player">
          <div className="player__frame">
            <ClipArt hue={clip.hue} label="Demo preview frame" />
            <div className="brand-preview__sub" style={{ bottom: "30%", fontSize: 18 }}>
              {clip.subtitle.slice(0, 3).join(" ")}
            </div>
            <SafeZone zone={zone} />
          </div>
          <div className="player__controls">
            <Tooltip content="Playback arrives with rendered previews (Phase 10)">
              <Button size="sm" iconOnly icon={<Play />} disabled>Play</Button>
            </Tooltip>
            <Button size="sm" iconOnly icon={<Pause />} disabled>Pause</Button>
            <span className="mono faint" style={{ fontSize: "var(--fs-xs)" }}>0:00 / 0:{String(clip.durationS).padStart(2, "0")}</span>
          </div>
          <div className="stack-sm">
            <span className="eyebrow">Safe zone</span>
            <Segmented
              name="safe"
              label="Safe zone overlay"
              value={zone}
              onChange={setZone}
              options={[
                { value: "off", label: "Off" },
                { value: "youtube", label: "YouTube" },
                { value: "tiktok", label: "TikTok" },
                { value: "instagram", label: "Instagram" },
              ]}
            />
          </div>
        </div>
        <div className="stack">
          {unknownRights && (
            <Callout tone="warn">
              Rights are <strong>UNKNOWN</strong>. This clip can only be published after you approve it here; it is never published automatically.
            </Callout>
          )}
          <div className="tabs" role="tablist" aria-label="Inspector panels" style={{ marginBottom: 0 }}>
            {PANELS.map((p) => (
              <button key={p} role="tab" className="tab" aria-selected={panel === p} onClick={() => setPanel(p)}>
                {p}
              </button>
            ))}
          </div>
          <Card title={panel}>
            <PanelBody panel={panel} clip={clip} />
          </Card>
        </div>
      </div>
    </>
  );
}
