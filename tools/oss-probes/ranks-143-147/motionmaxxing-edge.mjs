import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {join, resolve} from "node:path";
import {platform, release} from "node:os";
import {pathToFileURL} from "node:url";

const [dir, playwrightModule, executablePath] = process.argv.slice(2);
const scratch = resolve(dir);
const {chromium} = await import(pathToFileURL(resolve(playwrightModule)));
const motion = join(scratch, "motion.js");
const gsap = join(scratch, "gsap.min.js");
const hash = (p) => createHash("sha256").update(readFileSync(p)).digest("hex");
const browser = await chromium.launch({executablePath, headless: true, args: ["--disable-background-networking"]});
try {
  const page = await browser.newPage({viewport: {width: 320, height: 180}});
  let externalRequests = 0;
  await page.route("**/*", route => {
    externalRequests += 1;
    return route.abort();
  });
  await page.setContent('<main id="main"><div id="banner" style="position:absolute;left:20px;top:15px">Фабрика</div></main>');
  await page.addScriptTag({path: gsap});
  await page.addScriptTag({path: motion});
  const result = await page.evaluate(async () => {
    const film = Motion.film({fps: 30, duration: 2, width: 320, height: 180});
    film.show("#banner", 10, 40);
    film.kf("#banner", "x", [[10, 0], [30, 80, "none"]]);
    film.kf("#banner", "opacity", [[10, 0], [30, 1, "none"]]);
    await Motion.loaded();
    const banner = document.querySelector("#banner");
    const inspect = frames => frames.map(frame => {
      film.seek(frame / 30);
      const style = getComputedStyle(banner);
      return {
        frame, visible: style.visibility === "visible", x: banner.getBoundingClientRect().left,
        alpha: Number(style.opacity), text: banner.textContent,
      };
    });
    let sequential = inspect([9, 10, 20, 39, 40]);
    let jumped = inspect([40, 20, 9, 39, 10]).sort((a,b) => a.frame - b.frame);
    const emptyWithCps = (() => {
      try { Motion.cadence("", {cps: 10}); return "accepted"; }
      catch (error) { return error.name; }
    })();
    return {sequential, jumped, selfCheck: Motion.selfTest(film), emptyWithCps};
  });
  assert.deepEqual(result.sequential, result.jumped);
  assert.deepEqual(result.sequential.map(x => x.visible), [false, true, true, true, false]);
  assert.deepEqual(result.sequential[2], {frame: 20, visible: true, x: 60, alpha: 0.5, text: "Фабрика"});
  assert.equal(result.selfCheck.ok, true);
  assert.equal(result.emptyWithCps, "TypeError");
  assert.equal(externalRequests, 0);
  const receipt = {
    motion_sha256: hash(motion), gsap_sha256: hash(gsap), edge: browser.version(),
    node: process.version, os: platform() + " " + release(), externalRequests,
    ...result,
  };
  writeFileSync(join(scratch, "motion-result.json"), JSON.stringify(receipt, null, 2));
  process.stdout.write(JSON.stringify(receipt) + "\n");
} finally {
  await browser.close();
}
