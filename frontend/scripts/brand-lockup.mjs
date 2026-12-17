// Emit a standalone transparent SVG for non-React consumers. No font or linked image files.
import { readFile } from "node:fs/promises";

const [, , orientation = "stacked", ground = "dark"] = process.argv;
const sizes = {
  stacked: [720, 520, "translate(110 20)", "translate(40 388)"],
  horizontal: [982, 208, "translate(8 9) scale(.54)", "translate(330 48)"],
};
if (!Object.hasOwn(sizes, orientation) || !["dark", "light"].includes(ground)) {
  throw new Error("Usage: node scripts/brand-lockup.mjs [stacked|horizontal] [dark|light]");
}

async function artwork(name) {
  const svg = await readFile(new URL(`../src/brand/${name}.svg`, import.meta.url), "utf8");
  const content = svg.match(/<\/title>\s*([\s\S]+)\s*<\/svg>/)?.[1];
  if (!content) throw new Error(`Missing SVG artwork in ${name}`);
  return content.trimEnd();
}

const [width, height, symbol, label] = sizes[orientation];
const letters = await artwork("wordmark");
console.log(`<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="KadrDeck">
  <title>KadrDeck</title>
  <g transform="${symbol}">
${await artwork("kd")}
  </g>
  <g transform="${label}">
${ground === "light" ? letters.replace("#E8EAED", "#11131B") : letters}
  </g>
</svg>`);
