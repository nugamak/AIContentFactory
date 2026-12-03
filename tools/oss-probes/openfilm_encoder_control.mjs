// Compare the pinned OpenFilm encoder selector against the existing Factory x264 settings.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { delimiter, dirname, join, resolve } from 'node:path';
import { performance } from 'node:perf_hooks';

const [modulePath, inputPath, ffmpegPath, outputPath] = process.argv.slice(2);
if (!outputPath) throw Error('Usage: node openfilm_encoder_control.mjs ENCODERS.mjs BEACON_MASTER FFMPEG NEW_DIRECTORY');
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const source = readFileSync(modulePath);
const blob = createHash('sha1').update('blob ' + source.length + '\0').update(source).digest('hex');
if (blob !== 'aa28d524231ce103636031d7a11e1e988b3babee') throw Error('Unqualified OpenFilm module');
const input = resolve(inputPath);
const digest = sha256(readFileSync(input));
if (digest !== 'd3b71beea8cd0d8bd287dc5df6ddea7335f4ce8250fae869f2ed81bc339c3403') {
  throw Error('Expected the verified fifteen-second Windows Beacon speaking master');
}
const ffmpeg = resolve(ffmpegPath);
const ffprobe = join(dirname(ffmpeg), process.platform === 'win32' ? 'ffprobe.exe' : 'ffprobe');
process.env.PATH = dirname(ffmpeg) + delimiter + process.env.PATH;
const upstream = await import('data:text/javascript;base64,' + source.toString('base64'));
const started = performance.now();
const have = await upstream.encoders();
const chip = await upstream.hardwareEncoder('h264', have);
const quality = chip ? await upstream.holdsQuality(chip) : false;
const discoverySeconds = (performance.now() - started) / 1000;
const options = { timeout: 90000, windowsHide: true, encoding: 'utf8' };
const out = resolve(outputPath);
mkdirSync(out);
const modes = [['x264', ['-c:v', 'libx264', '-threads', '2', '-preset', 'veryfast']]];
if (chip) {
  const settings = quality ? { quality: 'high' } : {};
  modes.push([chip, upstream.chipDelivery(chip, 2_000_000, settings).video]);
}
const records = [];
for (let run = 1; run <= 2; run++) {
  // Alternate order on the second pass to reduce sensitivity to a warmed decoder.
  for (const [name, flags] of run === 1 ? modes : [...modes].reverse()) {
    const movie = join(out, name + '-' + run + '.mp4');
    const start = performance.now();
    execFileSync(ffmpeg, ['-v', 'error', '-nostdin', '-n', '-threads', '1', '-i', input, '-map', '0:v:0',
      '-an', '-map_metadata', '-1', '-frames:v', '360', ...flags, '-pix_fmt', 'yuv420p', movie], options);
    const seconds = (performance.now() - start) / 1000;
    const probe = JSON.parse(execFileSync(ffprobe, ['-v', 'error', '-count_frames', '-show_entries',
      'stream=codec_name,width,height,avg_frame_rate,nb_read_frames', '-of', 'json', movie], options));
    const [video] = probe.streams;
    if (probe.streams.length !== 1 || video.codec_name !== 'h264' || video.width !== 480 ||
        video.height !== 480 || video.avg_frame_rate !== '24/1' || video.nb_read_frames !== '360') {
      throw Error('Unexpected encoded stream');
    }
    // Per-frame SSIM statistics avoid depending on localized FFmpeg log output.
    const stats = name + '-' + run + '.ssim';
    execFileSync(ffmpeg, ['-v', 'error', '-i', input, '-i', movie, '-filter_complex',
      '[0:v][1:v]ssim=stats_file=' + stats + '[comparison]', '-map', '[comparison]', '-an',
      '-f', 'null', '-'], { ...options, cwd: out });
    const scores = readFileSync(join(out, stats), 'utf8').trim().split(/\r?\n/).map(line => {
      const field = /\bAll:([.\d]+)/.exec(line);
      if (!field) throw Error('Incomplete SSIM statistics');
      return Number(field[1]);
    });
    if (scores.length !== 360) throw Error('Incorrect SSIM frame count');
    records.push({ name, run, args: flags, seconds: +seconds.toFixed(4), bytes: statSync(movie).size,
      sha256: sha256(readFileSync(movie)), min_ssim: Math.min(...scores),
      mean_ssim: +(scores.reduce((sum, score) => sum + score, 0) / scores.length).toFixed(6) });
  }
}
const result = { platform: process.platform, node: process.version, source_git_blob: blob,
  input_sha256: digest, selected: chip, quality_mode_verified: quality,
  ffmpeg_sha256: sha256(readFileSync(ffmpeg)), encoder_discovery_s: +discoverySeconds.toFixed(4), records };
writeFileSync(join(out, 'receipt.json'), JSON.stringify(result, null, 2) + '\n', { flag: 'wx' });
console.log(JSON.stringify(result, null, 2));
