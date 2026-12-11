import { useEffect, useState } from "react";
import { useLocalCopy } from "./socialTools";

export type BannerGrant = { digest: string; rights: "OWN" | "LICENSED"; evidence: string; start_s: number; end_s: number };
export type BannerDraft = Omit<BannerGrant, "digest"> & { digest?: string; file?: File };

export function validBanner(banner: BannerDraft | null) {
  return !banner || (!!(banner.file || banner.digest) && !!banner.evidence.trim() &&
    Number.isInteger(banner.start_s) && Number.isInteger(banner.end_s) &&
    banner.start_s >= 0 && banner.start_s < banner.end_s && banner.end_s <= 15);
}

export function DailyPartnerBanner({ value, onChange, disabled }: {
  value: BannerDraft | null; onChange: (value: BannerDraft | null) => void; disabled: boolean;
}) {
  const t = useLocalCopy();
  const [preview, setPreview] = useState("");
  const [problem, setProblem] = useState("");
  const file = value?.file;
  useEffect(() => {
    if (!file) { setPreview(""); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  return <fieldset disabled={disabled} className="stack-sm daily-profile-fields">
    <legend>{t("Партнёрский баннер", "Partner banner")}</legend>
    <label><input type="checkbox" checked={!!value} onChange={event => {
      setProblem("");
      onChange(event.target.checked ? { rights: "LICENSED", evidence: "", start_s: 0, end_s: 5 } : null);
    }}/> {t("Наложить PNG поверх видео", "Overlay a PNG on the video")}</label>
    {value && <>
      <label>{t("Баннер PNG (до 4 МиБ)", "Banner PNG (up to 4 MiB)")}
        <input className="daily-banner-file" type="file" accept=".png,image/png" onChange={event => {
          const next = event.target.files?.[0];
          if (!next) return;
          if (next.size > 4 * 1024 * 1024 || !/\.png$/i.test(next.name)) {
            event.target.value = "";
            setProblem(t("Выберите PNG до 4 МиБ.", "Choose a PNG up to 4 MiB."));
            onChange({...value, file: undefined, digest: undefined});
          } else {
            setProblem(""); onChange({...value, file: next, digest: undefined});
          }
        }}/></label>
      {preview && <figure className="daily-banner-preview">
        <div><img src={preview} alt={t("Выбранный баннер", "Selected banner")} /></div>
        <figcaption>{t("Положение баннера в вертикальном кадре", "Banner placement in a vertical frame")}</figcaption>
      </figure>}
      {value.digest && <small>{t("Сохранённый PNG", "Saved PNG")} · <code>{value.digest.slice(0,12)}</code></small>}
      <p>{t("Баннер появится вверху по центру. Маркировка рекламы на площадке задаётся отдельно.",
        "Appears at the top center. Platform advertising disclosure is a separate step.")}</p>
      <div className="daily-banner-timing">
      <label>{t("Показывать с секунды", "Show from second")} <input className="input" type="number" min={0} max={14}
        value={Number.isFinite(value.start_s) ? value.start_s : ""} onChange={e => onChange({...value, start_s:e.target.valueAsNumber})}/></label>
      <label>{t("Скрыть на секунде", "Hide at second")} <input className="input" type="number" min={1} max={15}
        value={Number.isFinite(value.end_s) ? value.end_s : ""} onChange={e => onChange({...value, end_s:e.target.valueAsNumber})}/></label>
      </div>
      {value.start_s >= value.end_s && <p role="status">{t("Конец показа должен быть позже начала.", "The end must be later than the start.")}</p>}
      <label>{t("Права на баннер", "Banner rights")} <select className="input" value={value.rights}
        onChange={e => onChange({...value, rights:e.target.value as BannerGrant["rights"]})}>
        <option value="OWN">{t("Собственный", "Owned")}</option><option value="LICENSED">{t("По лицензии", "Licensed")}</option></select></label>
      <label>{t("Основание рекламного использования", "Permission for promotional use")}
        <input className="input" maxLength={300} value={value.evidence} onChange={e => onChange({...value, evidence:e.target.value})}/></label>
      {problem && <p role="alert">{problem}</p>}
    </>}
  </fieldset>;
}
