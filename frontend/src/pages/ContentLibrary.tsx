import { Eye, LayoutGrid, Library, List, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useContent } from "../api/hooks";
import { ClipArt } from "../components/ClipArt";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, Callout, Card, DemoBadge, PlatformMark, Segmented } from "../components/primitives";
import { EmptyState, QueryView } from "../components/states";
import { DEMO_CLIPS, type DemoClip } from "../demo/content";
import { MODE_LABEL, ago, type Tone } from "../lib/format";
import { useDemoMode } from "../lib/useDemo";

export const CLIP_LABEL: Record<DemoClip["status"], string> = {
  DRAFT: "Draft",
  WAITING_REVIEW: "In review",
  APPROVED: "Approved",
  PUBLISHED: "Published",
  FAILED: "Failed",
};

export const CLIP_TONE: Record<DemoClip["status"], Tone> = {
  DRAFT: "neutral",
  WAITING_REVIEW: "warn",
  APPROVED: "info",
  PUBLISHED: "ok",
  FAILED: "danger",
};

function duration(s: number) {
  return `0:${String(s).padStart(2, "0")}`;
}

function ClipCard({ clip }: { clip: DemoClip }) {
  return (
    <Link to={`/content/${clip.id}`} className="card clip" aria-label={`${clip.title} (demo)`}>
      <div className="clip__preview">
        <ClipArt hue={clip.hue} />
        <div className="clip__badges">
          <DemoBadge label="Demo" />
          <Badge tone={CLIP_TONE[clip.status]}>{CLIP_LABEL[clip.status]}</Badge>
        </div>
        <span className="clip__duration mono">{duration(clip.durationS)}</span>
      </div>
      <div className="clip__body">
        <span className="clip__title">{clip.title}</span>
        <span className="clip__meta">
          {clip.account} · {clip.topic ?? MODE_LABEL[clip.mode]}
        </span>
        <div className="row-between">
          <span className="row" style={{ gap: 4 }}>
            {clip.platforms.map((p) => (
              <PlatformMark key={p} platform={p} />
            ))}
          </span>
          <span className="mono faint" style={{ fontSize: "var(--fs-xs)" }}>
            {clip.views !== null ? `${clip.views.toLocaleString()} views` : ago(clip.createdAt)}
          </span>
        </div>
      </div>
    </Link>
  );
}

function ClipTable({ clips }: { clips: DemoClip[] }) {
  return (
    <Card flush>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Preview</th>
              <th>Title</th>
              <th>Account</th>
              <th>Discovery</th>
              <th>Source</th>
              <th>Status</th>
              <th>Platform</th>
              <th>Branding</th>
              <th>Created</th>
              <th>Published</th>
              <th className="col-num">Views</th>
              <th>Errors</th>
            </tr>
          </thead>
          <tbody>
            {clips.map((c) => (
              <tr key={c.id}>
                <td>
                  <Link to={`/content/${c.id}`} aria-label={`Open ${c.title}`} style={{ display: "block", position: "relative", width: 32, height: 56, borderRadius: 4, overflow: "hidden" }}>
                    <ClipArt hue={c.hue} />
                  </Link>
                </td>
                <td style={{ minWidth: 220 }}>
                  <Link to={`/content/${c.id}`} style={{ fontWeight: 500 }}>
                    {c.title}
                  </Link>
                  <div style={{ marginTop: 4 }}>
                    <DemoBadge label="Demo" />
                  </div>
                </td>
                <td>{c.account}</td>
                <td className="faint">{c.topic ?? MODE_LABEL[c.mode]}</td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{c.source}</td>
                <td>
                  <Badge tone={CLIP_TONE[c.status]}>{CLIP_LABEL[c.status]}</Badge>
                </td>
                <td>
                  <span className="row" style={{ gap: 4 }}>
                    {c.platforms.map((p) => (
                      <PlatformMark key={p} platform={p} />
                    ))}
                  </span>
                </td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{c.branding}</td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{ago(c.createdAt)}</td>
                <td className="faint" style={{ whiteSpace: "nowrap" }}>{c.publishedAt ? ago(c.publishedAt) : "—"}</td>
                <td className="col-num">{c.views?.toLocaleString() ?? "—"}</td>
                <td>{c.errors.length ? <TriangleAlert size={14} style={{ color: "var(--danger)" }} aria-label={c.errors.join("; ")} /> : <span className="faint">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function ContentLibrary() {
  const content = useContent();
  const [demo, setDemo] = useDemoMode();
  const [view, setView] = useState<"grid" | "table">("grid");
  const [account, setAccount] = useState("all");
  const clips = useMemo(() => (account === "all" ? DEMO_CLIPS : DEMO_CLIPS.filter((c) => c.accountSlug === account)), [account]);

  return (
    <>
      <PageHeader
        title="Content Library"
        description="Every clip the factory produces: where it came from, its status on each platform, and how it performs."
        actions={
          demo && (
            <>
              <Segmented name="acct" label="Account" value={account} onChange={setAccount} options={[{ value: "all", label: "All" }, { value: "gaming", label: "Gaming" }, { value: "food", label: "Food" }]} />
              <Segmented
                name="view"
                label="Layout"
                value={view}
                onChange={setView}
                options={[
                  { value: "grid", label: <LayoutGrid size={14} aria-label="Grid" /> },
                  { value: "table", label: <List size={14} aria-label="Table" /> },
                ]}
              />
            </>
          )
        }
      />
      <QueryView query={content}>
        {(real) =>
          real.items.length === 0 && !demo ? (
            <EmptyState
              icon={<Library />}
              title="No clips yet"
              action={
                <Button icon={<Eye />} onClick={() => setDemo(true)}>
                  Preview the layout with demo clips
                </Button>
              }
            >
              {real.reason}
            </EmptyState>
          ) : (
            <div className="stack">
              {demo && (
                <Callout tone="demo" icon={<Eye />}>
                  <div className="row-between wrap" style={{ gap: 12 }}>
                    <span>
                      <strong>Demo data.</strong> These four clips are samples for reviewing the layout. None of them came from your factory.
                    </span>
                    <Button size="sm" variant="ghost" onClick={() => setDemo(false)}>
                      Hide demo clips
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
