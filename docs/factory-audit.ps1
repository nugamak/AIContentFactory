<#
  AI Content Factory - Phase 1 environment audit
  Read-only: installs nothing and changes no settings.
  Runs a few 1-3 second FFmpeg tests in a temp folder and deletes it afterwards.
  No administrator rights needed.

  Run from the folder where this file is saved:
    powershell -ExecutionPolicy Bypass -File .\factory-audit.ps1

  The report is saved to your Desktop as factory-audit.txt
#>
param(
  [string]$FfmpegDir   = 'C:\Users\agai2\Desktop\ffmpeg-9.0.2-essentials_build\ffmpeg-9.0.2-essentials_build\bin',
  [string]$ProjectPath = 'C:\AIContentFactory',
  [string]$OutFile     = (Join-Path ([Environment]::GetFolderPath('Desktop')) 'factory-audit.txt')
)

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'
$script:lines = New-Object System.Collections.Generic.List[string]

function Out-Line([string]$s = '') { $script:lines.Add($s); Write-Host $s }
function Section([string]$name) { Out-Line ''; Out-Line ('=' * 72); Out-Line $name; Out-Line ('=' * 72) }

function Find-Exe([string]$name) {
  $c = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) { return $c.Source } else { return $null }
}

function Run-Exe([string]$exe, [string[]]$argList) {
  $path = Find-Exe $exe
  if (-not $path) { return $null }
  try { return ((& $path @argList 2>&1 | Out-String).Trim()) }
  catch { return "ERROR: $($_.Exception.Message)" }
}

function First-Line([string]$s) {
  if ($s) { return ($s -split "`r?`n")[0] } else { return '-' }
}

function Test-Write([string]$dir) {
  $f = Join-Path $dir ('.factory-write-test-' + [guid]::NewGuid().ToString('N'))
  try {
    Set-Content -LiteralPath $f -Value 'x' -ErrorAction Stop
    Remove-Item -LiteralPath $f -Force -ErrorAction Stop
    return 'writable'
  } catch { return "NOT writable ($($_.Exception.Message))" }
}

Out-Line 'AI Content Factory - environment audit'
Out-Line ('Generated: {0}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'))
Out-Line ('PowerShell: {0}' -f $PSVersionTable.PSVersion)
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Out-Line "Running as administrator: $isAdmin"

# ---------------------------------------------------------------------
Section 'A-C. Windows / CPU / RAM / power'
$os = Get-CimInstance Win32_OperatingSystem
Out-Line ('Windows: {0} | version {1} | build {2} | {3}' -f $os.Caption, $os.Version, $os.BuildNumber, $os.OSArchitecture)
$dv = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction SilentlyContinue).DisplayVersion
Out-Line "Windows release: $dv"
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
Out-Line ('CPU: {0} | {1} cores / {2} threads | max {3} MHz' -f $cpu.Name.Trim(), $cpu.NumberOfCores, $cpu.NumberOfLogicalProcessors, $cpu.MaxClockSpeed)
Out-Line ('RAM: {0:N1} GB total | {1:N1} GB free now' -f ($os.TotalVisibleMemorySize / 1MB), ($os.FreePhysicalMemory / 1MB))
$lp = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name LongPathsEnabled -ErrorAction SilentlyContinue).LongPathsEnabled
Out-Line ('LongPathsEnabled: {0}' -f $(if ($lp -eq 1) { 'yes' } else { 'no' }))
$bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
if ($bat) { Out-Line ('Battery: {0}% | on AC power: {1}' -f $bat.EstimatedChargeRemaining, ($bat.BatteryStatus -eq 2)) }
Out-Line ('Power plan: {0}' -f (First-Line (Run-Exe 'powercfg' @('/getactivescheme'))))

# ---------------------------------------------------------------------
Section 'D-G. GPU / NVIDIA driver / CUDA'
Get-CimInstance Win32_VideoController | ForEach-Object {
  Out-Line ('Adapter: {0} | driver {1}' -f $_.Name, $_.DriverVersion)
}
$smi = Find-Exe 'nvidia-smi'
if (-not $smi -and (Test-Path -LiteralPath 'C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe')) {
  $smi = 'C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe'
}
if ($smi) {
  $q = (& $smi --query-gpu=name,driver_version,memory.total,memory.used,memory.free,temperature.gpu,power.limit --format=csv 2>&1 | Out-String).Trim()
  Out-Line 'nvidia-smi:'
  ($q -split "`r?`n") | ForEach-Object { Out-Line "  $_" }
  $hdr = (& $smi 2>&1 | Out-String)
  if ($hdr -match 'CUDA Version:\s*([\d\.]+)') { Out-Line "Max CUDA version supported by driver: $($Matches[1])" }
  $apps = (& $smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader 2>&1 | Out-String).Trim()
  Out-Line ('GPU compute processes right now: {0}' -f $(if ($apps) { $apps } else { 'none' }))
} else {
  Out-Line 'nvidia-smi: NOT FOUND'
}
$nvcc = Run-Exe 'nvcc' @('--version')
if ($nvcc -and $nvcc -match 'release ([\d\.]+)') { Out-Line "CUDA toolkit (nvcc): $($Matches[1])" }
else { Out-Line 'CUDA toolkit (nvcc): not installed (not required for faster-whisper)' }
Out-Line ('CUDA_PATH: {0}' -f $(if ($env:CUDA_PATH) { $env:CUDA_PATH } else { '-' }))
Out-Line 'CUDA runtime DLLs on PATH (needed by CTranslate2 / faster-whisper on GPU):'
$pathDirs = @($env:PATH -split ';' | Where-Object { $_ })
foreach ($dll in 'cublas64_12.dll', 'cublasLt64_12.dll', 'cudnn64_9.dll', 'cudnn_ops64_9.dll', 'cudnn_cnn64_9.dll') {
  $hit = $null
  foreach ($d in $pathDirs) {
    try { if ([IO.File]::Exists([IO.Path]::Combine($d.Trim('"'), $dll))) { $hit = $d; break } } catch {}
  }
  Out-Line ('  {0}: {1}' -f $dll, $(if ($hit) { $hit } else { 'not on PATH' }))
}

# ---------------------------------------------------------------------
Section 'H-K. FFmpeg / FFprobe / build flags / filters / encoders'
Out-Line "Configured folder: $FfmpegDir"
Out-Line ('  exists: {0}' -f (Test-Path -LiteralPath $FfmpegDir))
$inPath = @(Get-Command ffmpeg -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
Out-Line ('ffmpeg found on PATH: {0}' -f $(if ($inPath.Count) { $inPath -join '; ' } else { 'no' }))
$ff = Join-Path $FfmpegDir 'ffmpeg.exe'
$fp = Join-Path $FfmpegDir 'ffprobe.exe'
if (-not (Test-Path -LiteralPath $ff) -and $inPath.Count) {
  $ff = $inPath[0]
  $fp = Join-Path (Split-Path $ff) 'ffprobe.exe'
}

if (Test-Path -LiteralPath $ff) {
  Out-Line "Using ffmpeg: $ff"
  Out-Line ('  ' + (First-Line (& $ff -hide_banner -version 2>&1 | Out-String)))
  if (-not (Test-Path -LiteralPath $fp)) { $alt = Find-Exe 'ffprobe'; if ($alt) { $fp = $alt } }
  Out-Line ('ffprobe: {0}' -f $(if (Test-Path -LiteralPath $fp) { $fp } else { 'NOT FOUND' }))

  $conf = (& $ff -hide_banner -buildconf 2>&1 | Out-String)
  Out-Line 'Build flags:'
  foreach ($flag in 'libass', 'libfreetype', 'libharfbuzz', 'libfribidi', 'fontconfig', 'libfontconfig',
                    'ffnvcodec', 'nvenc', 'nvdec', 'cuvid', 'cuda-llvm', 'libx264', 'libx265', 'libvpl', 'libzimg') {
    Out-Line ('  --enable-{0}: {1}' -f $flag, [bool]($conf -match ('--enable-' + [regex]::Escape($flag) + '(\s|$)')))
  }

  $filters = (& $ff -hide_banner -filters 2>&1 | Out-String)
  Out-Line 'Filters:'
  foreach ($f in 'ass', 'subtitles', 'loudnorm', 'ebur128', 'silencedetect', 'acrossfade', 'afade',
                 'sidechaincompress', 'blackdetect', 'freezedetect', 'scdet', 'zscale', 'scale_cuda', 'hwupload_cuda') {
    Out-Line ('  {0}: {1}' -f $f, [bool]($filters -match ('(?m)^\s*\S+\s+' + [regex]::Escape($f) + '\s')))
  }

  $enc = (& $ff -hide_banner -encoders 2>&1 | Out-String)
  Out-Line 'Encoders:'
  foreach ($e in 'h264_nvenc', 'hevc_nvenc', 'av1_nvenc', 'libx264', 'libx265', 'aac', 'libopus', 'libmp3lame') {
    Out-Line ('  {0}: {1}' -f $e, [bool]($enc -match ('(?m)^\s*\S+\s+' + [regex]::Escape($e) + '\s')))
  }

  Out-Line 'Functional tests (a listed encoder or filter can still fail at runtime):'
  $tmp = Join-Path $env:TEMP ('factory-audit-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
  New-Item -ItemType Directory -Path $tmp -Force | Out-Null
  $oldCwd = [Environment]::CurrentDirectory
  Push-Location -LiteralPath $tmp
  [Environment]::CurrentDirectory = $tmp

  function Test-FF([string]$name, [string[]]$a) {
    $o = (& $ff @a 2>&1 | Out-String)
    $ok = ($LASTEXITCODE -eq 0)
    Out-Line ('  {0}: {1}' -f $name, $(if ($ok) { 'OK' } else { 'FAIL' }))
    if (-not $ok) { ($o.Trim() -split "`r?`n" | Select-Object -Last 3) | ForEach-Object { Out-Line "      $_" } }
  }

  $q = @('-hide_banner', '-nostdin', '-y', '-loglevel', 'error')

  Test-FF 'h264_nvenc encode 1080p' ($q + @('-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=30:duration=2',
                                              '-c:v', 'h264_nvenc', '-f', 'null', '-'))
  Test-FF 'libx264 encode 1080p' ($q + @('-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=30:duration=2',
                                           '-c:v', 'libx264', '-preset', 'veryfast', '-f', 'null', '-'))

  $ass = @'
[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BorderStyle, Outline, Alignment
Style: Default,Arial,64,&H00FFFFFF,&H00000000,1,4,2

[Events]
Format: Layer, Start, End, Style, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Default,Audit {\b1}test{\b0}
'@
  Set-Content -LiteralPath (Join-Path $tmp 'test.ass') -Value $ass -Encoding UTF8
  Test-FF 'libass subtitle burn-in 1080x1920' ($q + @('-f', 'lavfi', '-i', 'color=c=black:size=1080x1920:rate=30:duration=1',
                                                        '-vf', 'ass=test.ass', '-f', 'null', '-'))
  Test-FF 'loudnorm I=-14 TP=-1 LRA=7' ($q + @('-f', 'lavfi', '-i', 'sine=frequency=440:duration=3',
                                                 '-af', 'loudnorm=I=-14:TP=-1:LRA=7', '-f', 'null', '-'))
  Test-FF 'silencedetect' ($q + @('-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '2',
                                    '-af', 'silencedetect=n=-50dB:d=0.5', '-f', 'null', '-'))

  Set-Content -LiteralPath (Join-Path $tmp 'graph.txt') -Value '[0:v]scale=640:360[v]' -Encoding ASCII
  Test-FF 'filtergraph from file: -/filter_complex (new syntax)' ($q + @('-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=1',
                                                                          '-/filter_complex', 'graph.txt', '-map', '[v]', '-f', 'null', '-'))
  Test-FF 'filtergraph from file: -filter_complex_script (legacy)' ($q + @('-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=1',
                                                                            '-filter_complex_script', 'graph.txt', '-map', '[v]', '-f', 'null', '-'))
  Test-FF 'mux test.mp4 (libx264 + aac)' ($q + @('-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=2',
                                                   '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
                                                   '-c:v', 'libx264', '-preset', 'veryfast', '-c:a', 'aac', '-shortest', 'test.mp4'))

  if ((Test-Path -LiteralPath $fp) -and (Test-Path -LiteralPath (Join-Path $tmp 'test.mp4'))) {
    $pj = (& $fp -v error -print_format json -show_format -show_streams test.mp4 2>&1 | Out-String)
    $ok = ($LASTEXITCODE -eq 0)
    try {
      $j = $pj | ConvertFrom-Json
      Out-Line ('  ffprobe JSON: {0} | streams {1} | duration {2}s' -f $(if ($ok) { 'OK' } else { 'FAIL' }), @($j.streams).Count, $j.format.duration)
    } catch { Out-Line '  ffprobe JSON: FAIL (output could not be parsed)' }
  } else {
    Out-Line '  ffprobe JSON: skipped (ffprobe or test.mp4 missing)'
  }

  Pop-Location
  [Environment]::CurrentDirectory = $oldCwd
  Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
} else {
  Out-Line 'ffmpeg.exe NOT FOUND - FFmpeg tests skipped'
}

# ---------------------------------------------------------------------
Section 'L-M, Q. Python / environments / packages / SQLite'
$pyl = Run-Exe 'py' @('-0p')
if ($pyl) {
  Out-Line 'py launcher - installed interpreters:'
  ($pyl -split "`r?`n") | ForEach-Object { Out-Line "  $_" }
} else { Out-Line 'py launcher: not installed' }
$pys = @(Get-Command python -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
Out-Line ('python on PATH: {0}' -f $(if ($pys.Count) { $pys -join '; ' } else { 'no' }))
if ($pys | Where-Object { $_ -like '*WindowsApps*' }) { Out-Line '  note: a Microsoft Store alias (WindowsApps) is on PATH' }
foreach ($t in 'conda', 'uv') {
  $v = Run-Exe $t @('--version')
  Out-Line ('{0}: {1}' -f $t, $(if ($v) { First-Line $v } else { 'not installed' }))
}
foreach ($v in (Join-Path $ProjectPath '.venv'), (Join-Path $ProjectPath 'venv')) {
  if (Test-Path -LiteralPath (Join-Path $v 'Scripts\python.exe')) { Out-Line "Project virtualenv found: $v" }
}

$probe = @'
import sys, sqlite3
from importlib import metadata as md
print("python", sys.version.split()[0], "|", sys.executable, "|", "64-bit" if sys.maxsize > 2**32 else "32-bit")
print("in virtualenv:", sys.prefix != getattr(sys, "base_prefix", sys.prefix))
print("sqlite library:", sqlite3.sqlite_version)
pkgs = ["faster-whisper", "ctranslate2", "torch", "numpy", "fastapi", "uvicorn", "pydantic",
        "sqlalchemy", "alembic", "psutil", "pywin32", "yt-dlp", "opencv-python", "mediapipe",
        "playwright", "nvidia-cublas-cu12", "nvidia-cudnn-cu12", "google-api-python-client"]
for p in pkgs:
    try:
        v = md.version(p)
    except Exception:
        v = "-"
    print("  pkg %-26s %s" % (p, v))
try:
    import ctranslate2
    print("ctranslate2 CUDA devices:", ctranslate2.get_cuda_device_count())
    print("ctranslate2 CUDA compute types:", sorted(ctranslate2.get_supported_compute_types("cuda")))
except Exception as e:
    print("ctranslate2 check:", type(e).__name__, str(e)[:160])
'@

$pyExe = $pys | Where-Object { $_ -notlike '*WindowsApps*' } | Select-Object -First 1
$pyArgs = @()
if (-not $pyExe -and $pyl) { $pyExe = Find-Exe 'py'; $pyArgs = @('-3') }
if ($pyExe) {
  $pf = Join-Path $env:TEMP ('factory-audit-probe-' + [guid]::NewGuid().ToString('N').Substring(0, 8) + '.py')
  Set-Content -LiteralPath $pf -Value $probe -Encoding ASCII
  $pyArgs += $pf
  $r = (& $pyExe @pyArgs 2>&1 | Out-String).Trim()
  ($r -split "`r?`n") | ForEach-Object { Out-Line $_ }
  Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
} else {
  Out-Line 'No usable Python interpreter found'
}
$sq = Run-Exe 'sqlite3' @('-version')
Out-Line ('sqlite3 CLI: {0}' -f $(if ($sq) { First-Line $sq } else { 'not installed (optional)' }))

# ---------------------------------------------------------------------
Section 'N-P. Node / package managers / Git'
foreach ($t in 'node', 'npm', 'pnpm', 'yarn', 'git') {
  $v = Run-Exe $t @('--version')
  Out-Line ('{0}: {1}' -f $t, $(if ($v) { First-Line $v } else { 'not installed' }))
}
$gl = Run-Exe 'git' @('config', '--global', 'core.longpaths')
Out-Line ('git core.longpaths: {0}' -f $(if ($gl) { $gl } else { 'not set' }))

# ---------------------------------------------------------------------
Section 'R-T. Disks / project path / write permissions'
Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object {
  Out-Line ('Disk {0} {1,8:N1} GB free of {2,8:N1} GB | {3}' -f $_.DeviceID, ($_.FreeSpace / 1GB), ($_.Size / 1GB), $_.FileSystem)
}
Out-Line "Project path: $ProjectPath"
if (Test-Path -LiteralPath $ProjectPath) {
  Out-Line '  exists: yes'
  Out-Line "  write: $(Test-Write $ProjectPath)"
  $items = @(Get-ChildItem -LiteralPath $ProjectPath -Force -ErrorAction SilentlyContinue | Select-Object -First 50)
  Out-Line "  top-level entries (first $($items.Count)):"
  $items | ForEach-Object { Out-Line ('    {0}{1}' -f $_.Name, $(if ($_.PSIsContainer) { '\' } else { '' })) }
} else {
  $parent = Split-Path -Parent $ProjectPath
  Out-Line '  exists: no'
  Out-Line "  parent $parent write: $(Test-Write $parent)"
}
Out-Line "User profile: $env:USERPROFILE"
Out-Line ('  non-ASCII characters in profile path: {0}' -f [bool]($env:USERPROFILE -match '[^\x00-\x7F]'))
Out-Line "TEMP: $env:TEMP | write: $(Test-Write $env:TEMP)"

# ---------------------------------------------------------------------
Section 'U. Local ports'
$listen = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue)
foreach ($p in 8000, 8001, 8080, 5173, 3000, 5432, 6379) {
  $hit = $listen | Where-Object { $_.LocalPort -eq $p } | Select-Object -First 1
  if ($hit) {
    $pn = (Get-Process -Id $hit.OwningProcess -ErrorAction SilentlyContinue).ProcessName
    Out-Line ('  port {0}: IN USE by {1} (pid {2})' -f $p, $pn, $hit.OwningProcess)
  } else {
    Out-Line ('  port {0}: free' -f $p)
  }
}

# ---------------------------------------------------------------------
Section 'V. Other relevant tools'
foreach ($t in 'yt-dlp', 'docker') {
  $v = Run-Exe $t @('--version')
  Out-Line ('{0}: {1}' -f $t, $(if ($v) { First-Line $v } else { 'not installed' }))
}

Section 'End of report'
try {
  $script:lines | Set-Content -LiteralPath $OutFile -Encoding UTF8
  Write-Host ''
  Write-Host "Report saved to: $OutFile" -ForegroundColor Green
} catch {
  Write-Host "Could not save the report: $($_.Exception.Message)" -ForegroundColor Red
}
