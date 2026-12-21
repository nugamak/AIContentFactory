// node --experimental-strip-types prototypes/reels/build.mjs /owner/reviewed-pack /owner/landing-study.html
import { build } from "vite";
import { readFileSync, realpathSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { dirname, join, relative, isAbsolute, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { showcase } from "../../src/creative/reels.ts";

if (process.argv.length !== 4) throw Error("Supply reviewed pack and local HTML study paths.");
const dir = realpathSync(process.argv[2]);
const read = file => {
  const path = realpathSync(join(dir,file));
  const rel = relative(dir,path);
  if (rel.startsWith("..") || isAbsolute(rel)) throw Error("External file");
  return readFileSync(path);
};
const manifest = JSON.parse(read("Showcase.json").toString("utf8"));
const cards = showcase(manifest,12);
if (!cards.length || cards.length !== manifest.length) throw Error("Review all rights and active assets before building.");
for (const row of cards) {
  for (const [file,hash] of [[row.preview,row.previewHash],[row.poster,row.posterHash]]) {
    if (createHash("sha256").update(read(file)).digest("hex") !== hash) throw Error("Checksum mismatch for " + row.id);
  }
}
const study = readFileSync(process.argv[3],"utf8");
if (!study.includes("</body>") || !study.includes("</head>") || study.includes('id="approved-reels"')) throw Error("Supply a clean studio landing study.");
const here = dirname(fileURLToPath(import.meta.url));
const built = await build({
  configFile:false, publicDir:false, root:resolve(here,"../.."),
  oxc:{jsx:{runtime:"automatic"}},
  build:{write:false,cssCodeSplit:false,rolldownOptions:{input:join(here,"mount.tsx"),output:{format:"iife"}}},
});
const output = (Array.isArray(built) ? built[0] : built).output;
const css = output.find(asset => asset.fileName.endsWith(".css")).source;
const code = output.find(item => item.type === "chunk").code.replace(/<\/script/gi,"<\\/script");
const data = JSON.stringify(cards).replaceAll("<","\\u003c");
const scripts = '<script id="approved-reels" type="application/json">'+data+"</script><script>"+code+"</script>";
// The local study must be able to display packaged WebP files. Never edit a served policy here.
const html = study.replace("</head>",()=>"<style>"+css+"</style></head>").replace("</body>",()=>scripts+"</body>");
writeFileSync(join(dir,"Landing-study.html"),html,{flag:"wx"});
