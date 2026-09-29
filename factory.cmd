@echo off
rem AI Content Factory launcher: runs factory commands inside the project environment.
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv was not found. Install it from https://docs.astral.sh/uv/ and open a new terminal.
  exit /b 1
)
uv run --locked factory %*
