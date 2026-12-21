import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { fingerprint, firstDifference, looksLikeHttps, offerProblems } from "../src/review/offer.ts";

const issued = "https://shop.example.org/pair/19?ref=cup%2001&placement=vk";
const valid = { program: "Mock", placement: "video · VK", evidence: "sheet #5", commercial: true, terms: true,
  issued, proposed: issued, until: "2030-01-01T00:00:00Z", offerId: "Case-A", creativeId: "Case-A" };
const now = Date.parse(valid.until) - 1;

test("Compare IDs and issued links exactly, including order and escapes", async () => {
  assert.deepEqual(offerProblems(valid, now), []);
  assert.deepEqual(offerProblems({ ...valid, creativeId: "case-A" }, now), ["offer"]);
  for (const proposed of [issued.replace("%20", "+"), issued.replace("ref=cup%2001&placement=vk", "placement=vk&ref=cup%2001"),
    issued + "#track", issued + " ", issued + "&extra=1", ""]) {
    assert.deepEqual(offerProblems({ ...valid, proposed }, now), ["link"]);
  }
  assert.equal(firstDifference(issued, issued), 0);
  assert.equal(firstDifference("☕🫖杯1", "☕🫖杯2"), 4);
  assert.equal(firstDifference(issued, issued + "#"), issued.length + 1);
  assert.equal(firstDifference(issued + "#", issued), issued.length + 1);
  assert.equal(await fingerprint(issued), createHash("sha256").update(issued).digest("hex"));
});

test("Keep commercial use separate from source and offer statements, expiry is exclusive", () => {
  for (const field of ["program", "placement", "evidence"])
    assert.deepEqual(offerProblems({ ...valid, [field]: " " }, now), ["details"]);
  assert.deepEqual(offerProblems({ ...valid, commercial: false, terms: false }, now), ["rights", "terms"]);
  assert.deepEqual(offerProblems(valid, now + 1), ["expired"]);
  for (const until of ["", "invalid"]) assert.deepEqual(offerProblems({ ...valid, until }, now), ["expired"]);
});

test("Reject matching malformed or unsupported addresses without resolving them", () => {
  for (const issued of ["", "data:text/html,test", "http://example.org", "https:///demo.org", "https://@example.org",
    "https://u:p@example.org", "https://a.example.org:80", "https://[::1]", "https://127.0.0.1/", "https://0x7f000001",
    "https://localhost/", "https://video.local/", "https://host", "https://example.org/x%z0", "https://example.org/a b",
    "https://example.org\\path", "https://example.org/\u200b"]) {
    assert.equal(looksLikeHttps(issued), false, issued);
    assert.deepEqual(offerProblems({ ...valid, issued, proposed: issued }, now), ["format"]);
  }
  assert.equal(looksLikeHttps("https://пример.рф/кружка?к=1"), true);
});
