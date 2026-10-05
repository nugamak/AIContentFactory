import { Image, Palette, Type } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import type { Account } from "../api/types";
import { useBrandingProfile } from "../components/AccountCard";
import { PageHeader } from "../components/PageHeader";
import { Badge, ButtonLink, Card, SkeletonRows } from "../components/primitives";
import { ComingSoon } from "../components/states";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import { useShowUpcoming } from "../lib/useUpcoming";

const POS: Record<string, CSSProperties> = {
  top_right: { top: "6%", right: "6%" },
  top_left: { top: "6%", left: "6%" },
  bottom_right: { bottom: "6%", right: "6%" },
  bottom_left: { bottom: "6%", left: "6%" },
};

/**
 * DEMO schematic of where branding lands on a 9:16 frame. Positions, opacity
 * and font come from the live config; the frame itself is not a render.
 */
export function BrandPreview({ account }: { account: Account }) {
  const { t, f } = useI18n();
  const b = account.branding;
  return (
    <figure className="brand-figure">
      <div className="brand-preview" aria-label={f(t.branding.previewLabel, { name: account.name })} role="img">
        <span className="brand-preview__demo mono">{t.common.demo}</span>
        {b.enabled && (
          <span className="brand-preview__wm" style={{ ...POS[b.watermark_position], opacity: b.watermark_opacity }} translate="no">
            {account.name.toUpperCase()}
          </span>
        )}
        {account.subtitles.enabled && (
          <span className="brand-preview__sub" style={{ fontFamily: b.font }}>
            {t.branding.previewSubtitle}
          </span>
        )}
      </div>
      <figcaption className="brand-figure__caption">{t.branding.previewCaption}</figcaption>
    </figure>
  );
}

function Row({ icon, label, value, status }: { icon: ReactNode; label: string; value: ReactNode; status?: ReactNode }) {
  return (
    <div className="brand-row">
      <span className="faint" style={{ display: "inline-flex" }}>
        {icon}
      </span>
      <span className="muted brand-row__label">{label}</span>
      <span className="brand-row__value">{value}</span>
      {status && <span className="brand-row__status">{status}</span>}
    </div>
  );
}

function AccountBranding({ account }: { account: Account }) {
  const { t, f } = useI18n();
  const brandingProfile = useBrandingProfile();
  const x = t.branding;
  const b = account.branding;
  const phase11 = <Badge tone="neutral" dot={false}>{f(t.common.phase, { n: 11 })}</Badge>;
  return (
    <Card title={account.name} meta={brandingProfile(account)} actions={<Badge tone={b.enabled ? "ok" : "neutral"}>{b.enabled ? x.active : x.off}</Badge>}>
      <div className="row wrap" style={{ gap: 24, alignItems: "flex-start" }}>
        <BrandPreview account={account} />
        <div className="grow" style={{ minWidth: 240 }}>
          <Row icon={<Palette size={14} />} label={x.profile} value={<strong style={{ fontWeight: 600 }}>{brandingProfile(account)}</strong>} />
          <Row icon={<Image size={14} />} label={x.banner} value={<span className="faint">{x.notUploaded}</span>} status={phase11} />
          <Row icon={<Image size={14} />} label={x.logo} value={<span className="faint">{x.notUploaded}</span>} status={phase11} />
          <Row
            icon={<Image size={14} />}
            label={x.watermark}
            value={b.watermark_asset ?? <span className="faint">{x.textPlaceholder}</span>}
            status={
              <span className="mono faint" style={{ fontSize: "var(--fs-xs)" }}>
                {b.watermark_position} · {Math.round(b.watermark_opacity * 100)}%
              </span>
            }
          />
          <Row
            icon={<Type size={14} />}
            label={x.subtitles}
            value={account.subtitles.enabled ? f(x.subtitleValue, { style: account.subtitles.style, n: account.subtitles.max_words_per_line }) + (account.subtitles.karaoke ? x.karaoke : "") : t.common.off}
          />
          <Row icon={<Type size={14} />} label={x.font} value={b.font} />
          <Row icon={<Palette size={14} />} label={x.template} value={<span className="faint">{x.accountDefault}</span>} status={phase11} />
        </div>
      </div>
    </Card>
  );
}

/** One account's branding: the account comes from the URL, never from a page selector (spec §7). */
export function Branding() {
  const { t, f } = useI18n();
  const x = t.branding;
  const { account, slug } = useCurrentAccount();
  const [upcoming] = useShowUpcoming();
  return (
    <>
      <PageHeader
        eyebrow={account ? f(t.discovery.eyebrow, { name: account.name }) : undefined}
        title={x.title}
        description={x.description}
        actions={upcoming && slug ? <ButtonLink to={accountPath(slug, "templates")}>{x.templates}</ButtonLink> : undefined}
      />
      <div className="stack">
        {account ? <AccountBranding account={account} /> : <Card><SkeletonRows rows={5} /></Card>}
        <ComingSoon title={x.uploadTitle} phase={f(t.common.phase, { n: 11 })} compact>
          {x.uploadText}
        </ComingSoon>
      </div>
    </>
  );
}
