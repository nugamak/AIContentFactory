# Avatar Studio v1

In the chosen ContentAccount, open **Content в†’ Avatar Studio**. Select a saved
fictional Character Bible version and provide a 16-bit PCM WAV you have the
right to use. In Character Bible, choose **Local avatar rig** and save a version.
Mira v1 and Tavi v1 are original stylised 3D characters. Earlier documents
use Mira v1. The selected character version determines the rig on every take.
Tavi uses amber lenses, a split fin silhouette and a ceramic faceplate.
Its geometry and facial channel map have separate SHA-256 pins. Voice comes from the recording. The controls select
duration, rendering quality and how strongly the rig follows the model's
facial animation.

A 5-second take is for playback or download. A 15-second take can open as a
whole composition in Review. **Render master** runs the pinned local OpenEdit
finish and retains the original audio. Select the current master, play it, then
approve that exact version. The approved master appears for the same account
in Social Hub's local simulation. Real connector permissions and publication
gates remain in place.

## Local provisioning

- Factory and its existing GPU and CPU workers must be running. Use the same
  installed FFmpeg/ffprobe pair on the API and worker hosts.
- Set `FACTORY_AVATAR_MODEL_DIR` to an absolute, canonical directory containing
  the five Mark skin files pinned in `factory/backend/avatar/runtime.py`.
- Set `FACTORY_AVATAR_PYTHON` to a verified executable in an isolated runtime
  with ONNX Runtime GPU, NumPy, SciPy and psutil. NVIDIA NVML Python bindings
  are optional for GPU telemetry. Supply the executable's SHA-256 in
  `FACTORY_AVATAR_PYTHON_SHA256`. Maintain your runtime's dependency and CUDA
  pins separately. The executable hash alone cannot attest its dependencies.
- For Review handoff, set `FACTORY_OPENEDIT_MANIFEST` to the verified local
  OpenEdit runtime manifest. Follow the distribution terms applicable to each
  runtime and retain the upstream license notices in any distribution.
- The model is NVIDIA Audio2Face-3D v2.3 Mark, revision
  `5451728e07378df93b04523279e134a9993ae71b`.
  [Pinned model card](https://huggingface.co/nvidia/Audio2Face-3D-v2.3-Mark/blob/5451728e07378df93b04523279e134a9993ae71b/README.md)
  В· [NVIDIA Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/)
  В· [OpenEdit license](https://github.com/veedstudio/open-edit/blob/main/LICENSE).

The adapter uses the existing Factory GPU admission check, lock and worker
leases. The 1,000 MB free-VRAM setting is admission headroom. It is not a
per-process memory forecast. Economy samples the model at 15 Hz and produces
360Г—640 video. Standard samples at 30 Hz and produces 540Г—960. Both output 30
fps. Auxiliary operators and the rig renderer can use the CPU. The model's
heavy operators must run on CUDA. A CUDA failure does not produce a CPU-only
take. On Windows, the driver may withhold the process VRAM counter even when
device metrics are available.

## Limits and next layer

The output is audio-driven facial animation on a stylised 3D rig. Mark supplies temporal facial coefficients. Each built-in rig controls the surfaces
and their response to those channels. Text traits remain part of the Character Bible.
Imported likenesses and custom voices each need their own validated consent
and provenance. Body performance, multi-shot cinematic video, text-to-speech
and photoreal digital doubles need separate engines and evidence.

## Regression tests

Run `pytest tests/test_avatar_studio.py` for offline queue, rights and failure
tests. The test uses an isolated SQLite database and controlled stand-ins for
the GPU worker where appropriate. The real 15-second Playwright scenario in
`frontend/review-e2e/avatar-to-approval.spec.ts` needs a separately running
Factory with the configured model and OpenEdit worker on loopback. Set
`AVATAR_ACCEPTANCE_WAV` to an authorised synthetic recording and
`AVATAR_ACCEPTANCE_EVIDENCE` to an empty evidence directory. Run it with
`playwright test -c playwright.review.config.ts avatar-to-approval` against
that isolated database. The test creates a fictional Character Bible version
and a mock destination in the seeded gaming account.
Set `AVATAR_ACCEPTANCE_RIG=tavi/1` to exercise Tavi from Character Bible to exact master approval.
