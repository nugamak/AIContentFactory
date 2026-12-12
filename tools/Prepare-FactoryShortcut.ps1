# Run once when staging a Windows build, as the current user.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\pythonw.exe'
foreach ($file in @($python, "$root\frontend\dist\index.html", "$root\factory\desktop.py")) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing build component: $file" }
}
$folder = [IO.Directory]::CreateDirectory((Join-Path $root 'data\desktop-local'))
$file = Join-Path $folder.FullName 'Factory.lnk'
if (Test-Path -LiteralPath $file) { throw 'Shortcut already exists.' }
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($file)
$shortcut.TargetPath = $python
$shortcut.WorkingDirectory = $root
$shortcut.Arguments = '-E -s -m factory.desktop'
$shortcut.Description = 'AI Content Factory - Local'
$shortcut.Save()
Write-Output $file
