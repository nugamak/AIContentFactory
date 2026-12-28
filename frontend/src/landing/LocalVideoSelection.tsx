import { useEffect, useRef, useState } from "react";
import { FolderOpen, X } from "lucide-react";
import { folderRows, type Reel } from "../creative/reels";
import { ExpandingVideoPanels } from "./ExpandingVideoPanels";
import "./local-video.css";

// The only inputs are files the viewer has just picked. A folder does not
// authorize a public showcase, a recipe binding or a model claim.
export function LocalVideoSelection({ lang }: { lang: "ru" | "en" }) {
  const ru = lang === "ru";
  const [clips, setClips] = useState<Reel[]>([]);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(false);
  const request = useRef(0);
  const urls = useRef<string[]>([]);
  const picker = useRef<HTMLInputElement>(null);
  const openButton = useRef<HTMLButtonElement>(null);
  const release = () => urls.current.splice(0).forEach(url => URL.revokeObjectURL(url));

  useEffect(() => () => {
    request.current++;
    release();
  }, []);

  function close() {
    request.current++;
    release();
    setClips([]);
    setLoading(false);
    setError(false);
    openButton.current?.focus();
  }

  async function load(files: File[]) {
    const current = ++request.current;
    const pending: string[] = [];
    setError(false);
    setLoading(true);
    try {
      const rows = await folderRows(files, [], file => {
        const url = URL.createObjectURL(file);
        pending.push(url);
        return url;
      }, "wide-preview");
      if (!rows.length) throw Error("No enabled landscape clips");
      if (current !== request.current) return;
      release();
      urls.current = pending.splice(0);
      setClips(rows);
    } catch {
      if (current === request.current) setError(true);
    } finally {
      pending.forEach(url => URL.revokeObjectURL(url));
      if (current === request.current) setLoading(false);
    }
  }

  const items = clips.map(clip => ({
    id: clip.id, title: clip.title[lang], category: clip.category[lang],
    shortLabel: clip.title[lang], duration: clip.seconds,
    poster: clip.poster!, src: clip.preview!,
  }));
  const description = ru
    ? "Референсы из вашей папки · Только для локального просмотра"
    : "References from your folder · Local viewing only";

  return <section className="landing-width kd-local" aria-label={ru ? "Локальные видео" : "Local videos"}>
    <div className="kd-local-toolbar">
      <div>
        <strong>{ru ? "Локальная подборка" : "Local collection"}</strong>
        <p id="kd-local-help">{items.length
          ? (ru ? "Подборка открыта до перезагрузки страницы." : "This collection stays open until you reload the page.")
          : (ru ? "Выберите папку с Collection.json и превью. Файлы останутся на этом устройстве."
                : "Choose a folder with Collection.json and previews. Files stay on this device.")}</p>
      </div>
      <div className="kd-local-buttons">
        <input hidden type="file" multiple ref={node => {
          node?.setAttribute("webkitdirectory", "");
          picker.current = node;
        }} onChange={event => {
          const files = Array.from(event.currentTarget.files ?? []);
          event.currentTarget.value = "";
          if (files.length) void load(files);
        }}/>
        <button ref={openButton} type="button" className="landing-button"
          aria-describedby="kd-local-help" onClick={() => picker.current?.click()}>
          <FolderOpen aria-hidden/>
          {items.length ? (ru ? "Сменить папку" : "Change folder") : (ru ? "Открыть папку" : "Open folder")}
        </button>
        {(items.length > 0 || loading) && <button type="button" className="landing-button"
          aria-label={ru ? "Закрыть подборку" : "Close collection"} onClick={close}><X aria-hidden/></button>}
      </div>
    </div>
    <div className="kd-local-feedback" role="status">{loading
      ? (ru ? "Чтение подборки…" : "Reading collection…")
      : error ? (ru ? "Не удалось открыть подборку. Проверьте Collection.json, горизонтальные MP4 и постеры WebP."
                    : "Could not open the collection. Check Collection.json, enabled landscape MP4s and WebP posters.")
      : items.length ? (ru ? "Открыто роликов — " : "Clips opened — ") + items.length : ""}</div>
    {items.length > 0 && <div className="kd-local-gallery">
      <ExpandingVideoPanels key={items[0]!.src} items={items} copy={ru ? {
        heading:"Сюжеты", label:"Видеоподборка", source:description, seconds:"с", locale:"ru",
        previous:"Предыдущий ролик", next:"Следующий ролик", play:"Воспроизвести", pause:"Пауза",
        unavailable:"Видео недоступно",
      } : {heading:"Scenes", source:description}}/>
    </div>}
  </section>;
}
