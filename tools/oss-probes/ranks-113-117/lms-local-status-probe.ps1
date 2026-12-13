$ErrorActionPreference='Stop'
$tool=(Get-Command lms -CommandType Application).Source
$version=@(& $tool version --json 2>&1 | ForEach-Object { "$_" })
$versionExit=$LASTEXITCODE
$versionText=$version | Where-Object { $_ -match '^\{' } | Select-Object -First 1
$versionValue=$null
if ($versionText) { $versionValue=($versionText | ConvertFrom-Json).version }
# The installed CLI may not implement the newer daemon status command.
$statusOutput=@(& $tool daemon status --json 2>&1 | ForEach-Object { "$_" })
$statusExit=$LASTEXITCODE
$statusText=$statusOutput | Where-Object { $_ -match '^\{' } | Select-Object -First 1
$status=$null
if ($statusText) { $status=($statusText | ConvertFrom-Json).status }
@{
  platform=[Environment]::OSVersion.Platform.ToString(); cliSha256=(Get-FileHash -LiteralPath $tool -Algorithm SHA256).Hash.ToLowerInvariant();
  versionExit=$versionExit; cliVersion=$versionValue; statusExit=$statusExit; daemonStatus=$status;
  statusHelpOnly=($null -eq $status -and (($statusOutput -join ' ') -match 'Usage:'));
  modelLoaded=$false; serverStartRequested=$false;
} | ConvertTo-Json
