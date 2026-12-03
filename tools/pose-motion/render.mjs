import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { access, mkdir, mkdtemp, readFile, rename, rm, rmdir, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';
import { fps, layerTimeline, transfer } from './motion.mjs';

const digest = data => createHash('sha256').update(data).digest('hex');
const xy = p => p.map(Math.round).join(' ');
const polygon = pts => 'm ' + xy(pts[0]) + ' l ' + pts.slice(1).map(xy).join(' ') + ' ' + xy(pts[0]);
function disc([x, y], radius) {
  return polygon(Array.from({ length: 20 }, (_, i) => {
    const a = i * Math.PI / 10;
    return [x + radius * Math.cos(a), y + radius * Math.sin(a)];
  }));
}

function stroke([x, y], [u, v], width) {
  const d = Math.hypot(u - x, v - y);
  if (!d) return disc([x, y], width / 2);
  const dx = (y - v) * width / (2 * d), dy = (u - x) * width / (2 * d);
  return polygon([[x + dx, y + dy], [u + dx, v + dy], [u - dx, v - dy], [x - dx, y - dy]]);
}

function timestamp(frame) {
  const cs = Math.floor(frame * 100 / fps);
  return '0:00:' + String(Math.floor(cs / 100)).padStart(2, '0') + '.' + String(cs % 100).padStart(2, '0');
}

function makeAss(frames, [w, h], timeline) {
  const lines = [
    '[Script Info]', 'ScriptType: v4.00+', 'PlayResX: ' + w, 'PlayResY: ' + h,
    '[V4+ Styles]',
    'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
    'Style: Rig,Arial,16,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1',
    '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text'
  ];
  function draw(layer, start, end, color, shape) {
    // ASS drawing coordinates use the script resolution. Colors are BGR.
    lines.push('Dialogue: ' + [layer, timestamp(start), timestamp(end), 'Rig', '', 0, 0, 0, '',
      '{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H' + color + '&\\p1}' + shape].join(','));
  }
  const [left, right] = frames[0].map(arm => arm[0]);
  const width = Math.hypot(right[0] - left[0], right[1] - left[1]);
  const cx = (left[0] + right[0]) / 2, cy = (left[1] + right[1]) / 2;
  const torso = polygon([left, right, [cx + width * .30, cy + width], [cx - width * .30, cy + width]]);
  const head = disc([cx, cy - width * .52], width * .28);
  const spans = timeline ?? [{ frame: 0 }];
  for (const [index, {frame, order}] of spans.entries()) {
    const end = spans[index + 1]?.frame ?? frames.length;
    // Four consecutive ASS layers keep all parts of one arm together.
    // Without an authored order, retain the original joint-by-joint stacking.
    const torsoLayer = order ? 4 * order.indexOf('torso') : 0;
    const arms = order ? ['left', 'right'].map(side => 4 * order.indexOf(side)) : [1, 1];
    draw(torsoLayer, frame, end, '736642', torso);
    draw(torsoLayer, frame, end, 'A29372', head);
    for (let i = frame; i < end; i++) {
      for (const [side, [s, e, hand]] of frames[i].entries()) {
        const layer = arms[side];
        draw(layer, i, i + 1, 'ACBD79', stroke(s, e, 10));
        draw(layer + 1, i, i + 1, 'BDD8AD', stroke(e, hand, 8));
        draw(layer + 2, i, i + 1, 'BDD8AD', disc(e, 5));
        draw(layer + 3, i, i + 1, '67B1F7', disc(hand, 6));
      }
    }
  }
  return lines.join('\n') + '\n';
}

async function main() {
  const { values } = parseArgs({ options: {
    poses: { type: 'string' }, rig: { type: 'string' }, sequence: { type: 'string' },
    seconds: { type: 'string' }, ffmpeg: { type: 'string' }, out: { type: 'string' }, layers: { type: 'string' }
  } });
  if (['poses','rig','sequence','seconds','ffmpeg','out'].some(k => !values[k])) {
    throw Error('Required: --poses FILE --rig FILE --sequence rest,wave,rest --seconds 5|15 --ffmpeg PATH --out NEW_DIR');
  }
  const started = performance.now();
  const [source, target, lock, installed, addon] = await Promise.all([
    readFile(values.poses), readFile(values.rig), readFile(new URL('./package-lock.json', import.meta.url)),
    readFile(new URL('../package.json', import.meta.resolve('three'))),
    readFile(fileURLToPath(import.meta.resolve('three/addons/utils/SkeletonUtils.js')))
  ]);
  const pin = JSON.parse(lock).packages['node_modules/three'];
  const version = JSON.parse(installed).version;
  if (pin.version !== version) throw Error('Installed Three.js differs from the lockfile. Run npm ci in tools/pose-motion.');
  const rig = JSON.parse(target);
  const seconds = Number(values.seconds);
  const sequence = values.sequence.split(',').map(p => p.trim());
  const frames = transfer(JSON.parse(source), sequence, rig, seconds);
  const layerFile = values.layers === undefined ? undefined : await readFile(values.layers);
  const timeline = layerFile && layerTimeline(JSON.parse(layerFile), sequence, frames.length);
  const ffmpeg = resolve(values.ffmpeg), out = resolve(values.out);
  await access(ffmpeg);
  try { await access(out); throw Error('Output directory already exists'); }
  catch (error) { if (error.code !== 'ENOENT') throw error; }
  const work = await mkdtemp(join(dirname(out), '.factory-pose-'));
  let claimed = false;
  try {
    const stage = join(work, 'render');
    await mkdir(stage);
    await writeFile(join(work, 'armature.ass'), makeAss(frames, rig.canvas, timeline));
    const sourceFilter = 'color=c=0x172b32:s=' + rig.canvas.join('x') + ':r=' + fps;
    const start = performance.now();
    execFileSync(ffmpeg, ['-hide_banner','-nostdin','-v','error','-f','lavfi','-i',sourceFilter,
      '-vf','ass=armature.ass','-frames:v',String(frames.length),'-an','-c:v','libx264','-threads','2',
      '-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',join(stage,'motion.mp4')], { cwd: work, timeout: 180000 });
    const encodeMs = performance.now() - start;
    const landmarks = JSON.stringify({ fps, canvas: rig.canvas, order: ['shoulder','elbow','hand'], frames,
      layer_order: timeline }) + '\n';
    await writeFile(join(stage,'landmarks.json'), landmarks);
    const encoderVersion = execFileSync(ffmpeg,['-version'],{ encoding:'utf8' }).split(/\r?\n/)[0];
    const report = { schema:'factory.pose-motion.v1', method:'three.SkeletonUtils.retarget', sequence, seconds, fps,
      frame_count:frames.length, canvas:rig.canvas, source_sha256:digest(source), rig_sha256:digest(target),
      three_version:version, three_package_integrity:pin.integrity, skeleton_utils_sha256:digest(addon),
      layer_track_sha256:layerFile && digest(layerFile),
      ffmpeg:encoderVersion, landmarks_sha256:digest(landmarks), mp4_sha256:digest(await readFile(join(stage,'motion.mp4'))) };
    await writeFile(join(stage,'receipt.json'), JSON.stringify(report,null,2) + '\n');
    const metrics = { encode_ms:Math.round(encodeMs), wall_ms:Math.round(performance.now()-started),
      node_peak_rss_bytes:process.resourceUsage().maxRSS * 1024 };
    await writeFile(join(stage,'metrics.json'), JSON.stringify(metrics,null,2) + '\n');
    await mkdir(out);
    claimed = true;
    await rename(stage,join(out,'motion'));
    claimed = false;
    console.log(join(out,'motion','motion.mp4'));
  } finally {
    if (claimed) await rmdir(out);
    await rm(work,{ recursive:true, force:true });
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
