import type { OpenEditOptions } from "./types";

export function OpenEditSettings({ value, available, disabled, lang, id, onChange }: {
  value: OpenEditOptions | null;
  available: boolean;
  disabled: boolean;
  lang: string;
  id: string;
  onChange: (value: OpenEditOptions | null) => void;
}) {
  const t = (ru: string, en: string) => lang === "ru" ? ru : en;
  return <fieldset className="review-section">
    <legend>{t("Локальная обработка", "Local finishing")}</legend>
    <label>
      <input type="checkbox" checked={value !== null} disabled={disabled || (!available && !value)}
        aria-describedby={id} onChange={event => onChange(event.target.checked
          ? { quality: "balanced", preset: "highlight", safe_zone: "shorts" } : null)} />{" "}
      {t("Анимированные субтитры OpenEdit", "OpenEdit animated captions")}
    </label>
    <p id={id} className="review-muted">{available
      ? t("До 30 секунд, вертикальный master 9:16. Сохраните новую версию, затем просмотрите и одобрите её master.",
          "Up to 30 seconds in a vertical 9:16 master. Save a new version, then play and approve its master.")
      : t("Локальный OpenEdit недоступен. Смените режим, чтобы создать версию без него.",
          "Local OpenEdit is unavailable. Switch it off to create a version with standard captions.")}</p>
    {value && <>
      <label className="review-field">{t("Качество OpenEdit", "OpenEdit quality")}
        <select value={value.quality} disabled={disabled || !available} onChange={event => onChange({
          ...value, quality: event.target.value as OpenEditOptions["quality"],
        })}>
          <option value="balanced">{t("Сбалансированное", "Balanced")}</option>
          <option value="high">{t("Высокое", "High")}</option>
        </select>
      </label>
      <label className="review-field">{t("Вид субтитров", "Caption style")}
        <select value={value.preset} disabled={disabled || !available} onChange={event => onChange({
          ...value, preset: event.target.value as OpenEditOptions["preset"],
        })}>
          <option value="highlight">{t("С цветовым выделением", "Highlight")}</option>
          <option value="compact">{t("Компактный", "Compact")}</option>
        </select>
      </label>
      <label className="review-field">{t("Зона расположения субтитров", "Caption safe zone")}
        <select value={value.safe_zone} disabled={disabled || !available} onChange={event => onChange({
          ...value, safe_zone: event.target.value as OpenEditOptions["safe_zone"],
        })}>
          <option value="shorts">YouTube Shorts</option>
          <option value="reels">Instagram Reels</option>
          <option value="tiktok">TikTok</option>
        </select>
      </label>
    </>}
  </fieldset>;
}
