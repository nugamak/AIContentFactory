import { Eye, LayoutGrid, Library, List, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useContent } from "../api/hooks";
import { ClipArt } from "../components/ClipArt";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, Callout, Card, DemoBadge, PlatformMark, Segmented } from "../components/primitives";
import { EmptyState, QueryView } from "../components/states";
import { DEMO_CLIPS, type DemoClip } from "../demo/content";
import { useI18n } from "../i18n";
import { type Tone, useFmt } from "../lib/format";
import { useDemoMode } from "../lib/useDemo";

export const CLIP_TONE: Record<DemoClip["status"], Tone> = {
  DRAFT: "neutral",
  WAITING_REVIEW: "warn",
  APPROVED: "info",
  PUBLISHED: "ok",
  FAILED: "danger",
};

function clipLength(s: number) {
  return `0:${String(s).padStart(2, "0")}`;
}

/** "Completed streams · 3h 12m" in the current language. */
export function useSourceLabel() {
  const { t, f } = useI18n();
  const fmt = useFmt();
  return (c: DemoClip) => f(t.inspector.sourceLabel, { type: t.enums.source[c.sourceType], duration: fmt.duration(c.sourceDurationS) });
}

function ClipCard({ clip }: { clip: DemoClip }) {
  const { t, f } = useI18n();
  const fmt = useFmt();
  return (
    <Link to={`/content/${clip.id}`} className="card clip" aria-label={`${clip.title} (${t.common.demo})`}>
      <div className="clip__preview">
        <ClipArt hue={clip.hue} label={t.inspector.previewFrame} />
        <div className="clip__badges">
          <DemoBadge short />
          <Badge tone={CLIP_TONE[clip.status]} title={clip.status}>
            {t.enums.clipStatus[clip.status]}
          </Badge>
        </div>
        <span className="clip__duration mono">{clipLength(clip.durationS)}</span>
      </div>
      <div className="clip__body">
        <span className="clip__title" lang="en">
          {clip.title}
        </span>
        <span className="clip__meta">
          {clip.account} · {clip.topic ?? t.enums.mode[clip.mode]}
        </span>
        <div className="row-between">
          <span className="row" style={{ gap: 4 }}>
            {clip.platforms.map((p) => (
              <PlatformMark key={p} platform={p} />
            ))}
          </span>
          <span className="mono faint" style={{ fontSize: "var(--fs-xs)" }}>
            {clip.views !== null ? f(t.content.views, { n: fmt.number(clip.views) }) : fmt.ago(clip.createdAt)}
          </span>
        </div>
      </div>
    </Link>
  );
}

function ClipTable({ clips }: { clips: DemoClip[] }) {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const sourceLabel = useSourceLabel();
  const c = t.content.cols;
  return (
    <Card flush>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>{c.preview}</th>
              <th>{c.title}</th>
              <th>{c.account}</th>
              <th>{c.discovery}</th>
              <th>{c.source}</th>
              <th>{c.status}</th>
              <th>{c.platform}</th>
              <th>{c.branding}</th>
              <th>{c.created}</th>
              <th>{c.published}</th>
              <th className="col-num">{c.views}</th>
              <th>{c.errors}</th>
            </tr>
          </thead>
          <tbody>
            {clips.map((clip) => (
              <tr key={clip.id}>
                <td>
                  <Link to={`/content/${clip.id}`} aria-label={f(t.content.open, { title: clip.title })} style={{ display: "block", position: "relative", width: 32, height: 56, borderRadius: 4, overflow: "hidden" }}>
                    <ClipArt hue={clip.hue} label={t.inspector.previewFrame} />
                  </Link>
                </td>
                <td style={{ minWidth: 220 }}>
                  <Link to={`/content/${clip.id}`} style={{ fontWeight: 500 }} lang="en">
                    {clip.title}
                  </Link>
                  <div style={{ marginTop: 4 }}>
                    <DemoBadge short />
                  </div>
                </td>
                <td>{clip.account}</td>
                <td className="faint">{clip.topic ?? t.enums.mode[clip.mode]}</td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{sourceLabel(clip)}</td>
                <td>
                  <Badge tone={CLIP_TONE[clip.status]}>{t.enums.clipStatus[clip.status]}</Badge>
                </td>
                <td>
                  <span className="row" style={{ gap: 4 }}>
                    {clip.platforms.map((p) => (
                      <PlatformMark key={p} platform={p} />
                    ))}
                  </span>
                </td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{f(t.accounts.brandingDefault, { name: clip.account })}</td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{fmt.ago(clip.createdAt)}</td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{clip.publishedAt ? fmt.ago(clip.publishedAt) : "—"}</td>
                <td className="col-num">{clip.views !== null ? fmt.number(clip.views) : "—"}</td>
                <td>
                  {clip.errors.length ? (
                    <span title={clip.errors.join("; ")}>
                      <TriangleAlert size={14} style={{ color: "var(--danger)" }} aria-label={clip.errors.join("; ")} />
                    </span>
                  ) : (
                    <span className="faint">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function ContentLibrary() {
  const { t } = useI18n();
  const x = t.content;
  const content = useContent();
  const [demo, setDemo] = useDemoMode();
  const [view, setView] = useState<"grid" | "table">("grid");
  const [account, setAccount] = useState("all");
  const clips = useMemo(() => (account === "all" ? DEMO_CLIPS : DEMO_CLIPS.filter((c) => c.accountSlug === account)), [account]);

  return (
    <>
      <PageHeader
        title={x.title}
        description={x.description}
        actions={
          demo && (
            <>
              <Segmented name="acct" label={t.discovery.account} value={account} onChange={setAccount} options={[{ value: "all", label: x.all }, { value: "gaming", label: "Gaming" }, { value: "food", label: "Food" }]} />
              <Segmented
                name="view"
                label={x.layout}
                value={view}
                onChange={setView}
                options={[
                  { value: "grid", label: <LayoutGrid size={14} aria-label={x.grid} /> },
                  { value: "table", label: <List size={14} aria-label={x.table} /> },
                ]}
              />
            </>
          )
        }
      />
      <QueryView query={content}>
        {(real) =>
          real.items.length === 0 && !demo ? (
            <EmptyState icon={<Library />} title={x.none} action={<Button icon={<Eye />} onClick={() => setDemo(true)}>{x.preview}</Button>}>
              {x.noneText}
            </EmptyState>
          ) : (
            <div className="stack">
              {demo && (
                <Callout tone="demo" icon={<Eye />}>
                  <div className="row-between wrap" style={{ gap: 12 }}>
                    <span>
                      <strong>{x.demoBanner}</strong> {x.demoBannerText}
                    </span>
                    <Button size="sm" variant="ghost" onClick={() => setDemo(false)}>
                      {x.hideDemo}
                    </Button>
                  </div>
                </Callout>
              )}
              {view === "grid" ? (
                <div className="content-grid">
                  {clips.map((c) => (
                    <ClipCard key={c.id} clip={c} />
                  ))}
                </div>
              ) : (
                <ClipTable clips={clips} />
              )}
            </div>
          )
        }
      </QueryView>
    </>
  );
}
