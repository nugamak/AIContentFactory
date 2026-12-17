import test from "node:test";
import assert from "node:assert/strict";
import { recipes } from "../src/creative/recipes.ts";

for (const language of ["ru","en"]) {
  test(language + " original briefs have complete beats and no invented offer URL", () => {
    const all = recipes((ru,en) => language === "ru" ? ru : en);
    const own = all.filter(s => s.category === "OWN_PRODUCT");
    assert.deepEqual(own.map(s=>s.angle), ["demo","problem","comparison","howto","objection"]);
    assert.equal(new Set(all.map(s=>s.angle)).size, 8);
    assert.deepEqual(new Set(all.map(s=>s.category)),
      new Set(["AFFILIATE","PLATFORM_REVENUE","SPONSORSHIP","OWN_PRODUCT"]));
    for (const r of all) {
      assert.equal(r.beats.length,3);
      assert.notEqual(r.beats[0][2],r.alternate);
      assert.ok(r.name && r.checks && r.placement);
      assert.doesNotMatch(JSON.stringify(r), /https?:|www\./i);
      for (const [location,action,line,camera] of r.beats) {
        assert.ok(location && location.length<=100 && action && action.length<=100);
        assert.ok(line && line.length<=1000);
        assert.ok(["static","dolly_in","dolly_out"].includes(camera));
      }
    }
    // A structural smoke test only. Semantic similarity and visual continuity need separate evidence.
    for (const column of [0,1,2]) {
      const bodies = own.map(r => r.beats.slice(1).map(beat=>beat[column]).join("\n"));
      assert.equal(new Set(bodies).size,own.length);
    }
  });
}
