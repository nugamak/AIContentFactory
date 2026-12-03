/** Render and validate a MakeHuman speech take with provisioned Three.js, Chromium and FFmpeg. */
import { createHash } from "node:crypto";
import { readFile, writeFile, mkdtemp, rename, rm, rmdir, stat } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import { once } from "node:events";

const [take, wav, dependencyDir, browserPath, ffmpeg, output] = process.argv.slice(2);
if (!output) throw new Error("Provide TAKE WAV VALIDATOR_AND_THREE_NODE_MODULES CHROMIUM FFMPEG NEW_OUTPUT_DIR");
if (await stat(output).catch(() => null)) throw new Error("Choose a fresh output directory");
const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright-core");
const require = createRequire(join(resolve(dependencyDir), "entry.cjs"));
const validator = require("./gltf-validator");
const three = join(resolve(dependencyDir), "three");
const hash = data => createHash("sha256").update(data).digest("hex");
const receipt = JSON.parse(await readFile(join(take, "receipt.json")));
const model = await readFile(join(take, "portrait.gltf"));
if (hash(model) !== receipt.gltf_sha256 || hash(await readFile(wav)) !== receipt.wav_sha256)
  throw new Error("The supplied glTF or recording differs from its receipt");
const validation = await validator.validateBytes(new Uint8Array(model));
if (validation.issues.numErrors || validation.issues.numWarnings) throw new Error(JSON.stringify(validation.issues));
const modules = new Map([
  ["/three.module.js", "build/three.module.js"], ["/three.core.js", "build/three.core.js"],
  ["/loaders/GLTFLoader.js", "examples/jsm/loaders/GLTFLoader.js"],
  ["/utils/BufferGeometryUtils.js", "examples/jsm/utils/BufferGeometryUtils.js"],
]);
const browser = await chromium.launch({ executablePath: resolve(browserPath),
  args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
    "--proxy-server=http://127.0.0.1:1", "--proxy-bypass-list=<-loopback>"] });
const stage = await mkdtemp(join(dirname(resolve(output)), ".portrait-"));
try {
  const page = await browser.newPage();
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.origin !== "http://127.0.0.1") return route.abort();
    if (url.pathname === "/") return route.fulfill({ contentType: "text/html",
      body: '<script type="importmap">{"imports":{"three":"/three.module.js"}}</script>' });
    if (url.pathname === "/portrait.gltf") return route.fulfill({ contentType: "model/gltf+json", body: model });
    const file = modules.get(url.pathname);
    if (!file) return route.abort();
    return route.fulfill({ contentType: "text/javascript", body: await readFile(join(three, file)) });
  });
  await page.goto("http://127.0.0.1");
  const { images, frameKeys } = await page.evaluate(async ({ fps, shapes, frames, articulation }) => {
    const T = await import("three");
    const { GLTFLoader } = await import("/loaders/GLTFLoader.js");
    const gltf = await new GLTFLoader().loadAsync("/portrait.gltf");
    const scene = new T.Scene();
    scene.background = new T.Color(0x26373c);
    scene.add(gltf.scene);
    const camera = new T.PerspectiveCamera(28, 4/5, .01, 4);
    camera.position.set(.03, .014, .77);
    camera.lookAt(0, -.02, .014);
    scene.add(new T.HemisphereLight(0xfff1df, 0x7d919e, 1.25));
    for (const [location, color, power] of [[[-2.8, 2, 2.4], 0xffe6cd, 2.6], [[2, 1, -2], 0xf0f6ff, 2.4]]) {
      const light = new T.DirectionalLight(color, power);
      light.position.set(...location);
      scene.add(light);
    }
    const renderer = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setSize(480, 600);
    const mixer = new T.AnimationMixer(gltf.scene);
    mixer.clipAction(gltf.animations[0]).play();
    const face = gltf.scene.getObjectByName("Portrait");
    const images = {};
    const frameKeys = [];
    for (let frame = 0; frame < frames; frame++) {
      mixer.setTime((frame + .5)/fps);
      const current = shapes[frame];
      let quarterWeights = Array.from("ABCDEF", code => 4 * Number(code === current));
      if (articulation === "blend" && current !== "A" && current !== "X") {
        const previous = shapes[Math.max(0, frame - 1)];
        const next = shapes[Math.min(frames - 1, frame + 1)];
        quarterWeights = Array.from("ABCDEF", c => Number(c === previous) + 2*Number(c === current) + Number(c === next));
      }
      if (!face.morphTargetInfluences.every((w, i) => Math.abs(w - quarterWeights[i]/4) <= .00005))
        throw new Error("Decoded glTF pose differs from speech at frame " + frame);
      const key = quarterWeights.some(w => w > 0 && w < 4) ? quarterWeights.join("") : current;
      frameKeys.push(key);
      if (!(key in images)) {
        renderer.render(scene, camera);
        images[key] = renderer.domElement.toDataURL("image/png").split(",")[1];
      }
    }
    renderer.dispose();
    return { images, frameKeys };
  }, receipt);
  const poses = Object.fromEntries(Object.entries(images).map(([key, data]) => [key, Buffer.from(data, "base64")]));
  if (new Set(Object.values(poses).map(hash)).size !== Object.keys(poses).length)
    throw new Error("Two distinct speech states rendered identically");
  // The fixed camera lets frames with the same morph weights share rendered pixels.
  const movie = join(stage, "scene.mp4");
  const encoder = spawn(ffmpeg, ["-hide_banner", "-loglevel", "error", "-f", "image2pipe", "-framerate", "24",
    "-c:v", "png", "-i", "pipe:0", "-i", resolve(wav), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
    "-crf", receipt.articulation === "blend" ? "10" : "18", "-pix_fmt", "yuv420p", "-af", "apad", "-t", String(receipt.frames/receipt.fps),
    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", movie],
    { stdio: ["pipe", "ignore", "inherit"], timeout: 120000, windowsHide: true });
  const [exit] = await Promise.all([once(encoder, "close"),
    pipeline(Readable.from(frameKeys.map(key => poses[key])), encoder.stdin)]);
  if (exit[0] !== 0) throw new Error("FFmpeg failed to encode the portrait");
  const result = { ...receipt, schema: "factory.makehuman-speech.v1", mp4_sha256: hash(await readFile(movie)), validated_frames: receipt.frames,
    rendered_poses: Object.keys(poses).sort(), gltf_errors: 0, gltf_warnings: 0 };
  if (receipt.articulation === "blend") result.frame_pose_keys = frameKeys;
  await writeFile(join(stage, "receipt.json"), JSON.stringify(result, null, 2));
  await writeFile(join(stage, "portrait.png"), poses.X ?? Object.values(poses)[0]);
  await rename(stage, resolve(output));
  console.log(JSON.stringify(result));
} finally {
  await browser.close();
  for (const file of ["scene.mp4", "receipt.json", "portrait.png"]) await rm(join(stage, file), { force: true });
  await rmdir(stage).catch(error => { if (error.code !== "ENOENT") throw error; });
}
