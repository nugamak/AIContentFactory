# Factory Studio beta UX review

This pass starts from `c1dcbf0`, which includes the original studio and landing update and the automatic Daily pipeline. It keeps the existing visual system and uses the existing account routes, saved Daily profile, render state, and Review workflow.

## Findings and changes

| Scenario | Finding | Change |
| --- | --- | --- |
| Understand the product from the landing | The preview and copy gave little context for automatic Daily. The hero became cramped at tablet widths. | Refine the responsive hierarchy, let readers open the full-size preview, and describe the supported Russian three-shot workflow in both languages. |
| Start a scheduled or on-demand episode | The date and primary action were interleaved with configuration. The saved schedule was hard to spot. | Bring the selected day, Create episode, and saved local time and time zone together. Keep the manual profile's Prepare assignment path. |
| Follow the three scene renders | A job status was visible, but waiting on a GPU and the state of each shot were hard to distinguish. | Show an accessible progress bar, the state of each scene, and plain-language GPU, Piper, and failure guidance based on the existing status. |
| Recover an episode and review the master | Recovery navigation and the target of Review were easy to miss. | Link to the active account's queue during recovery and preserve the exact run and item link when the existing pipeline returns a verified master. |
| Add an account or configure models | Setup steps were spread across pages. Credential presence could look like a connection test. | Add a short account-setup disclosure, provider jump links, and distinct connection and credential states. Explain the local requirements for automatic Daily. |
| Check partner graphic placement and captions | Placement options and caption actions benefited from more context on small screens. | Preview the partner image inside a vertical frame and group captions in their own section next to the existing Review workflow. |
| Operate the studio at phone widths | A long Russian status could extend outside its provider card. | Let status labels wrap and cover this layout in the bilingual Playwright matrix. |

## Verification

- The Playwright matrix uses Chromium at 320, 390, 768, and 1440 CSS pixels in English and Russian. It exercises the landing, Overview, Daily, Accounts, Providers, and Review, including keyboard focus and horizontal overflow. Targeted coverage exercises GPU waiting, failure guidance, the exact Review link, and existing caption and master controls.
- Screenshot evidence uses the built frontend. Daily and Review screenshots use known test states with an existing Tavi sample. The UI tests exercise the boundaries of those states without requesting paid generation or publishing content.
- The visual and keyboard review informed this pass. An independent Gemini API call requires a live-enabled evaluation connection and an authorized budget. Neither was available at review time.

## Design and tokens

- [Factory Studio components and editable states](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=6-2)
- [Product screens and setup layouts](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=7-2)
- [English and Russian landing layouts](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=8-2)

The Figma color variables use the WEB references and values from [the frontend token stylesheet](../frontend/src/styles/tokens.css). The file contains editable components and scenes for the handoff. The working frontend remains the reference for interaction, localization, and responsive behavior.
