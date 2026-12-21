import { createRoot } from "react-dom/client";
import { ReelWall } from "../../src/landing/ReelWall";
import type { Reel } from "../../src/creative/reels";

// For a local copy of the #269 study only. In React, render ReelWall directly.
const media = document.getElementById("approved-reels");
const films: Reel[] = JSON.parse(media?.textContent ?? "[]");
function attach(anchor: Element) {
  const holder = document.createElement("div");
  anchor.after(holder);
  const root = createRoot(holder);
  const render = () => root.render(<ReelWall localReview items={films} lang={document.documentElement.lang === "en" ? "en" : "ru"} />);
  render();
  const languages = new MutationObserver(render);
  languages.observe(document.documentElement, { attributes:true, attributeFilter:["lang"] });
  if (location.hash === "#reels") requestAnimationFrame(() => document.getElementById("reels")?.scrollIntoView());
}
const anchor = document.getElementById("examples");
if (anchor) attach(anchor);
else {
  const watch = new MutationObserver(() => {
    const target = document.getElementById("examples");
    if (target) { watch.disconnect(); attach(target); }
  });
  watch.observe(document.body,{childList:true,subtree:true});
}
