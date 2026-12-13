import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { getMessageProperty } = require("@node-red/util").util;
const receipt = {
  review: { artifacts: [{ version: 1, duration: 15 }, { version: 2, duration: 12 }] },
};
assert.equal(getMessageProperty(receipt, "review.artifacts[1].version"), 2);
assert.equal(getMessageProperty(receipt, "review.artifacts[0].duration"), 15);
assert.equal(getMessageProperty(receipt, "review.artifacts[1].missing"), undefined);
assert.throws(() => getMessageProperty(receipt, "review.artifacts[3].version"), TypeError);
console.log(JSON.stringify({
  platform: process.platform, node: process.version,
  selected_version: 2, previous_duration_s: 15, missing_leaf_yields_undefined: true,
  missing_intermediate_throws_type_error: true,
  node_red_flow_run: false,
}, null, 2));
