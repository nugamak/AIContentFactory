import { createRoot } from "react-dom/client";
import { ReelWall } from "../../src/landing/ReelWall";
import { ReelArc } from "./ReelArc";
import type { Reel } from "../../src/creative/reels";

// For a local copy of the #269 study only. In React, render ReelWall directly.
const privateMedia = document.getElementById("private-reels");
const media = privateMedia ?? document.getElementById("approved-reels");
const films: Reel[] = JSON.parse(media?.textContent ?? "[]");
function attach(anchor: Element) {
  const holder = document.createElement("div");
  anchor.after(holder);
  const root = createRoot(holder);
  const render = () => {
    const lang = document.documentElement.lang === "en" ? "en" : "ru";
    root.render(privateMedia ? <ReelArc items={films} lang={lang}/> :
      <ReelWall localReview items={films} lang={lang}/>);
  };
  render();
  const languages = new MutationObserver(render);
  languages.observe(document.documentElement, { attributes:true, attributeFilter:["lang"] });
  if (location.hash === "#reels") void document.fonts.ready.then(() => requestAnimationFrame(() => {
    if (location.hash === "#reels") document.getElementById("reels")?.scrollIntoView({behavior:"instant"});
  }));
}
const anchor = document.getElementById("examples");
if (privateMedia && location.protocol !== 'file:') privateMedia.remove();
else if (anchor) attach(anchor);
else {
  const watch = new MutationObserver(() => {
    const target = document.getElementById("examples");
    if (target) { watch.disconnect(); attach(target); }
  });
  watch.observe(document.body,{childList:true,subtree:true});
}
