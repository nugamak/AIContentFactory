// Run from frontend with CHROMIUM_PATH set to a local browser, or use installed Playwright Chromium.
// No server, provider, downloaded assets or extra dependencies.
import { readFile, writeFile } from "node:fs/promises";
import { chromium } from "@playwright/test";

const sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256];
const compact = await readFile(new URL("../public/favicon.svg", import.meta.url), "utf8");
const mark = await readFile(new URL("../src/brand/kd.svg", import.meta.url), "utf8");

// Windows shell and Tk can use the small uncompressed BGRA frames. Use PNG at 256px.
function dib(size, rgba) {
  const stride = Math.ceil(size / 32) * 4;
  const mask = 40 + size * size * 4;
  const data = Buffer.alloc(mask + stride * size);
  data.writeUInt32LE(40);
  data.writeUInt32LE(size, 4);
  data.writeUInt32LE(size * 2, 8);
  data.writeUInt16LE(1, 12);
  data.writeUInt16LE(32, 14);
  data.writeUInt32LE(rgba.length, 20);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const i = ((size - 1 - y) * size + x) * 4;
      const j = 40 + (y * size + x) * 4;
      data[j] = rgba[i + 2];
      data[j + 1] = rgba[i + 1];
      data[j + 2] = rgba[i];
      data[j + 3] = rgba[i + 3];
      if (!data[j + 3]) data[mask + y * stride + (x >> 3)] |= 128 >> (x % 8);
    }
  }
  return data;
}

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
try {
  const page = await browser.newPage();
  const header = Buffer.alloc(6 + sizes.length * 16);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(sizes.length, 4);
  const frames = [];
  let offset = header.length;
  for (const [index, size] of sizes.entries()) {
    const frame = await page.evaluate(async ({ size, compact, mark }) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = size;
      const ctx = canvas.getContext("2d");
      const image = new Image();
      image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(size < 48 ? compact : mark);
      await image.decode();
      if (size < 48) {
        ctx.drawImage(image, 0, 0, size, size);
      } else {
        ctx.fillStyle = "#11131B";
        ctx.beginPath();
        ctx.roundRect(0, 0, size, size, size * 0.22);
        ctx.fill();
        const width = size * 0.91;
        const height = width * image.naturalHeight / image.naturalWidth;
        ctx.drawImage(image, (size - width) / 2, (size - height) / 2, width, height);
      }
      return size === 256
        ? canvas.toDataURL().split(",")[1]
        : Array.from(ctx.getImageData(0, 0, size, size).data);
    }, { size, compact, mark });
    const data = size === 256 ? Buffer.from(frame, "base64") : dib(size, frame);
    const pos = 6 + index * 16;
    header[pos] = header[pos + 1] = size % 256;
    header.writeUInt16LE(1, pos + 4);
    header.writeUInt16LE(32, pos + 6);
    header.writeUInt32LE(data.length, pos + 8);
    header.writeUInt32LE(offset, pos + 12);
    offset += data.length;
    frames.push(data);
  }
  await writeFile(new URL("../public/favicon.ico", import.meta.url), Buffer.concat([header, ...frames]));
} finally {
  await browser.close();
}
