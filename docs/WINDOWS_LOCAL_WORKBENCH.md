# Windows local workbench (prepared build)

This entry point is for an unpacked, trusted build on a single Windows PC. It
does not install Python, models or OS services. It does not configure login
startup. Keep the application folder at its original path and writable by the
current user.

## Staging once

Prepare the project virtual environment with its locked dependencies and Tk,
build the web UI, and provision a supported FFmpeg and ffprobe build. Run
`tools/Prepare-FactoryShortcut.ps1` from PowerShell as the current user. This
only creates `data/desktop-local/Factory.lnk`. Distribute no local settings,
test data, binaries or credentials in Git. For optional offline dialogue, an
operator can provision the three existing `FACTORY_AVATAR_PIPER_*` settings
(BIN, SHA256, MODELS) in `data/desktop-local/tools.env`. Use a trusted
executable and pinned model pair. Never insert secrets in this file.

## Running

1. Double-click **Factory** in the prepared local folder, then **Открыть Factory**.
   The launcher holds 127.0.0.1 port 4771 and starts the regular web app and
   CPU worker. A second launch cannot take that port. If startup fails, check
   the build and the local logs. Do not stop a different process to free the port.
2. With a trusted Piper executable and its deployment hash in place, use
   **Выбрать папку голосов Piper…** in the launcher to select one supported
   ONNX file. The adjacent JSON and all three hashes must match. This sets
   the local folder for both voices on next launch. Verify the available
   profiles under AI Providers before selecting a character voice.
3. Select an account and a saved storyboard in Daily. For a manual run, attach
   the allowed takes and WAVs, or synthesize the saved lines with a configured
   voice. Only confirm rights you have. Assemble and hand off to Review.
4. In Review create the master if necessary. Select the current master and use
   **Download master**. Selecting or downloading does not approve the video.
5. Use **Остановить и закрыть** to drain the worker. Closing the browser alone
   leaves the service running. Reopen using the same shortcut to resume.

The profile owns a separate database and media in `data/desktop-local`.
Back up that entire directory with the service stopped. Existing accounts are
not reseeded on restart. This CPU preview does not run network, publishing,
gateway AI or GPU workers. It is not a network sandbox. Explicit connectivity
checks and other web actions may still access configured services. For a GPU
installation use the existing full operator profile separately.

## Private offline Windows Beta

On 64-bit Windows with .NET Framework 4.8, keep `Factory.exe` and `Factory.zip` together in a short, writable, trusted local folder. Verify both hashes against the build receipt before opening the executable. Leave the inner archive intact. Select **Установить и открыть**, then **Открыть Factory**. Use **Factory Beta/Factory.lnk** for subsequent launches. No administrator access, PATH change, model download or sign-in is required. The executable is unsigned. Do not disable platform protections.

Close the studio before maintenance. **Диагностика** verifies installed bytes, Python imports, SQLite, ffprobe and a test x264 encode without opening the account database. If the check fails, keep your data, check disk space, the two original files and the folder path. Restore missing files by installing the same verified kit again. Modified files are never silently replaced.

For an update, back up **Factory Beta/data**, keep the earlier kit, replace the two kit files together and install again. Only the shortcut switches versions. Profiles, SQLite, media, backups, logs, voice settings and tools.env remain under **Factory Beta/data/desktop-local**. Keep the directory private. Existing migrations use the standard backup mechanism. Do not run older binaries against a newer schema. To move, close the app, move the whole folder, then run setup again to refresh the shortcut. Absolute optional tool locations may need to be reselected.

**Удалить версию** removes matching program files of this exact kit after confirmation. Other versions, modified files and data remain. Keep each kit to manage its version. The setup files themselves can then be removed. No Windows service or startup task is installed.

### Recovering a closed beta after interrupted extraction

Close setup and the studio. Keep a complete backup of the closed folder, including
`Factory Beta/data`, the original kit and all program directories. Work on a separate
copy. Check the trusted kit receipt, free space and the instructions for that release.
Never run a partial file, use a temporary file as a replacement or merge profiles.

* **Missing program file.** Retry **Установить и открыть** from the verified pair
  in the same folder. Leave any `.unpack-*.tmp` remnants alone.
* **An older installer left a truncated file in its final location.** A retry of
  that version can fail with `InvalidDataException`. This code alone does not
  establish the cause. If a compatible newer kit is approved and has a different
  program directory, follow the update procedure above. It installs alongside the
  incomplete directory and keeps the same data root.
* **Same release, verified interruption only (operator recovery).** On the closed
  working copy, identify the affected `Factory Beta/app-<digest>` by the first
  12 lowercase hex digits of the verified **inner** `Factory.zip` SHA-256. Confirm
  the interruption, the exact partial prefix and the other installed bytes against
  that archive. Preserve the entire affected program directory by renaming it to a
  new unused sibling name. Leave `data` in place. Start the same verified
  `Factory.exe` beside its matching archive and select **Установить и открыть**.
  Avoid the old shortcut until setup completes. Never downgrade a migrated profile.

If the directory is uncertain, contains other changes or links, or the data is
damaged, stop. Keep the original and follow the release's clean-folder instructions
or contact support. After a successful retry, check the project revisions, open the
saved Review items and compare the downloaded masters with their original hashes
before accepting the copy. A blank new profile does not demonstrate recovery.

### Building for internal acceptance

Keep the locked frontend dependencies next to the built UI until packaging is
complete. The Windows builder copies notices from `frontend/node_modules`.
When moving a built `dist` between identical checkouts, restore the matching
dependencies with `npm ci --offline` in `frontend` before building the kit.

Use a clean checkout, a trusted standalone Windows x64 CPython 3.11 with Tcl/Tk, the offline uv cache matching uv.lock and .NET Framework csc. Build the production UI from the lockfile first. Run `python tools/windows_beta/build.py <new-output-folder> <trusted-ffmpeg-build-root>`. The FFmpeg folder supplies bin/ffmpeg.exe, bin/ffprobe.exe, LICENSE and README.txt. Only tracked Factory and seed files, built frontend, runtime, locked base plus editing dependencies, notices and those four FFmpeg files are staged. Do not commit the kit. This local build is for the owner's own machine. Validate signing, bundled component notices and corresponding source obligations for the GPL FFmpeg build before any redistribution.

### Optional local cycle on a pre-provisioned PC

For a private build, the packager may append `--cycle-root <trusted-local-folder>`. Only use an independently checked installation under the intended Windows user's home. This option is specific to the provider layout in `factory/local_cycle.py`. The archive contains a home-relative provider location and code fingerprint. Keep it private. There are no provider binaries or weights shipped by this option.

- Qwen uses the existing local llama.cpp model and runtime checks. Piper uses the pinned executable and verified voice files. An existing voice folder selection is preserved.
- Select the GPU checkbox in Factory.exe and leave the port empty for the local cycle. Setting a port selects the original manually operated endpoint instead. Without the private profile, a blank port still means GPU without ComfyUI. The shortcut always starts CPU mode.
- In the workspace, choose the fictional character and voice, request the Qwen draft and save the desired version. Confirm its Daily assignment. In Daily, generate each take, select it, synthesize the saved lines, and confirm the material rights before assembly and transfer to Review. Render and download the current master. Approval is a separate owner decision.
- For each Wan job, the GPU worker checks admission, the profile, three weight digests, ComfyUI and GGUF Python sources and the CUDA overlay entry points. The existing Python installations, their libraries, CUDA and the local user account remain trusted prerequisites. The status check in the UI is only a file check.
- Keep port 18324 free. Factory starts a loopback process for the job only and checks port ownership before requests. The existing queue retains its intent and output identity across restarts. A lost result without matching evidence cannot authorize another prompt. Reopen with the same profile to resume. Never delete working data to clear an ambiguous job.
