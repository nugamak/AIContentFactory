import test from "node:test";
import assert from "node:assert/strict";
import { recipes, recipeCard, sourceCard } from "../src/creative/recipes.ts";

for (const language of ["ru","en"]) {
  test(language + " original briefs have complete beats and no invented offer URL", () => {
    const all = recipes((ru,en) => language === "ru" ? ru : en);
    const own = all.filter(s => s.category === "OWN_PRODUCT");
    assert.deepEqual(own.map(s=>s.angle), ["demo","problem","comparison","howto","objection"]);
    assert.equal(new Set(all.map(s=>s.angle)).size, 11);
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

for (const language of ["ru","en"]) {
  test(language + " production cards keep Review separate from editable storyboard starters", () => {
    const t = (ru,en) => language === "ru" ? ru : en;
    const plans = recipes(t);
    const cards = plans.map(p=>recipeCard(p,t));
    const source = sourceCard(t);
    assert.deepEqual(source.open,{section:"review",action:"choose-source"});
    assert.equal(source.resources.durationSeconds,null);
    assert.equal(source.cta,null);
    assert.equal(source.preview.kind,"source");
    assert.equal(new Set([...cards,source].map(c=>c.id)).size,12);
    for(const c of [...cards,source]) {
      assert.equal(c.selection,"editorial");
      assert.equal(c.resources.externalCalls,0);
      assert.equal(c.version,1);
      assert.ok(c.inputs && c.rights && c.process && c.placement && c.voiceAndCaptions && c.capability);
    }
    for (const [i,c] of cards.entries()) {
      const r=plans[i];
      assert.equal(c.open.angle,r.angle);
      assert.equal(c.open.section,"storyboard");
      assert.equal(c.preview.kind,"storyboard");
      assert.equal(c.preview.shots[2][2],c.cta);
      assert.equal(c.resources.durationSeconds,15);
      assert.ok(c.open.template.startsWith("original."));
    }
    assert.equal(cards.find(c=>c.open.angle==="ugc").open.template,"original.sponsor");
    for(const id of ["lesson","story"]) assert.equal(cards.find(c=>c.open.angle===id).open.template,"original.creator");
  });
}
