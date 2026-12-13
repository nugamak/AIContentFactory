import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import { mkdir, mkdtemp, readFile, readdir, writeFile } from "node:fs/promises";
import { syncBuiltinESMExports } from "node:module";
import net from "node:net";
import os from "node:os";
import { dirname, join, relative, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";

const [modulePath, outputRoot] = process.argv.slice(2);
if (!modulePath || !outputRoot) {
  throw new Error("Usage: node vercel_skills_probe.mjs <skills/dist/index.mjs> <existing scratch directory>");
}

let outboundAttempts = 0;
function blockNetwork() {
  outboundAttempts += 1;
  throw new Error("Network access is outside this local trial");
}
globalThis.fetch = blockNetwork;
net.Socket.prototype.connect = blockNetwork;

const started = performance.now();
const fixture = await mkdtemp(join(resolve(outputRoot), "skills-trial-"));
// The library detects agent directories even for a project-scoped listing.
// Redirect this process's homedir lookup to the disposable fixture.
os.homedir = () => join(fixture, "disposable-profile");
let suppressedExternalExistenceChecks = 0;
const existsSync = fs.existsSync;
fs.existsSync = path => {
  try {
    return existsSync(path);
  } catch (error) {
    if (error.code !== "ERR_ACCESS_DENIED") throw error;
    suppressedExternalExistenceChecks += 1;
    return false;
  }
};
syncBuiltinESMExports();
const { resolveSource, listSkills } = await import(pathToFileURL(resolve(modulePath)));
const sourceRoot = join(fixture, "Видео для проверки");
const projectRoot = join(fixture, "project for audit");
const lockPath = join(projectRoot, "skills-lock.json");

async function write(path, content) {
  await mkdir(dirname(path), { recursive: true });
  await writeFile(path, content, "utf8");
}

function skillText(name, extraFields = "") {
  return `---\nname: ${name}\ndescription: Authored Factory audit fixture\n${extraFields}---\n\nNo actions.\n`;
}

async function sourceSkill(folder, name, extraFields = "") {
  await write(join(sourceRoot, folder, "SKILL.md"), skillText(name, extraFields));
}

async function fingerprint(root) {
  const entries = [];
  async function visit(path) {
    for (const entry of await readdir(path, { withFileTypes: true })) {
      const file = join(path, entry.name);
      if (entry.isDirectory()) await visit(file);
      else {
        entries.push([
          relative(root, file).split(sep).join("/"),
          createHash("sha256").update(await readFile(file)).digest("hex"),
        ]);
      }
    }
  }
  await visit(root);
  return entries.sort(([left], [right]) => left.localeCompare(right));
}

await sourceSkill("skills/daily/vertical-banner", "vertical-banner");
await sourceSkill("skills/alternative-banner", "vertical-banner");
await sourceSkill("skills/internal-review", "internal-review", "metadata:\n  internal: true\n");
await sourceSkill("node_modules/example", "unrelated-dependency");
await write(join(sourceRoot, "skills", "incomplete", "SKILL.md"), "---\nname: incomplete\n---\n");
await mkdir(projectRoot, { recursive: true });
const beforeDiscovery = await fingerprint(fixture);
const discoveryWarnings = [];
const handle = await resolveSource(sourceRoot, {
  cwd: projectRoot,
  fullDepth: true,
  onWarning: warning => discoveryWarnings.push(warning.code),
});
assert.equal(handle.source.type, "local");
assert.equal(handle.source.commit, undefined);
assert.equal(handle.skills.length, 1);
const [candidate] = handle.skills;
assert.equal(candidate.name, "vertical-banner");
assert.deepEqual(
  [candidate.path, ...candidate.duplicates].sort(),
  ["skills/alternative-banner", "skills/daily/vertical-banner"],
);
assert.ok(discoveryWarnings.includes("SKILLS_SKILL_SKIPPED"));
await handle.dispose();
assert.deepEqual(await fingerprint(fixture), beforeDiscovery);

function folderHash(files) {
  const sha256 = createHash("sha256");
  for (const [path, content] of files.sort(([left], [right]) =>
    Buffer.compare(Buffer.from(left), Buffer.from(right)))) {
    const bytes = Buffer.from(content);
    sha256.update(path).update("\0").update(String(bytes.length)).update("\0").update(bytes);
  }
  return sha256.digest("hex");
}

const refPath = "references/notes.txt";
const reference = "Keep the exact template revision.\n";
const revision = "1234567890abcdef1234567890abcdef12345678";
const lockEntries = {};
for (const name of ["tracked", "modified", "crlf-equal", "missing", "untracked"]) {
  const body = skillText(name);
  if (name !== "missing") {
    const dir = join(projectRoot, ".agents", "skills", name);
    await write(join(dir, "SKILL.md"), name === "crlf-equal" ? body.replaceAll("\n", "\r\n") : body);
    await write(join(dir, refPath), name === "modified" ? "A changed note.\n" : reference);
    await write(join(dir, "metadata.json"), '{"only":"excluded fixture"}\n');
  }
  if (name !== "untracked") {
    lockEntries[name] = {
      source: "fixture/factory-demo",
      sourceType: "github",
      skillPath: `skills/${name}/SKILL.md`,
      commit: revision,
      computedHash: folderHash([["SKILL.md", body], [refPath, reference]]),
    };
  }
}

await write(lockPath, JSON.stringify({ version: 2, skills: lockEntries }, null, 2));
const beforeList = await fingerprint(projectRoot);
const installed = await listSkills({ cwd: projectRoot, scope: "project" });
const statuses = Object.fromEntries(installed.skills.map(skill => [skill.name, skill.status]));
assert.deepEqual(statuses, {
  "crlf-equal": "tracked",
  missing: "missing",
  modified: "modified",
  tracked: "tracked",
  untracked: "untracked",
});
assert.ok(installed.skills.every(skill => skill.scope === "project"));
const tracked = installed.skills.find(skill => skill.name === "tracked");
assert.equal(tracked.lock.commit, revision);
assert.equal(tracked.source, "fixture/factory-demo");
assert.deepEqual(await fingerprint(projectRoot), beforeList);

await write(lockPath, "{ broken fixture\n");
const badBefore = await fingerprint(projectRoot);
const badWarnings = [];
const badList = await listSkills({
  cwd: projectRoot,
  scope: "project",
  onWarning: warning => badWarnings.push(warning.code),
});
const corruptLockStatuses = Object.fromEntries(badList.skills.map(skill => [skill.name, skill.status]));
assert.equal(Object.keys(corruptLockStatuses).length, 4);
assert.ok(Object.values(corruptLockStatuses).every(status => status === "untracked"));
assert.deepEqual(await fingerprint(projectRoot), badBefore);
assert.equal(outboundAttempts, 0);

console.log(JSON.stringify({
  node: process.version,
  platform: process.platform,
  discovery: { skill: candidate.name, path: candidate.path, duplicates: candidate.duplicates, discoveryWarnings },
  listedProjectFiles: beforeList.length,
  statuses,
  corruptLockStatuses,
  corruptLockWarnings: badWarnings,
  fixtureFilesUnchangedByApis: true,
  sourceCommitForLocalDirectory: null,
  suppressedExternalExistenceChecks,
  outboundAttempts,
  elapsedMs: Math.round(performance.now() - started),
}, null, 2));
