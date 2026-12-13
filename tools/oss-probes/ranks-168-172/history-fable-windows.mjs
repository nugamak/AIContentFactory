import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {join, resolve} from "node:path";
import {platform, release} from "node:os";
import {pathToFileURL} from "node:url";
import {spawnSync} from "node:child_process";

const root = resolve(process.argv[2]);
const sha = p => createHash("sha256").update(readFileSync(join(root,p))).digest("hex");
function receipt(name, data) {
  const result = {...data, platform: platform() + " " + release(), node: process.version};
  writeFileSync(join(root,name+"-result.json"),JSON.stringify(result,null,2));
  process.stdout.write(JSON.stringify(result) + "\n");
}

const editor = "editorHistoryCore.ts";
const {createEditorHistory, pushEditorHistory, undoEditorHistory, redoEditorHistory} =
  await import(pathToFileURL(join(root,editor)));
let history = createEditorHistory({top: 0});
for (const top of [1,2,3]) history = pushEditorHistory(history,{top},2);
assert.deepEqual(history.past.map(x => x.top),[1,2]);
const undo = undoEditorHistory(history);
assert.deepEqual(undo.value,{top:2});
const redo = redoEditorHistory(undo.history);
assert.deepEqual(redo.value,{top:3});
const branch = pushEditorHistory(undo.history,{top:4});
assert.equal(redoEditorHistory(branch).changed,false);
const absent = undoEditorHistory(pushEditorHistory(createEditorHistory(undefined),{top:2}));
assert.equal(absent.changed,false);
receipt("editor", {source_sha256:sha(editor), history_limit:2, kept_top:[1,2],
  undone_top:undo.value.top, redone_top:redo.value.top, branch_redo_invalidated:true,
  undefined_history_item_undo:absent.changed});

const fableTest = ["test/playback-clock.test.js","test/timeline-controls.test.js"];
const processResult = spawnSync(process.execPath,["--test","--test-reporter=tap",...fableTest],
  {cwd:join(root,"fable"),encoding:"utf8",timeout:45_000});
if (processResult.status !== 0) throw new Error(processResult.stdout + processResult.stderr);
const read = name => Number(processResult.stdout.match(new RegExp("^# "+name+" (\\d+)$","m"))?.[1]);
const files = ["app.js","edit-ops.js","mask.js","tracker.js","motion.js","test/helpers.js","test/timeline-sandbox.js",...fableTest];
assert.ok(read("pass") >= 10);
assert.equal(read("fail"),0);
receipt("fable", {sources:Object.fromEntries(files.map(p=>[p,sha("fable/"+p)])),
  tests:read("tests"),pass:read("pass"),fail:read("fail"),skips:read("skipped"),
  testLabels:processResult.stdout.split("\n").filter(l=>l.startsWith("ok "))});
