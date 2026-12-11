# Factory Studio

The Factory dashboard remains at `/`. The product page is available at `/landing?lang=ru` and `/landing?lang=en`; Russian is the default. It runs from the existing Vite/FastAPI build and makes no Studio API requests. “Open Factory” opens the dashboard of the same installation. Daily production has a direct account-scoped entry at `/a/:slug/daily`. Existing Social Hub and account URLs remain valid.

## Design and tokens

The [Figma file](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER) contains the original concepts and the developed designs:

- [Landing](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=8-2) contains four editable locale and viewport variants.
- [Product](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=7-2) contains Overview, Daily desktop/mobile and Clips & Editor in Review.
- [Design system](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=6-2) contains local variables, typography specimens, components and states.

The [frontend tokens](../frontend/src/styles/tokens.css) define Gunmetal Night `#11131B`, Fog Silver `#E8EAED` and Molten Orange `#FF5800`. Use `--accent-2` for focus and compact accent text on raised surfaces. Use `--line-control` for input boundaries. Preserve the semantic text as well as color for queue status, errors, blockers and success. Keep recurring states and variants in the existing React primitives and their Figma counterparts on the local component page. Match Figma variables using their WEB references to the CSS custom properties.

| WCAG contrast sample | Ratio |
|---|---:|
| Fog Silver on Gunmetal Night | 15.38 |
| Secondary text on the card surface | 8.08 |
| Tertiary text on the raised hover surface | 4.86 |
| Gunmetal Night on the Molten Orange primary action | 5.87 |
| Orange focus on the raised hover surface | 5.63 |
| Control border against the input surface | 3.57 |

These are static color measurements. The browser suite also verifies computed sidebar contrast, keyboard focus and reflow at small widths.

## Screen audit

| Screen | Workflow and current UX |
|---|---|
| Overview | Start production appears before workstation telemetry. It links to Accounts and AI Providers and, when there is a known account, its Daily and Review screens. Live jobs, accounts, errors, connections, costs and workers remain visible. |
| Accounts | Account cards link to Daily alongside the existing account, Discovery and Branding actions. First-time setup and empty-state copy describe the config and seed process. |
| Daily production | The account-scoped page shows the storyboard profile and dated assignment side by side or stacked on mobile. The missing-storyboard and empty-assignment states point to the existing Creative Library and Review handoff. |
| Discovery | Profiles, results and account settings remain in one view. Tabs support arrow keys, Home and End with visible focus. Credential and result states continue to come from the API. |
| Creative Library | Added a direct account navigation link. The storyboard editor retains version and provider status, including ComfyUI export and take import alongside the supported Daily queue path. |
| Avatar Studio | Added a direct account navigation link. Voice and source requirements and queue state remain in the account workflow. |
| Providers and Connections | Retained the separate operational screens and the catalog, routing, budget and credential states. Shared input and button styling applies to both. |
| Clips & Editor / Review | The same Review route shows clips, cut boundaries, transcript and exact-master actions. Form boundaries and focus are easier to distinguish. Narrow layouts continue to stack the editor controls. |
| Queue and Workers | Queue status and worker health use API states and semantic labels. Both are directly reachable from the navigation and Dashboard. |
| Social Hub | Added direct account navigation and a Daily entry. Scheduling remains a rehearsal here. Scope, receipts, failed outcomes, and existing operator submission paths retain their original semantics. |
| Costs and Settings | Budget states, usage, language selection and diagnostic actions reuse the shared tokens. Navigation remains available on desktop and in the mobile drawer. |

## Product copy and media

- The bilingual copy lives in [landing/copy.ts](../frontend/src/landing/copy.ts).
- The product image is a WebP capture of the React Review UI running in Playwright. It uses synthetic project metadata and a frame from Factory’s original Tavi acceptance sample. The Factory rig is recorded in [the asset provenance](oss/OSS_ADOPTED_CODE_PROVENANCE.md). The asset contains no audio, user footage, provider credentials or live account data.
- Figma composes the Review visual from editable layers and uses the original Tavi still only inside the video canvas.
- Verify public capability descriptions against the [connected MVP handoff](REUSE_FIRST_MVP.md) and [qualified workflow state](oss/AUTONOMOUS_STATE.md). [ComfyUI](oss/COMFY_SHOT.md) supports a five-second local preview profile through the configured Daily GPU queue and retains manual export/import. The normal Social Hub schedule is a rehearsal. Private YouTube and the X pilot require supported, authorized connections.

## Validation and release

Run `npm run typecheck`, `npm run build`, `npm run test:unit` and `npm run test:e2e` in `frontend`. Use the seeded FastAPI workflow in [CI](../.github/workflows/ci.yml). `BASE_URL` targets a test instance and `CHROMIUM_PATH` allows Playwright to use an installed Chromium-based browser. The landing test checks both locales, keyboard entry and FAQ, rendered image, viewport reflow and entry into Daily. The shell tests cover existing and new navigation, focus restoration, account switching and Review draft survival across resize.

Use the baseline checkout and a seeded isolated database for before-and-after captures. For the new landing, capture language variants at desktop and mobile widths. Keep screenshots with fixture or demo data. The primary application chat owns main integration after relevant checks. Public hosting and DNS are separate owner-authorized steps.
