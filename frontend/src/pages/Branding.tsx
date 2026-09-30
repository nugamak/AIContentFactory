import type { CSSProperties, ReactNode } from "react";
import { Image, Palette, Type } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import type { Account } from "../api/types";
import { brandingProfile } from "../components/AccountCard";
import { PageHeader } from "../components/PageHeader";
import { Badge, ButtonLink, Card, SkeletonRows } from "../components/primitives";
import { ComingSoon } from "../components/states";
import { useCurrentAccount } from "../layout/AccountContext";

const POS: Record<string, CSSProperties> = {
  top_right: { top: "6%", right: "6%" },
  top_left: { top: "6%", left: "6%" },
  bottom_right: { bottom: "6%", right: "6%" },
  bottom_left: { bottom: "6%", left: "6%" },
};

/** Schematic of where branding lands on a 9:16 frame, drawn from the real config. */
export function BrandPreview({ account }: { account: Account }) {
  const b = account.branding;
  return (
    <div className="brand-preview" aria-label={`${account.name} branding preview`} role="img">
      {b.enabled && (
        <span className="brand-preview__wm" style={{ ...POS[b.watermark_position], opacity: b.watermark_opacity }}>
          {account.name.toUpperCase()}
        </span>
      )}
      {account.subtitles.enabled && (
        <span className="brand-preview__sub" style={{ fontFamily: b.font }}>
          THIS IS <mark>HOW</mark> IT LOOKS
        </span>
      )}
    </div>
  );
}

function Row({ icon, label, value, status }: { icon: ReactNode; label: string; value: ReactNode; status?: ReactNode }) {
  return (
    <div className="list-row" style={{ paddingLeft: 0, paddingRight: 0 }}>
      <span className="faint" style={{ display: "inline-flex" }}>{icon}</span>
      <span className="muted" style={{ width: 110 }}>{label}</span>
      <span className="grow truncate">{value}</span>
      {status}
    </div>
  );
}

function AccountBranding({ account }: { account: Account }) {
  const b = account.branding;
  return (
    <Card
      title={account.name}
      meta={brandingProfile(account)}
      actions={<Badge tone={b.enabled ? "ok" : "neutral"}>{b.enabled ? "Active" : "Off"}</Badge>}
    >
      <div className="row wrap" style={{ gap: 24, alignItems: "flex-start" }}>
        <BrandPreview account={account} />
        <div className="grow" style={{ minWidth: 220 }}>
          <Row icon={<Palette size={14} />} label="Profile" value={<strong style={{ fontWeight: 600 }}>{brandingProfile(account)}</strong>} />
          <Row icon={<Image size={14} />} label="Banner" value={<span className="faint">Not uploaded</span>} status={<Badge tone="neutral" dot={false}>Phase 11</Badge>} />
          <Row icon={<Image size={14} />} label="Logo" value={<span className="faint">Not uploaded</span>} status={<Badge tone="neutral" dot={false}>Phase 11</Badge>} />
          <Row
            icon={<Image size={14} />}
            label="Watermark"
            value={b.watermark_asset ?? <span className="faint">Text placeholder</span>}
            status={<span className="mono faint" style={{ fontSize: "var(--fs-xs)" }}>{b.watermark_position.replace("_", " ")} · {Math.round(b.watermark_opacity * 100)}%</span>}
          />
          <Row icon={<Type size={14} />} label="Subtitles" value={account.subtitles.enabled ? `${account.subtitles.style} style · ${account.subtitles.max_words_per_line} words per line${account.subtitles.karaoke ? " · karaoke" : ""}` : "Off"} />
          <Row icon={<Type size={14} />} label="Font" value={b.font} />
          <Row icon={<Palette size={14} />} label="Template" value={<span className="faint">Account default</span>} status={<Badge tone="neutral" dot={false}>Phase 11</Badge>} />
        </div>
      </div>
    </Card>
  );
}

export function Branding() {
  const { accounts } = useCurrentAccount();
  const [params] = useSearchParams();
  const focus = params.get("account");
  const ordered = focus ? [...accounts].sort((a) => (a.slug === focus ? -1 : 1)) : accounts;
  return (
    <>
      <PageHeader
        title="Branding"
        description="What each account's clips look like: watermark, subtitles, font and templates. The preview is drawn from the live configuration."
        actions={<ButtonLink to="/templates">Templates</ButtonLink>}
      />
      <div className="stack">
        {accounts.length === 0 ? <Card><SkeletonRows rows={5} /></Card> : ordered.map((a) => <AccountBranding key={a.slug} account={a} />)}
        <ComingSoon title="Upload banners, logos and watermark files" phase="Phase 11" compact>
          Asset upload and template editing arrive with metadata and branding. Today's values come from the account configuration.
        </ComingSoon>
      </div>
    </>
  );
}
