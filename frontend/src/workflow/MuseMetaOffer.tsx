import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { Badge, Button, Card } from "../components/primitives";
import { useI18n } from "../i18n";
import { META_ESTIMATE, museRoot, museStudio, validDigest, validDoc, validUlid } from "./MuseResult";

export type MetaOffer = {
  model: string; duration: number; ratio: string; resolution: string;
  estimate_micros: number; currency: string; enabled: boolean; request_sha256: string;
};

export function validOffer(offer?: MetaOffer): offer is MetaOffer {
  return !!offer && offer.model === "muse-video-2.0" && offer.duration === 15 && offer.ratio === "9:16" &&
    offer.resolution === "720p" && offer.currency === "USD" && offer.estimate_micros === META_ESTIMATE &&
    typeof offer.enabled === "boolean" && validDigest(offer.request_sha256);
}

export function metaEstimate(locale: string) {
  return (META_ESTIMATE / 1_000_000).toLocaleString(locale, { style: "currency", currency: "USD" });
}

type Receipt = { id: string; account_id: string; job_id: string };
type Source = { account_id: string; id: string; job_id: string | null; sha256: string; prompt: string };

export function MuseMetaOffer({ slug, source, offer, refreshing }: {
  slug: string; source: Source; offer: MetaOffer; refreshing: boolean;
}) {
  const { lang, locale } = useI18n();
  const ru = lang === "ru";
  const cost = metaEstimate(locale);
  const navigate = useNavigate();
  const [confirmed, setConfirmed] = useState(false);
  // Keep the tab read-only after dispatch, including a lost reply. The API owns cross-session deduplication.
  const key = ["muse-meta", source.account_id, source.id, offer.request_sha256].join(":");
  const [sent, setSent] = useState(() => {
    try { return sessionStorage.getItem(key) !== null; } catch { return true; }
  });
  const submit = useMutation({
    retry: false, networkMode: "always",
    mutationFn: async () => {
      if (sessionStorage.getItem(key) !== null) throw new Error("META_ALREADY_SENT");
      sessionStorage.setItem(key, "1");
      const saved = await api<Receipt>(museRoot(slug) + "/" + source.id + "/meta", "POST", {
        sha256: source.sha256, request_sha256: offer.request_sha256, confirmed: true,
      });
      if (!validDoc(saved.id) || saved.id === source.id || saved.account_id !== source.account_id ||
          !validUlid(saved.job_id) || saved.job_id === source.job_id)
        throw new Error("META_BINDING_CHANGED");
      return saved;
    },
  });
  const send = () => {
    if (!offer.enabled || !confirmed || refreshing || sent) return;
    setSent(true);
    submit.mutate(undefined, { onSuccess: saved => navigate(museStudio(slug) + "&doc=" + saved.id) });
  };
  return <Card title={ru ? "Отдельный запрос в Meta" : "Separate Meta request"}
    meta={<Badge tone="warn">{ru ? "Оценка " : "Estimate "}{cost}</Badge>}>
    <div className="stack-sm">
      <div className="export-meta">
        <strong translate="no">{offer.model} · {offer.duration} {ru ? "с" : "s"} · {offer.ratio} · {offer.resolution}</strong>
        <p>{source.prompt}</p>
      </div>
      <details>
        <summary>{ru ? "SHA-256 запроса в Meta" : "Meta request SHA-256"}</summary>
        <code translate="no">{offer.request_sha256}</code>
      </details>
      {submit.isPending ? <span role="status">{ru ? "Сохраняем запрос…" : "Saving request…"}</span> :
        sent ? <div role="alert">
          {ru ? "Повторная отправка заблокирована. Проверьте статус в списке версий. " :
            "Resubmission is blocked. Check the status in saved versions. "}
          <Link to={museStudio(slug)}>{ru ? "Сохранённые версии" : "Saved versions"}</Link>
        </div> : !offer.enabled ? <p>{ru ? "Новый запрос в Meta недоступен. В Review выше показан локальный тест." :
          "External generation is disabled. The Review link above opens the local test."}</p> : <>
          <label className="export-consent">
            <input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
            {ru ? "Разрешаю передать это описание в Meta для одного платного запуска. Списание возможно даже при потере ответа." :
              "I agree to send this prompt to Meta for one paid generation. I may be charged even if the response is lost."}
          </label>
          <div><Button variant="primary" disabled={!confirmed || refreshing} onClick={send}>
            {ru ? "Отправить в Meta" : "Send to Meta"} · ≈ {cost}
          </Button></div>
        </>}
    </div>
  </Card>;
}
