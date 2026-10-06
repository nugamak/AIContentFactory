import { ArrowLeft, Check, CircleCheck, CircleX, Crop, Image, Pause, Play, RefreshCw, Send, Type, Wand2, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useParams } from "react-router-dom";
import { ClipArt } from "../components/ClipArt";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, ButtonLink, Callout, Card, DemoBadge, PlatformMark, Segmented, Tooltip } from "../components/primitives";
import { EmptyState } from "../components/states";
import { type DemoClip, findDemoClip } from "../demo/content";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { CLIP_TONE, useSourceLabel } from "./ContentLibrary";

type Zone = "off" | "youtube" | "tiktok" | "instagram";

/** Areas covered by each app's own buttons and captions, as fractions of the 9:16 frame. */
const SAFE: Record<Exclude<Zone, "off">, { top: number; bottom: number; right: number; label: string }> = {
  youtube: { top: 0.08, bottom: 0.2, right: 0.14, label: "YouTube Shorts UI" },
  tiktok: { top: 0.1, bottom: 0.22, right: 0.16, label: "TikTok UI" },
  instagram: { top: 0.1, bottom: 0.24, right: 0.13, label: "Instagram Reels UI" },
};

const PANELS = ["clip", "hook", "subtitles", "crop", "audio", "branding", "thumbnail", "metadata", "quality"] as const;
type Panel = (typeof PANELS)[number];

function Future({ icon, label, phase }: { icon: ReactNode; label: string; phase: number }) {
  const { t, f } = useI18n();
  return (
    <Tooltip content={f(t.common.arrivesIn, { phase: f(t.common.phase, { n: phase }) })}>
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
        <span className="safe-zone__label" style={{ left: 4, top: 2 }} translate="no">
          {z.label}
        </span>
      </div>
      <div className="safe-zone" style={{ right: 0, top: `${z.top * 100}%`, bottom: `${z.bottom * 100}%`, width: `${z.right * 100}%` }} />
    </>
  );
}

function PanelBody({ panel, clip }: { panel: Panel; clip: DemoClip }) {
  const { t, f } = useI18n();
  const sourceLabel = useSourceLabel();
  const x = t.inspector;
  switch (panel) {
    case "clip":
      return (
        <div className="stack">
          <dl className="kv">
            <dt>{x.source}</dt>
            <dd>{sourceLabel(clip)}</dd>
            <dt>{x.sourceRange}</dt>
            <dd className="mono">
              {clip.clip.sourceStart} → {clip.clip.sourceEnd}
            </dd>
            <dt>{x.length}</dt>
            <dd className="mono">{f(t.time.s, { n: clip.durationS })}</dd>
            <dt>{x.momentScore}</dt>
            <dd className="mono">{clip.clip.score.toFixed(2)}</dd>
            <dt>{x.discovery}</dt>
            <dd>{clip.topic ?? t.enums.mode[clip.mode]}</dd>
          </dl>
          <div className="btn-row">
            <Future icon={<RefreshCw />} label={x.pickAnother} phase={8} />
          </div>
        </div>
      );
    case "hook":
      return (
        <div className="stack">
          <p style={{ fontSize: "var(--fs-lg)", fontWeight: 600 }} lang="en">
            “{clip.hook}”
          </p>
          <div className="btn-row">
            <Future icon={<Wand2 />} label={x.regenerateHook} phase={8} />
          </div>
        </div>
      );
    case "subtitles":
      return (
        <div className="stack">
          <div className="chip-list" lang="en">
            {clip.subtitle.map((w, i) => (
              <span key={i} className="chip mono">
                {w}
              </span>
            ))}
          </div>
          <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.timelineNote}</p>
          <div className="btn-row">
            <Future icon={<Type />} label={x.editWords} phase={9} />
          </div>
        </div>
      );
    case "crop":
      return (
        <div className="btn-row">
          <Future icon={<Crop />} label={x.recrop} phase={9} />
        </div>
      );
    case "audio":
      return (
        <dl className="kv">
          <dt>{x.target}</dt>
          <dd className="mono">{x.targetValue}</dd>
          <dt>{x.ducking}</dt>
          <dd>{x.duckingValue}</dd>
        </dl>
      );
    case "branding":
      return (
        <dl className="kv">
          <dt>{x.profile}</dt>
          <dd>{f(t.accounts.brandingDefault, { name: clip.account })}</dd>
          <dt>{x.watermark}</dt>
          <dd>{x.watermarkValue}</dd>
        </dl>
      );
    case "thumbnail":
      return (
        <div className="row wrap" style={{ gap: 16, alignItems: "flex-start" }}>
          <div style={{ position: "relative", width: 72, aspectRatio: "9 / 16", borderRadius: 6, overflow: "hidden", border: "1px solid var(--line-2)" }}>
            <ClipArt hue={clip.hue} label={x.previewFrame} />
          </div>
          <Future icon={<Image />} label={x.regenerateThumb} phase={11} />
        </div>
      );
    case "metadata":
      return (
        <div className="stack">
          <dl className="kv">
            <dt>{x.title}</dt>
            <dd lang="en">{clip.title}</dd>
            <dt>{x.platforms}</dt>
            <dd className="row wrap">
              {clip.platforms.map((p) => (
                <PlatformMark key={p} platform={p} withLabel />
              ))}
            </dd>
          </dl>
          <div className="btn-row">
            <Future icon={<Type />} label={x.retitle} phase={11} />
          </div>
        </div>
      );
    case "quality":
      return (
        <div className="stack-sm">
          {clip.quality.map((q) => (
            <div key={q.check} className="row-between wrap" style={{ padding: "6px 0", borderBottom: "1px solid var(--line)" }}>
              <span className="row">
                {q.ok ? <CircleCheck size={15} style={{ color: "var(--ok)" }} /> : <CircleX size={15} style={{ color: "var(--danger)" }} />}
                {x.qualityChecks[q.check]}
              </span>
              <span className="faint mono" style={{ fontSize: "var(--fs-xs)" }}>
                {q.value ?? (q.detail ? x.qualityDetail[q.detail] : "")}
              </span>
            </div>
          ))}
        </div>
      );
  }
}

export function ContentInspector() {
  const { t } = useI18n();
  const sourceLabel = useSourceLabel();
  const x = t.inspector;
  const { slug = "", id = "" } = useParams();
  // A clip is shown only under the account it belongs to (spec §7: one scope per page).
  const found = findDemoClip(id);
  const clip = found?.accountSlug === slug ? found : undefined;
  const library = accountPath(slug, "content");
  const [zone, setZone] = useState<Zone>("off");
  const [panel, setPanel] = useState<Panel>("clip");

  if (!clip) {
    return (
      <EmptyState title={x.notFound} action={<ButtonLink to={library} icon={<ArrowLeft />}>{x.backToLibrary}</ButtonLink>}>
        {x.notFoundText}
      </EmptyState>
    );
  }

  const unknownRights = clip.quality.some((q) => q.check === "rights" && !q.ok);

  return (
    <>
      <PageHeader
        eyebrow={
          <span className="row">
            <ButtonLink to={library} size="sm" variant="ghost" icon={<ArrowLeft />}>
              {x.library}
            </ButtonLink>
            <DemoBadge />
          </span>
        }
        title={<span lang="en">{clip.title}</span>}
        description={`${clip.account} · ${sourceLabel(clip)}`}
        actions={
          <>
            <Badge tone={CLIP_TONE[clip.status]} title={clip.status}>
              {t.enums.clipStatus[clip.status]}
            </Badge>
            <Future icon={<X />} label={x.reject} phase={11} />
            <Future icon={<Check />} label={x.approve} phase={11} />
            <Future icon={<Send />} label={x.publish} phase={12} />
          </>
        }
      />
      <Callout tone="demo" icon={<Wand2 />}>
        <strong>{x.demoClip}</strong> {x.demoClipText}
      </Callout>
      <div className="inspector" style={{ marginTop: "var(--s-4)" }}>
        <div className="player">
          <div className="player__frame">
            <ClipArt hue={clip.hue} label={x.previewFrame} />
            <div className="brand-preview__sub" style={{ bottom: "30%", fontSize: 18 }} lang="en">
              {clip.subtitle.slice(0, 3).join(" ")}
            </div>
            <SafeZone zone={zone} />
          </div>
          <div className="player__controls">
            <Tooltip content={x.playTip}>
              <Button size="sm" iconOnly icon={<Play />} disabled>
                {x.play}
              </Button>
            </Tooltip>
            <Button size="sm" iconOnly icon={<Pause />} disabled>
              {x.pause}
            </Button>
            <span className="mono faint" style={{ fontSize: "var(--fs-xs)" }}>
              0:00 / 0:{String(clip.durationS).padStart(2, "0")}
            </span>
          </div>
          <div className="stack-sm">
            <span className="eyebrow">{x.safeZone}</span>
            <Segmented
              name="safe"
              label={x.safeZoneLabel}
              value={zone}
              onChange={setZone}
              options={[
                { value: "off", label: t.common.off },
                { value: "youtube", label: "YouTube" },
                { value: "tiktok", label: "TikTok" },
                { value: "instagram", label: "Instagram" },
              ]}
            />
          </div>
        </div>
        <div className="stack">
          {unknownRights && <Callout tone="warn">{x.unknownRights}</Callout>}
          <div className="tabs" role="tablist" aria-label={x.panelsLabel} style={{ marginBottom: 0 }}>
            {PANELS.map((p) => (
              <button key={p} role="tab" className="tab" aria-selected={panel === p} onClick={() => setPanel(p)}>
                {x.panels[p]}
              </button>
            ))}
          </div>
          <Card title={x.panels[panel]}>
            <PanelBody panel={panel} clip={clip} />
          </Card>
        </div>
      </div>
    </>
  );
}
