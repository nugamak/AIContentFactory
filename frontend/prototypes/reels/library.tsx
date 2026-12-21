import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { FormatBrowser } from "../../src/creative/FormatBrowser";
import type { Reel } from "../../src/creative/reels";
import "./library.css";

const films: Reel[] = JSON.parse(document.getElementById("private-reels")?.textContent ?? "[]");
function Study() {
  const [lang,change] = useState<"ru" | "en">(new URLSearchParams(location.search).get("lang") === "en" ? "en" : "ru");
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  const ru = lang === "ru";
  return <>
    <nav>
      <a href={"Landing-private.html?lang="+lang+"#reels"}>← KadrDeck</a>
      <strong>Creative Library</strong>
      <button type="button" onClick={()=>change(ru?"en":"ru")}>{ru?"EN":"RU"}</button>
    </nav>
    <p>{ru?"Локальные примеры. Авторство и права на публикацию требуют проверки.":
      "Private examples. Authorship and display rights require verification."}</p>
    <FormatBrowser slug="local" lang={lang} supplied={films} initialId={location.hash.slice(1)}/>
  </>;
}
if (location.protocol === "file:") createRoot(document.querySelector("main")!).render(<Study/>);
