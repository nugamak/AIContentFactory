import assert from "node:assert/strict";
import { test as check } from "node:test";
import * as g from "./graph.ts";
globalThis.location = new URL("http://127.0.0.1/ux-team");
globalThis.document = { body: { dataset: { lab: "test" } } };
const api = await import("./data.ts");
const t = (ru) => ru,
  d = g.fresh(t).draft;
check("12 nodes, 10 roles and a branch", () => {
  assert.equal(g.roles.length, 10);
  assert.equal(g.keys.length, 12);
  assert.equal(d.edges.filter((e) => e.source === "script").length, 2);
});
check("valid DAG", () => assert(g.acyclic(g.keys, d.edges) && g.portsValid(d.edges)));
check("reject cycles", () =>
  assert(!g.acyclic(g.keys, [...d.edges, { source: "review", target: "research" }])),
);
check("unknown nodes", () => assert(!g.acyclic(g.keys, [{ source: "abc", target: "review" }])));
check("duplicate inbound port", () => assert(!g.portsValid([...d.edges, d.edges[1]])));
check("mismatched type", () => assert(!g.allowed("video", "voice", "video", "dialog")));
check("alternative wiring", () => {
  const x = g.attach(d.edges, "hook", "voice", "dialog");
  assert.equal(x.length, 12);
  assert(x.find((w) => w.port === "dialog").source === "hook");
});
check("empty brief and proof", () => assert.deepEqual(g.gaps(d), ["research", "rights"]));
const filled = {
  ...d,
  brief: "A",
  ownership: "own",
  proof: "Studio",
  nodes: {
    script: { tool: 0, format: 0, output: "x\ny\nz", prompt: "private" },
    video: { format: 0, tool: 1 },
  },
};
check("local brief format", () => {
  assert.equal(g.txt(filled), "A\nx\ny\nz");
  assert.deepEqual(g.gaps(filled), []);
});
check("missing rights wire", () =>
  assert(g.gaps({ ...filled, edges: d.edges.filter((e) => e.target !== "rights") }).includes("rights")),
);
check("cannot skip manual Review", () => assert(!g.allowed("edit", "publish", "master", "decision")));
check("only 3 scenes", () =>
  assert(
    g.gaps({ ...filled, nodes: { script: { tool: 0, format: 0, output: "a\nb\nc\nd" } } }).includes("script"),
  ),
);
check("account keys", () => assert.notEqual(g.shelfKey("a/b"), g.shelfKey("a%2Fb")));
const c = g.safeCopy(
  {
    ...filled,
    permission: true,
    credentials: "private",
    rights: true,
    schedule: "private",
    decision: "APPROVED",
    media: "private",
  },
  t,
);
check("copy layout only", () => {
  assert.deepEqual(c.draft.edges, d.edges);
  assert.deepEqual(c.draft.positions, d.positions);
  assert.notEqual(c.draft.uid, d.uid);
  assert.notEqual(c.draft.positions, d.positions);
});
check("copy drops private data", () => {
  assert(!JSON.stringify(c).match(/private|APPROVED|Studio|permission/));
  assert.deepEqual(c.draft.nodes, {});
  assert.equal(c.draft.ownership, "");
  assert.equal(c.draft.proof, "");
  assert.deepEqual(c.versions, []);
});
check("damaged draft", () => assert.throws(() => g.readShelf('{"items":[{}]}', t)));
check("invalid service", () =>
  assert.throws(() =>
    g.readShelf(
      JSON.stringify({
        items: [{ ...c, draft: { ...c.draft, nodes: { video: { tool: -1, format: 0 } } } }],
        current: c.draft.uid,
      }),
      t,
    ),
  ),
);
const clip = {
    run_id: "run",
    id: "a & b",
    current_edit_version_id: "v2",
    rights: { blocked: false },
    approval_render: { artifact_id: "mp4", state: "READY", edit_version_id: "v2" },
  },
  profile = { slug: "gaming" };
check("exact deep link", () => assert.equal(api.clipUrl(clip), "review?run=run&clip=a+%26+b"));
check("current artifact", () =>
  assert(api.masterUrl(profile, clip).endsWith("/a%20%26%20b/approval-renders/mp4")),
);
check("stale render", () =>
  assert.equal(api.masterUrl(profile, { ...clip, current_edit_version_id: "v3" }), undefined),
);
check("blocked rights", () =>
  assert.equal(api.masterUrl(profile, { ...clip, rights: { blocked: true } }), undefined),
);
check("no failed render", () =>
  assert.equal(
    api.masterUrl(profile, { ...clip, approval_render: { ...clip.approval_render, state: "FAILED" } }),
    undefined,
  ),
);
