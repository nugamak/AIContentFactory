import fs from "node:fs";
import { fileURLToPath } from "node:url";
import { resolve, dirname } from "node:path";
import { build } from "vite";
const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const id = resolve(here, "index.tsx");
const out = resolve(here, "out");
// Only the explicitly requested study may resolve the lab's local Three.js.
const living = process.argv.includes("--living");
const three = resolve(process.env.KD_THREE_ROOT || root + "/node_modules/three");
const notices = [];
if (living) {
  const pkg = JSON.parse(fs.readFileSync(resolve(three, "package.json"), "utf8"));
  if (pkg.name !== "three" || pkg.version !== "0.180.0" || pkg.license !== "MIT")
    throw Error("Point KD_THREE_ROOT at Three.js 0.180.0 (MIT)");
  notices.push("three 0.180.0 (MIT)\n" + fs.readFileSync(resolve(three, "LICENSE"), "utf8"));
}
fs.mkdirSync(out, { recursive: true });
const result = await build({
  configFile: false,
  root,
  logLevel: "error",
  publicDir: false,
  resolve: { alias: living ? [
    { find: "./livingSlot", replacement: resolve(here, "living/Living.jsx") },
    { find: /^three$/, replacement: resolve(three, "build/three.module.js") },
    { find: "three/addons", replacement: resolve(three, "examples/jsm") },
  ] : [] },
  oxc: { jsx: { runtime: "automatic" } },
  build: {
    write: false,
    assetsInlineLimit: 1000000,
    cssCodeSplit: false,
    rolldownOptions: { input: id, output: { format: "iife" } },
  },
});
const set = (Array.isArray(result) ? result[0] : result).output;
const css = set.find((x) => x.fileName.endsWith(".css")).source;
const code = set.find((x) => x.type === "chunk").code;
const licences = notices;
const modules = new Set();
for (const chunk of set)
  if (chunk.modules)
    for (const path of Object.keys(chunk.modules)) {
      const m = path.match(/node_modules\/((?:@[^/]+\/)?[^/]+)/);
      if (m) modules.add(m[1]);
    }
for (const dep of [...modules, "@fontsource-variable/inter", "@fontsource-variable/jetbrains-mono"]
  .filter((v, i, a) => a.indexOf(v) === i)
  .sort()) {
  if (living && dep === "three") continue;
  const folder = root + "/node_modules/" + dep;
  if (!fs.existsSync(folder)) continue;
  const info = JSON.parse(fs.readFileSync(folder + "/package.json", "utf8"));
  const files = fs.readdirSync(folder).filter((n) => /^(license|licence|ofl|copyright)([-_.]|$)/i.test(n));
  if (!files.length && dep === "react-compiler-runtime") files.push("../react/LICENSE");
  if (!files.length) throw Error("Missing license " + dep);
  licences.push(
    dep +
      " " +
      info.version +
      " (" +
      info.license +
      ")\n" +
      files.map((n) => fs.readFileSync(folder + "/" + n, "utf8")).join("\n"),
  );
}
const escape = (s) => s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const html =
  '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data: blob:; media-src blob:; font-src data:; connect-src \'none\'; base-uri \'none\'"><title>Factory · AI-команда для контента</title><style>' +
  css +
  '</style></head><body><div id="root"></div><template id="open-source-notices"><pre>' +
  escape(licences.join("\n\n")) +
  "</pre></template><script>" +
  code.replace(/<\/script/gi, "<\\/script") +
  "</script></body></html>";
fs.writeFileSync(resolve(out, living ? "Living.html" : "Team-Studio.html"), html);
fs.writeFileSync(resolve(out, living ? "Living-notices.txt" : "Third-party-notices.txt"), licences.join("\n\n"));
console.log(
  "Offline bytes",
  Buffer.byteLength(html),
  licences.length,
  "notices",
  set.map((s) => s.fileName).join(" "),
);
