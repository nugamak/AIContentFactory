$ErrorActionPreference='Stop'
$sourcePath=Join-Path $PWD 'upstream-ondiskhash.cs'
$prefix=@'
#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
'@
$frameworkHash=@'
internal static class FileHash
{
    internal static async Task<string> GetSha256Async(string path)
    {
        var bytes = await File.ReadAllBytesAsync(path);
        return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(bytes));
    }
}
'@
$source=[IO.File]::ReadAllText($sourcePath)
Add-Type -TypeDefinition ($prefix + [Environment]::NewLine + $source + [Environment]::NewLine + $frameworkHash)
$path=Join-Path $PWD 'synthetic-model-label.bin'
[IO.File]::WriteAllText($path,'owned-a')
$hashA=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
$v=[StabilityMatrix.Core.Helper.OnDiskHashVerifier]::new()
$none=[Threading.CancellationToken]::None
$first=$v.MatchesAsync($path,$hashA,$none).GetAwaiter().GetResult()
[IO.File]::WriteAllText($path,'owned-b')
$hashB=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
$stale=$v.MatchesAsync($path,$hashA,$none).GetAwaiter().GetResult()
$newBeforeClear=$v.MatchesAsync($path,$hashB,$none).GetAwaiter().GetResult()
$v.Clear()
$newAfterClear=$v.MatchesAsync($path,$hashB,$none).GetAwaiter().GetResult()
if (-not $first -or -not $stale -or $newBeforeClear -or -not $newAfterClear) { throw 'Unexpected cache semantics' }
@{
  'platform'=[Environment]::OSVersion.Platform.ToString(); 'powershell'=$PSVersionTable.PSVersion.ToString();
  'sourceSha256'=(Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash.ToLowerInvariant();
  'frameworkSha256Shim'=$true; 'initialMatch'=$first; 'samePathStillAcceptedAgainstOldHash'=$stale;
  'newHashMatchedBeforeClear'=$newBeforeClear; 'newHashMatchedAfterClear'=$newAfterClear;
  'applicationStarted'=$false
} | ConvertTo-Json
