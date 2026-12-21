# Reference board and beat markers

Windows, 2026-12-21. CPU fixture in [acceptance_reference_board.py](../../tests/acceptance_reference_board.py) on [#323](https://github.com/nugamak/AIContentFactory/tree/163221b0d6db2ae9469c7c438e503a992fbc5cda). Python 3.11.14 and the existing NumPy 2.4.6, no new dependencies. Run `python -B -m pytest -q -s tests/acceptance_reference_board.py`. Without NumPy this explicit experiment skips. No product import or UI change.

## Decision and handoff

The actual Creative Library de-duplicates uploaded bytes by account and SHA. Preserve a role, rights, evidence and restrictions on each versioned binding. Use account plus plan id/version/payload digest as the scope and stable scene ID for selection. Then match character id/version, role and blob digest. A separate project identifier is not available in this probe. Never infer ownership from a hash. Plan projections have to recheck current rights before use, even when old references remain readable.

The trial sent ten uploads for five original geometric images. Five rows remained, and the saved shots had 1, 5 and 1 bindings. A foreign character reusing missing blobs, foreign plan read and wrong digest were refused. Updating the character did not mutate the frozen plan. See [measurements](REFERENCE_BOARD_RESULTS.json). Opening an item in the Director should resolve that exact version, show status, role, source, evidence, palette and editable tags and require an explicit new selection. The two style bindings represent lighting and finish as separate editorial labels. Backend roles remain unchanged. A local collection view can be a projection of those bindings. No new store or automatic reassignment.

- Matching the prop role returned the tagged parcel. Two pixels of translation changed one of 72 horizontal block comparisons. A different color changed zero. Show both previews, compare palette and preserve both identities. Only identical bytes are eligible for storage deduplication.
- Ten self-queries over 1,024 seeded normalized vectors of dimension 256 took 2.37 ms in one run with a 1 MiB matrix. This measures exact NumPy lookup only, with no recall, embedding quality or SQLite performance claim. Keep the existing SQLite metadata scope and filter authorized rows before any optional scoring. Consider FAISS only after testing real corpus size and latency with deletion and scope controls.
- Controlled 5 s PCM clicks gave 120.0 BPM and ten markers from 250 to 4750 ms. A second 96 BPM track gave 95.2, silence yielded no candidate. A simple 10 ms RMS window illustrates candidate markers only. Unknown speech, mixed music, mood and license remain unresolved. Never cut to a marker or replace audio without a new edit and Review.

## Source decisions

| Exact pin and manifest | Code license | Source review only |
|---|---|---|
| [mlfoundations/open_clip](https://github.com/mlfoundations/open_clip/blob/a714009b29a9043d93f2831e8977d0aa1d98cf4b/pyproject.toml) `a714009b29a9043d93f2831e8977d0aa1d98cf4b` | [MIT](https://github.com/mlfoundations/open_clip/blob/a714009b29a9043d93f2831e8977d0aa1d98cf4b/LICENSE) | [src/open_clip/factory.py](https://github.com/mlfoundations/open_clip/blob/a714009b29a9043d93f2831e8977d0aa1d98cf4b/src/open_clip/factory.py) · create_model_and_transforms can initialize an encoder. Torch ≥2.6 and torchvision. Require an individually cleared checkpoint, digest, measured memory and retrieval controls. NEEDS_WEIGHTS. |
| [facebookresearch/faiss](https://github.com/facebookresearch/faiss/blob/e280b7c3ad30ab8caeae0af6a120e9d3c49cfc2a/pyproject.toml) `e280b7c3ad30ab8caeae0af6a120e9d3c49cfc2a` | [MIT](https://github.com/facebookresearch/faiss/blob/e280b7c3ad30ab8caeae0af6a120e9d3c49cfc2a/LICENSE) | [faiss/IndexFlat.h](https://github.com/facebookresearch/faiss/blob/e280b7c3ad30ab8caeae0af6a120e9d3c49cfc2a/faiss/IndexFlat.h) · IndexFlatIP exposes exact inner products. Compare normalized vectors to direct dot products before adding a compiled Windows package. No FAISS run. |
| [LAION-AI/CLAP](https://github.com/LAION-AI/CLAP/blob/1fd4c37df5ffbfcfbad5415c170bc66cf94c9994/pyproject.toml) `1fd4c37df5ffbfcfbad5415c170bc66cf94c9994` | [CC0-1.0](https://github.com/LAION-AI/CLAP/blob/1fd4c37df5ffbfcfbad5415c170bc66cf94c9994/LICENSE) | [src/laion_clap/hook.py](https://github.com/LAION-AI/CLAP/blob/1fd4c37df5ffbfcfbad5415c170bc66cf94c9994/src/laion_clap/hook.py) · get_audio_embedding_from_data and get_text_embedding are useful. load_ckpt can download if unspecified. NumPy <2 and Torch/torchaudio conflict with the minimal trial, which uses NumPy 2.4.6. NEEDS_WEIGHTS. |
| [librosa/librosa](https://github.com/librosa/librosa/blob/052e15f59e858bc32effb31323284a73314eb0c3/pyproject.toml) `052e15f59e858bc32effb31323284a73314eb0c3` | [ISC](https://github.com/librosa/librosa/blob/052e15f59e858bc32effb31323284a73314eb0c3/LICENSE.md) | [librosa/beat.py](https://github.com/librosa/librosa/blob/052e15f59e858bc32effb31323284a73314eb0c3/librosa/beat.py) · beat_track exposes waveform/onsets, hop length and output units. This revision requires Python ≥3.13 and SciPy/Numba. No in-place installation into Python 3.11. Older inventory pin af8c839fb15317fa2712ea66e7a22da6a9267b32 stays historical. |
| [JohannesBuchner/imagehash](https://github.com/JohannesBuchner/imagehash/blob/60556dfd72fb9cfc9bb4c48a22ec31e1f5bb6221/setup.py) `60556dfd72fb9cfc9bb4c48a22ec31e1f5bb6221` | [BSD-2-Clause](https://github.com/JohannesBuchner/imagehash/blob/60556dfd72fb9cfc9bb4c48a22ec31e1f5bb6221/LICENSE) | [imagehash/__init__.py](https://github.com/JohannesBuchner/imagehash/blob/60556dfd72fb9cfc9bb4c48a22ec31e1f5bb6221/imagehash/__init__.py) · dhash changes with horizontal luminance. The distribution also lists Pillow, SciPy and PyWavelets. Use shape as a suggestion only. The rectangular mean comparison in our test is independent. |

The [LAION model card](https://huggingface.co/laion/larger_clap_music) labels the model Apache-2.0. [Repository listing](https://huggingface.co/laion/larger_clap_music/tree/main) reported 776 MB for pytorch_model.bin and [history](https://huggingface.co/laion/larger_clap_music/commits/main) showed a0b4534. Full SHA and binary integrity unverified. No model or dataset license inherits from the library. Model compatibility with the CLAP loader, accuracy, required RAM and VRAM are unmeasured. No weight download, music licensing or redistribution. No upstream code copied.

## Public interface references

Observed landing pages only. No account or simulations of live vendor features. Keep the following design ideas separate from evidence of availability in Factory.

- [www.cosmos.so](https://www.cosmos.so/) · Search discovery. Offer user tags before expensive ranking.
- [same.energy](https://same.energy/) · Image and text inputs, with a Creative Commons search option. Require separate rights evidence.
- [www.krea.ai](https://www.krea.ai/) · Image tools and model selection. Distinguish asset choice from generation.
- [lexica.art](https://lexica.art/) · Separate search and generate actions.
- [www.midjourney.com](https://www.midjourney.com/) · Explore and account entry. Keep browsing and execution status separate.
- [www.recraft.ai](https://www.recraft.ai/) · Style examples. Present a shared style as a versioned reference.
- [bfl.ai](https://bfl.ai/) · Image product families. Keep model capability separate from style.
- [mobbin.com](https://mobbin.com/) · Design reference collections. Group related examples in project scope.
- [www.relume.io](https://www.relume.io/) · Design workflow presentation. Show sequence and dependencies.
- [cyanite.ai](https://cyanite.ai/) · Conversational music search. Keep mood and factual signal measures separate.
