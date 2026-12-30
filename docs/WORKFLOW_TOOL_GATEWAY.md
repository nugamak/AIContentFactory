# Inspect a saved Studio episode and check one scene skill

This is the in-process READ boundary for [§147C](MASTER_PROMPT.md#147c-tool-gateway-and-mcp).
It reads one saved [Studio topic graph](WORKFLOW_CONTRACT.md#n-saved-topic-graph-to-local-review)
and the exact storyboard that graph references. It works before scheduling,
after scheduling, and after another revision is saved. The result describes the
saved plan. It grants no right to run it and makes no prediction about model
availability or runtime status.

## Trusted host contract

The host owns the database engine and authenticates a person for a specific
account outside the tool call. Use that account's immutable ID and slug to
construct a scoped gateway. Discovery is local and needs no database reads.

~~~python
from factory.backend.services.tool_gateway import ToolGateway

gateway = ToolGateway(engine=engine, slug=slug, account_id=account_id)
manifest = gateway.manifest()
~~~

The manifest embeds the existing ToolSpec in JSON form with a closed input
schema. It also declares the output schema, the READ effect, zero external
cost and the 2,048 byte maximum canonical UTF-8 result. Its SHA-256 binds
the entire contract to the immutable account ID and slug. It identifies the
reviewed contract. Authentication and grants belong to the trusted caller.

The default permission is OFF. For an authorized interaction, supply READ
and the independently reviewed digest from trusted host policy. Do not copy
a digest from a model, saved graph or untrusted request. Do not automatically
approve whatever discovery returns.

~~~python
reader = ToolGateway(engine=engine, slug=slug, account_id=account_id,
                     permission="READ", approved_sha256=reviewed_digest)
summary = reader.call("inspect_studio_episode", {
    "id": saved["id"], "version": saved["version"], "sha256": saved["sha256"]
})
~~~

Only these three fields are episode tool arguments. Use the saved episode version,
not the graph canvas revision or storyboard version. The host must discard
the reader when its authorization changes.

## Verified episode output

One database read transaction resolves the active account, checks the
pinned episode and board, and loads the frozen plan with the existing
consent check. A mismatched hash, ID or version never selects the latest
revision. Results contain the episode and plan pins, saved day, canvas
revision, execution order, pinned writer hash, local video and voice
profiles, zero external cost and the LOCAL_REVIEW destination.

The Director section counts shots with compiled planning cues, lists the
cue groups actually present and counts Director warnings. It does not expose
the prompts, cue text, notes, names, credentials, rights evidence, files,
job IDs or commands. Only fixed ToolError codes cross the boundary.

## Check one selected shot for the Director

The [scene editor](WORKFLOW_CONTRACT.md#g-scene-editor-skill) saves a reusable
instruction. The Director can check whether its exact version still applies
to the selected shot without receiving the instruction, creating an edit
proposal, or starting a model. This requires a second, separately approved
READ manifest. The default `manifest()` and its original episode grant are
unchanged. Neither approval allows the other tool.

~~~python
scene_contract = gateway.manifest("inspect_scene_skill")
scene_reader = ToolGateway(engine=engine, slug=slug, account_id=account_id,
                           permission="READ", approved_sha256=reviewed_scene_digest)
check = scene_reader.call("inspect_scene_skill", {
    "episode": episode_pin, "skill": skill_pin, "scene_id": selected_scene_id
})
~~~

Both pins contain only `id`, `version` and `sha256`. The caller cannot supply an
alternate storyboard. The episode determines the plan ID, version and document
digest. The episode, plan and skill must all still be current. A scene must
identify exactly one shot in that plan. The existing editor verifies account
ownership, permission, the fictional character and the context size in the
same transaction. Legacy shots use `legacy:<plan-id>:<plan-version>:<number>`.
An ambiguous match fails closed.

A successful read returns the three pins, one-based shot number, that shot's
compiled Director cue group names, skill type, allowed output field names,
local model digest, external budget of zero and tool count of zero. It gives
no generation grant, runtime readiness guarantee or authority to apply edits.
Neither stale proposals nor historical versions are modified.

## Failures

| Code | Host action |
| --- | --- |
| TOOL_ACCESS_DENIED | Check the account, permission and allowed tool name. |
| TOOL_MANIFEST_CHANGED | Verify the account and review the current contract before granting access. |
| TOOL_ARGUMENTS_INVALID | Provide a complete episode pin with a strict positive integer version. |
| TOOL_REVISION_UNAVAILABLE | Check the original Studio version and consent in its own account. |
| TOOL_READ_UNAVAILABLE | Retry the same read after database recovery. |
| TOOL_RESULT_LIMIT | Stop and review the contract. No partial result is returned. |

## Validation and scope

Run `python -m pytest -q tests/test_studio_tool_gateway.py tests/test_studio_skill_tool.py` in the project
environment. The tests save synthetic revisions through the existing API and
exercise a trusted caller directly, including foreign pins, an inactive
account, changed or revoked access, altered records, a simulated consent
failure and a lowered result limit. SQL observation on the fictional
character case checks the read path for writes. A scheduled case fixes
the clock and substitutes local model readiness. An independent database
engine reads the same summary and the existing queued row stays identical.
The test never starts a worker.
The skill suite covers separate grants, identical skill hashes in two
accounts, selected and legacy shots, no SQL writes, changes to each pinned
version and altered skill records with recomputed hashes. It also checks
that a current character classified as real blocks scene inspection even
when the saved plan still references a fictional version.

The gateway has no mounted HTTP or stdio endpoint. There are no provider
tool calls, external MCP servers, unattended runs or changes to the scene
skill's tool allowlist. A future MCP transport must authenticate each client
with scoped credentials and enforce host policy before building a reader.
