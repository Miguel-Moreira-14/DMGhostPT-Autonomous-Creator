param(
    [string]$Video = "E:\Projectos\DMGhostClipper-QwenPoC\experiments\qwen3vl\input\teste.mp4",
    [string]$OutputDirectory = "E:\Projectos\DMGhostClipper-QwenPoC\experiments\DMGHOST_VERTICAL_FULL_TEST",
    [switch]$Resume
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root

$CurrentBranch = (& git branch --show-current).Trim()
if ($LASTEXITCODE -ne 0) { throw "Could not read the current Git branch." }
if ($CurrentBranch -ne "experiment/qwen3vl-poc") {
    throw "Wrong branch: $CurrentBranch. Switch to experiment/qwen3vl-poc first."
}

Write-Host ""
Write-Host "===== UPDATE EXPERIMENTAL BRANCH =====" -ForegroundColor Cyan
& git pull --ff-only origin experiment/qwen3vl-poc
if ($LASTEXITCODE -ne 0) { throw "Git pull failed. Analysis was not started." }

$Py = Join-Path $Root "experiments\qwen3vl\.venv\Scripts\python.exe"
$Video = [IO.Path]::GetFullPath($Video)
$OutputDirectory = [IO.Path]::GetFullPath($OutputDirectory)

if (-not (Test-Path -LiteralPath $Py -PathType Leaf)) {
    throw "Project Python environment not found: $Py"
}
if (-not (Test-Path -LiteralPath $Video -PathType Leaf)) {
    throw "Source video not found: $Video"
}

$ExpectedHash = "B902A3A150D1B60D8C6D79E12D5E205A72FB03A656182B6BFFBDA38D40C0EC7D"
$ActualHash = (Get-FileHash -LiteralPath $Video -Algorithm SHA256).Hash
if ($ActualHash -ne $ExpectedHash) {
    throw "Video SHA256 does not match the previously validated file. Got: $ActualHash"
}

$FFmpegBin = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages\Gyan.FFmpeg.Shared_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build-shared\bin"
$FFprobe = Join-Path $FFmpegBin "ffprobe.exe"
if (-not (Test-Path -LiteralPath $FFprobe -PathType Leaf)) {
    throw "FFprobe 9.1 not found: $FFprobe"
}

$ProbeJson = & $FFprobe -v error -select_streams v:0 -show_entries stream=width,height -of json $Video
if ($LASTEXITCODE -ne 0) { throw "FFprobe could not inspect the video." }
$Probe = $ProbeJson | ConvertFrom-Json
$VideoStream = $Probe.streams | Select-Object -First 1
if ($VideoStream.width -ne 1080 -or $VideoStream.height -ne 1920) {
    throw "Expected a 1080x1920 vertical video, got $($VideoStream.width)x$($VideoStream.height)."
}

if (Test-Path -LiteralPath $OutputDirectory) {
    if (-not $Resume) {
        throw "Output folder already exists: $OutputDirectory. Use -Resume to continue."
    }
    if (-not (Test-Path -LiteralPath (Join-Path $OutputDirectory "hud-scan"))) {
        throw "Output folder exists but has no hud-scan directory. Refusing to resume."
    }
} else {
    if ($Resume) { throw "No existing analysis to resume at: $OutputDirectory" }
}

$PreviousOutput = $env:DMGHOST_QWEN_OUT
$env:DMGHOST_QWEN_OUT = $OutputDirectory

try {
    Write-Host ""
    Write-Host "===== UNIT TESTS =====" -ForegroundColor Cyan
    & $Py -m unittest discover -s ".\experiments\qwen3vl" -p "test_*.py" -v
    if ($LASTEXITCODE -ne 0) { throw "Unit tests failed. Full scan was not started." }

    Write-Host ""
    Write-Host "===== LOCAL QWEN PREFLIGHT =====" -ForegroundColor Cyan
    & $Py ".\experiments\qwen3vl\review_vertical_candidates.py" --check-model
    if ($LASTEXITCODE -ne 0) { throw "Local Qwen preflight failed. Full scan was not started." }

    if (-not (Test-Path -LiteralPath $OutputDirectory)) {
        New-Item -ItemType Directory -Path $OutputDirectory | Out-Null
    }

    Write-Host ""
    Write-Host "===== FULL HUD SCAN AT 4 FPS =====" -ForegroundColor Cyan
    $ScanArgs = @(
        ".\experiments\qwen3vl\warzone_hud_scan.py",
        "--video", $Video,
        "--fps", "4",
        "--profile", "vertical_banner"
    )
    if ($Resume) { $ScanArgs += "--resume" }
    & $Py @ScanArgs
    if ($LASTEXITCODE -ne 0) {
        throw "HUD scan failed. Check source.json. Resume only if extraction_complete is true; otherwise preserve the partial folder and use a new OutputDirectory."
    }

    $Scan = Join-Path $OutputDirectory "hud-scan"

    Write-Host ""
    Write-Host "===== GROUP VISUAL CANDIDATES =====" -ForegroundColor Cyan
    & $Py ".\experiments\qwen3vl\vertical_hud_candidates.py" --scan-dir $Scan
    if ($LASTEXITCODE -ne 0) { throw "Visual candidate filtering failed." }

    Write-Host ""
    Write-Host "===== REVIEW CANDIDATES WITH LOCAL QWEN =====" -ForegroundColor Cyan
    $ReviewArgs = @(
        ".\experiments\qwen3vl\review_vertical_candidates.py",
        "--scan-dir", $Scan,
        "--source-offset-seconds", "0"
    )
    if ($Resume -or (Test-Path (Join-Path $Scan "qwen-candidate-review.json"))) {
        $ReviewArgs += "--resume"
    }
    & $Py @ReviewArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Qwen review failed. Previous valid inferences were saved; run again with -Resume."
    }

    Write-Host ""
    Write-Host "===== FINAL SEMANTIC CLASSIFICATION =====" -ForegroundColor Cyan
    $SemanticReport = Join-Path $Scan "vertical-semantic-report.json"
    if (-not (Test-Path -LiteralPath $SemanticReport)) {
        & $Py ".\experiments\qwen3vl\vertical_hud_semantics.py" --scan-dir $Scan --source-offset-seconds 0
        if ($LASTEXITCODE -ne 0) { throw "Semantic classification failed." }
    } else {
        Write-Host "Semantic report already exists and will not be overwritten: $SemanticReport"
    }

    Write-Host ""
    Write-Host "===== FULL TEST SUMMARY =====" -ForegroundColor Green
    $ScanSummaryPath = Join-Path -Path $Scan -ChildPath "summary.json"
    $QwenSummaryPath = Join-Path -Path $Scan -ChildPath "qwen-candidate-review-summary.json"
    Get-Content -LiteralPath $ScanSummaryPath -Raw
    Get-Content -LiteralPath $QwenSummaryPath -Raw
    $Semantic = Get-Content -LiteralPath $SemanticReport -Raw | ConvertFrom-Json
    $Semantic | Select-Object source_offset_seconds, frames_reviewed, candidate_groups, group_classification_counts | Format-List
    $Semantic.groups |
        Select-Object group_id, first_seen_source_seconds, last_seen_source_seconds, classification, reviewed_frame_count |
        Format-Table -AutoSize

    Write-Host ""
    Write-Host "Results saved to: $Scan" -ForegroundColor Green
}
finally {
    if ($null -eq $PreviousOutput) {
        Remove-Item Env:\DMGHOST_QWEN_OUT -ErrorAction SilentlyContinue
    } else {
        $env:DMGHOST_QWEN_OUT = $PreviousOutput
    }
}
