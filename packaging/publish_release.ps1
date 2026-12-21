<#
.SYNOPSIS
  Builds the ClipForge Studio installer and publishes it as a GitHub Release.

.DESCRIPTION
  1. Sets __version__ in backend/app/version.py.
  2. Builds the app with PyInstaller (ClipForgeStudio.spec) and the setup with Inno Setup.
  3. Computes the SHA-256 of the setup and writes ClipForgeStudio-Setup.exe.sha256.
  4. Creates the GitHub Release vX.Y.Z with `gh`, uploading both files. The release notes are the
     -Notes file; the in-app updater shows them (use the headings Corregido / Arreglado / Mejorado).
     Publishing requires a clean worktree and an existing local vX.Y.Z tag at HEAD; push the commit
     and tag first so GitHub cannot create the release tag on the default branch by mistake.

  Requirements: .venv with requirements-desktop-build.txt installed, Inno Setup 6, and `gh auth login`.

.PARAMETER Version
  Semantic version, for example 1.1.0 (no leading "v").

.PARAMETER Notes
  Markdown file with the release notes.

.PARAMETER DryRun
  Build and hash everything but do not create the release.

.EXAMPLE
  .\packaging\publish_release.ps1 -Version 1.1.0 -Notes notas-1.1.0.md
#>
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version,
    [Parameter(Mandatory = $true)][string]$Notes,
    [string]$Repo = 'DaniellRG/ClipForge',
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Invoke-Step([string]$Label, [scriptblock]$Block) {
    Write-Host "==> $Label" -ForegroundColor Cyan
    & $Block
    if ($LASTEXITCODE -ne 0) { throw "$Label failed (exit code $LASTEXITCODE)" }
}

if (-not (Test-Path -LiteralPath $Notes -PathType Leaf)) { throw "Notes file not found: $Notes" }
$NotesPath = (Resolve-Path -LiteralPath $Notes).Path
if (-not (Select-String -Path $NotesPath -Pattern '^\s{0,3}#{1,6}\s*(Corregido|Arreglado|Mejorado)\b' -Quiet)) {
    Write-Warning 'The notes have no "Corregido", "Arreglado" or "Mejorado" heading; the update window will show them ungrouped.'
}

$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw '.venv not found. Run install.bat first.' }

$Iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    $Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Iscc) { throw 'Inno Setup 6 not found. Install it with: winget install --id JRSoftware.InnoSetup -e' }

if (-not $DryRun) {
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw 'The GitHub CLI (gh) is required to publish.' }
    Invoke-Step 'gh auth status' { gh auth status }
    $WorkingTree = & git status --porcelain
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the Git working tree.' }
    if ($WorkingTree) { throw 'Commit all source and release-note changes before publishing.' }
    $HeadCommit = (& git rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Could not resolve HEAD.' }
    $TagName = "v$Version"
    $TagCommit = & git rev-parse --verify "$TagName^{commit}" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "Local tag $TagName is missing. Create and push it at the release commit first." }
    if ($TagCommit.Trim() -ne $HeadCommit) { throw "Tag $TagName does not point to HEAD; refusing to publish an installer from a different commit." }
    $RemoteUrl = "https://github.com/$Repo.git"
    $TagRef = "refs/tags/$TagName"
    $PeeledTagRef = $TagRef + '^{}'
    $RemoteTagLines = @(& git ls-remote --tags $RemoteUrl $TagRef $PeeledTagRef)
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect remote tag $TagName in $Repo." }
    $RemoteTagLine = $RemoteTagLines | Where-Object { ($_ -split '\s+', 2)[1] -eq $PeeledTagRef } | Select-Object -First 1
    if (-not $RemoteTagLine) { $RemoteTagLine = $RemoteTagLines | Where-Object { ($_ -split '\s+', 2)[1] -eq $TagRef } | Select-Object -First 1 }
    if (-not $RemoteTagLine) { throw "Remote tag $TagName is missing from $Repo; push it before publishing." }
    $RemoteTagCommit = ($RemoteTagLine -split '\s+', 2)[0]
    if ($RemoteTagCommit -ne $HeadCommit) { throw "Remote tag $TagName does not point to HEAD; refusing to publish an installer for a different commit." }
    # "release not found" on stderr is the expected answer here; Windows PowerShell 5.1 turns native stderr
    # into a terminating error under 'Stop', so relax it only for this probe and judge by the exit code.
    $Previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { gh release view $TagName --repo $Repo *> $null } finally { $ErrorActionPreference = $Previous }
    if ($LASTEXITCODE -eq 0) { throw "Release $TagName already exists in $Repo." }
}

$OriginalVersionFile = Get-Content -LiteralPath (Join-Path $Root 'backend\app\version.py') -Raw
try {
    # 1. version
    $VersionFile = Join-Path $Root 'backend\app\version.py'
    Set-Content -LiteralPath $VersionFile -Value "__version__ = `"$Version`"" -Encoding ascii
    Write-Host "==> version.py set to $Version"

    # 2. build
    Invoke-Step 'PyInstaller' { & $Python -m PyInstaller --noconfirm --clean (Join-Path $Root 'ClipForgeStudio.spec') }
    $Internal = Join-Path $Root 'dist\ClipForgeStudio\_internal'
    if (Test-Path (Join-Path $Internal 'av')) { throw 'PyAV (GPL FFmpeg libraries) ended up in the build.' }
    # GPL FFmpeg/x264/x265 libraries must not ship. cv2's opencv_videoio_ffmpeg*.dll is LGPL and allowed.
    $Gpl = Get-ChildItem -Path $Internal -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^(avcodec|x264|x265)' }
    if ($Gpl) { throw ('GPL media libraries ended up in the build: ' + (($Gpl | Select-Object -First 5 -ExpandProperty FullName) -join ', ')) }
    Invoke-Step 'Inno Setup' { & $Iscc "/DAppVersion=$Version" (Join-Path $Root 'packaging\windows\ClipForgeStudio.iss') }

    # 3. hash
    $Setup = Join-Path $Root 'release\ClipForgeStudio-Setup.exe'
    if (-not (Test-Path $Setup)) { throw "Setup not found: $Setup" }
    $Hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Setup).Hash.ToLower()
    $HashFile = "$Setup.sha256"
    Set-Content -LiteralPath $HashFile -Value "$Hash  ClipForgeStudio-Setup.exe" -Encoding ascii
    $SizeMB = [math]::Round((Get-Item $Setup).Length / 1MB, 1)
    Write-Host "==> setup $SizeMB MB, sha256 $Hash"

    # 4. publish
    if ($DryRun) {
        Write-Host '==> DryRun: nothing was published.' -ForegroundColor Yellow
        return
    }
    Invoke-Step 'gh release create' {
        gh release create $TagName $Setup $HashFile --repo $Repo --verify-tag --title "ClipForge Studio $Version" --notes-file $NotesPath
    }
    Write-Host "==> Published $TagName. The release commit and tag were already pushed to $Repo." -ForegroundColor Green
} finally {
    if ($DryRun) {
        # A dry run must leave the working tree as it found it.
        [System.IO.File]::WriteAllText((Join-Path $Root 'backend\app\version.py'), $OriginalVersionFile)
    }
}
