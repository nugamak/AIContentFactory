// node --experimental-strip-types prototypes/reels/build.mjs /owner/reviewed-pack /owner/landing-study.html
import { build } from "vite";
import { readFileSync, realpathSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { dirname, join, relative, isAbsolute, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { showcase } from "../../src/creative/reels.ts";

import { privateStudy } from "./private.ts";

const wide = process.argv[4] === "--private-wide";
const privateOnly = (wide || process.argv[4] === "--private") && process.argv.length === 5;
if (!privateOnly && process.argv.length !== 4) throw Error("Supply reviewed pack and local HTML study paths.");
const dir = realpathSync(process.argv[2]);
const read = file => {
  const path = realpathSync(join(dir,file));
  const rel = relative(dir,path);
  if (rel.startsWith("..") || isAbsolute(rel)) throw Error("External file");
  return readFileSync(path);
};
const manifest = JSON.parse(read(privateOnly ? "Collection.json" : "Showcase.json").toString("utf8"));
const studyPack = privateOnly ? privateStudy(manifest, JSON.parse(read("Arc.json").toString("utf8")), wide ? "wide" : "portrait") : null;
const cards = studyPack?.collection ?? showcase(manifest, "local-review");
if (!cards.length || cards.length !== manifest.length) throw Error("Review all rights and active assets before building.");
for (const row of cards) {
  for (const [file,hash] of [[row.preview,row.previewHash],[row.poster,row.posterHash]]) {
    if (createHash("sha256").update(read(file)).digest("hex") !== hash) throw Error("Checksum mismatch for " + row.id);
  }
}
const study = readFileSync(process.argv[3],"utf8");
if (!study.includes("</body>") || !study.includes("</head>") || study.includes('id="approved-reels"')) throw Error("Supply a clean studio landing study.");
const here = dirname(fileURLToPath(import.meta.url));
async function bundle(entry, template, rows, key, file) {
  const built = await build({
    configFile:false, publicDir:false, root:resolve(here,"../.."),
    oxc:{jsx:{runtime:"automatic"}},
    build:{write:false,cssCodeSplit:false,rolldownOptions:{input:join(here,entry),output:{format:"iife"}}},
  });
  const output = (Array.isArray(built) ? built[0] : built).output;
  const css = output.find(asset => asset.fileName.endsWith(".css")).source;
  const code = output.find(item => item.type === "chunk").code.replace(/<\/script/gi,"<\\/script");
  const data = JSON.stringify(rows).replaceAll("<","\\u003c");
  const scripts = '<script id="'+key+'" type="application/json">'+data+"</script><script>"+code+"</script>";
  const html = template.replace("</head>",()=>"<style>"+css+"</style></head>").replace("</body>",()=>scripts+"</body>");
  writeFileSync(join(dir,file),html,{flag:"wx"});
}

if (studyPack) {
  if (!study.includes('Content-Security-Policy') || study.includes('id="private-reels"')) throw Error("Use the offline study");
  await bundle("mount.tsx",study,studyPack.arc,"private-reels","Landing-private.html");
  const shell = `<!doctype html><html lang="ru"><head><meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline';style-src 'unsafe-inline';img-src 'self' blob: data:;media-src 'self' blob:;font-src data:;base-uri 'none'">
  <title>KadrDeck · Creative Library</title></head><body><main></main></body></html>`;
  await bundle("library.tsx",shell,cards,"private-reels","Library-private.html");
} else {
  await bundle("mount.tsx",study,cards,"approved-reels","Landing-study.html");
}
