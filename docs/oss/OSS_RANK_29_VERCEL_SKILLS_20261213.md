# Ranked OSS check 29. Vercel Labs skills

**SOURCE_REVIEWED, RUNTIME_TESTED. DEFER for product integration.** GitHub repository ID `1134543109`. The rank is from the frozen popularity queue. The release examined and executed was npm `skills@1.10.1`, whose `gitHead` is `71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862`. Upstream main `d6a9216cb6f70efaec9906aa923dd4a3d4b1f5a3` was 44 commits ahead. The newer source changes the API, discovery, hashing, installer and Git plumbing. The local runtime result applies to the release. [Release](https://github.com/vercel-labs/skills/releases/tag/v1.10.1) · [npm version](https://www.npmjs.com/package/skills/v/1.10.1) · [Source comparison](https://github.com/vercel-labs/skills/compare/v1.10.1...d6a9216cb6f70efaec9906aa923dd4a3d4b1f5a3)

## Source examined

- [Resolver and duplicate reporting](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/src/api/resolve.ts#L48) and [discovery](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/src/skills/discovery.ts#L196) combine frontmatter validation, source-root paths and duplicate names. A local directory has no Git revision in the returned source handle. The audit still needs the originating GitHub ID, SHA and exact skill path.
- [Project list API](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/src/api/list.ts#L12), its [lock-read fallback](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/src/api/list.ts#L110) and [portable content hash](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/src/skills/hash.ts#L38) distinguish disk presence and normalized content. The [CLI listing](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/src/commands/list.ts#L37) has its own invalid-lock warning.
- [Restore](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/src/commands/install.ts#L133) selects a Git commit from the lock when present. Its installation, update and remote Git behavior were inspected in source. The runtime trial covers local discovery and list APIs.

## Windows trial

Node 24.14.1 loaded the isolated published package. The package requires Node >=22.20.0. The installed package integrity was `sha512-1MeCSbmkj2h67upAOckv0Wvo22hjnghhJGp7NeBWkmWe0+1Pmmat5apbNd+RfmzpJZHMyD00Ztk+YojglGS6bQ==`. The fixture used original text, a directory with Cyrillic and spaces, a disposable agent profile and Node filesystem restrictions. Project listing also performs agent detection. The harness treated denied host existence checks as absent, blocked outbound connections and left active agent directories untouched.

| Measurement | Result |
| --- | --- |
| Local discovery | Reported both paths to `vertical-banner`, returned one name and one duplicate path, warned about malformed frontmatter, and skipped the internal and dependency fixtures. |
| Project lock | Returned `tracked`, `modified`, `missing` and `untracked` as expected. An independently computed hash matched both LF and CRLF text. Changing a reference file changed the status, and the original source fields remained visible. |
| Malformed lock | The API returned all four present folders as `untracked`, emitted zero warnings and dropped the missing entry. Treat invalid-lock and untracked as distinct states in any ingestion that relies on the result. |
| Side effects and resources | The API calls left the directory fingerprints unchanged. Zero network attempts. Two fresh Windows processes took 800 and 638 ms including package import, fixture generation and assertions. All other receipt fields matched. CPU and filesystem only. |

Run [the retained probe](../../tools/oss-probes/vercel_skills_probe.mjs) with the absolute path to the exact package's `dist/index.mjs` and a disposable output directory. Set `DISABLE_TELEMETRY=1`, install the pinned npm package locally with `--ignore-scripts --no-audit --no-fund` and grant Node read permission only to the fixture and package directory, plus write permission to the disposable output directory. The probe creates a unique trial directory. [Windows receipt](OSS_RANK_29_VERCEL_SKILLS_RESULTS_20261213.json)

## Scope and next action

Factory already records stable GitHub IDs, URLs, source revisions, evidence levels and review decisions in its portfolio inventory. An optional discovery tool could shorten manual intake when a single source repository contains several skills or duplicate names. Any later adapter should cache the exact source SHA separately, preserve both paths for the reviewer and validate a lock before reading its statuses. A content hash can confirm file consistency. Licensing, quality and permission to execute are separate review decisions. The Factory runtime, active agent skills, and dependency manifests remain unchanged.

The code is MIT. Distributed dependency notices include MIT and ISC. The npm lock for this trial also records Blue Oak Model License 1.0.0 dependencies in the tar stack. The original fixture has no external assets, hosted service, model or weights. Each independently distributed skill retains its own terms. [MIT license](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/LICENSE) · [Third-party notices](https://github.com/vercel-labs/skills/blob/71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862/ThirdPartyNoticeText.txt)

Continue at rank 30 with SGLang's Windows and existing-model compatibility.
