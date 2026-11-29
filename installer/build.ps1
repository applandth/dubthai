# Build dist\DubThai-Setup.exe: copy the files that are in git (nothing private, no environments) and run Inno Setup.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$version = (Select-String -Path dubthai\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
$stage = Join-Path $root "dist\stage"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force $stage | Out-Null
# what the program needs at run time (developer tools and test videos stay out)
$skip = '^(tools/|samples/|docs/|installer/DubThai\.iss|installer/build\.ps1|\.gitignore)'
$files = git ls-files | Where-Object { $_ -notmatch $skip }
foreach ($f in $files) {
    $dest = Join-Path $stage $f
    New-Item -ItemType Directory -Force (Split-Path -Parent $dest) | Out-Null
    Copy-Item $f $dest
}
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found (winget install JRSoftware.InnoSetup)" }
& $iscc "/DAppVersion=$version" "/DStage=$stage" installer\DubThai.iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed" }
Write-Host "built dist\DubThai-Setup.exe ($version)"
