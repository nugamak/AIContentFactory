import { test } from "node:test";
import assert from "node:assert/strict";
import { sampleTrace, traceMatches } from "../../src/layout/sampleTrace.ts";

test("the demonstration cannot resolve to a different profile, workflow, version, run or step", () => {
  assert.equal(traceMatches(sampleTrace),true);
  for(const key of Object.keys(sampleTrace)) {
    assert.equal(traceMatches({...sampleTrace,[key]:"other"}),false);
    assert.equal(traceMatches({...sampleTrace,[key]:null}),false);
  }
});
