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
