import assert from "node:assert/strict";
import test from "node:test";
import { youtubeReference } from "../src/ingest/youtube.ts";

const id = "Ab3_567-901";
const watch = "https://www.youtube.com/watch?v=" + id;

test("a copied result loses only the optional search or share tag", () => {
  for (const tag of ["", "&pp=" + "a".repeat(165) + "%3D%3D", "&si=s_3-O"]) {
    assert.deepEqual(youtubeReference(watch + tag), { id, url: watch });
  }
  for (const url of ["https://youtu.be/" + id, "https://youtube.com/shorts/" + id]) {
    assert.deepEqual(youtubeReference(url + "?si=abcdef"), { id, url });
  }
});

test("never take the safe-looking prefix of a different reference", () => {
  for (const url of [id, watch + "x", watch + "#t=42", watch + "&pp=ok&v=" + id,
    watch + "&pp=x%26v%3D" + id, watch + "&pp=" + "x".repeat(2048), watch + "&key=private",
    watch.replace(".com", ".com.other"), watch.replace("www.", "account@"), watch.replace("https", "http")]) {
    assert.equal(youtubeReference(url), undefined);
  }
});
