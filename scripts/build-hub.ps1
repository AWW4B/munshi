# Builds the shop server (python -m munshi_cloud.hub) into one Windows program, so a shop computer needs no Python.
# `npx tauri build` runs it first (beforeBuildCommand in apps/desktop/src-tauri/tauri.conf.json); the installer then carries it
# next to Munshi.exe as munshi-hub.exe.
#
#     .\scripts\build-hub.ps1 [-Python <python.exe that has PyInstaller and the shop server's packages>]
#
# Writes apps\desktop\src-tauri\binaries\munshi-hub-x86_64-pc-windows-msvc.exe (the file name Tauri expects for a bundled program).
param([string]$Python = "")

# Not "Stop": Python and PyInstaller report progress on standard error, which Windows PowerShell would turn into errors. Exit codes are checked.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    $candidates = @("$root\.venv\Scripts\python.exe")
    $common = git -C $root rev-parse --path-format=absolute --git-common-dir 2>$null       # a git worktree has no .venv: use the main checkout's
    if ($common) { $candidates += Join-Path (Split-Path -Parent $common) ".venv\Scripts\python.exe" }
    $Python = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Python) { $Python = (Get-Command python -ErrorAction Stop).Source }
}
& $Python -c "import PyInstaller, aiohttp, cryptography, sqlcipher3, tzdata, PIL" 2>$null
if ($LASTEXITCODE -ne 0) { throw "$Python is missing PyInstaller or a package the shop server needs. Run: & '$Python' -m pip install pyinstaller aiohttp cryptography sqlcipher3-wheels tzdata pillow" }

$work = Join-Path $root "build\munshi-hub"
$pkg = Join-Path $root "cloud\munshi_cloud"
# Left out: fastembed (the POS agent's optional ONNX embedder; without it the agent uses its built-in hashing embedder, as in
# development), the PostgreSQL, Redis, AWS and Oracle drivers, which only the cloud server uses, and pydantic, which yarl only
# looks for when it happens to be installed.
& $Python -m PyInstaller --noconfirm --clean --onefile --name munshi-hub --distpath "$work\dist" --workpath "$work\work" --specpath $work `
    --paths "$root\cloud" --paths "$root\protocol" --paths "$root\agent" `
    --add-data "$pkg\static;munshi_cloud\static" --add-data "$pkg\sql;munshi_cloud\sql" `
    --add-data "$pkg\prompts\*.txt;munshi_cloud\prompts" --add-data "$pkg\evals\*.jsonl;munshi_cloud\evals" `
    --exclude-module fastembed --exclude-module psycopg --exclude-module redis --exclude-module boto3 --exclude-module oracledb `
    --exclude-module pydantic --exclude-module pydantic_core --exclude-module dotenv --exclude-module tkinter --exclude-module PIL.ImageTk `
    --hidden-import munshi_cloud.ocr.reader --hidden-import munshi_cloud.ocr.vision --hidden-import munshi_cloud.ocr.edits `
    "$pkg\hub\__main__.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller could not build the shop server." }

$bin = Join-Path $root "apps\desktop\src-tauri\binaries"
New-Item -ItemType Directory -Force $bin -ErrorAction Stop | Out-Null
Copy-Item "$work\dist\munshi-hub.exe" (Join-Path $bin "munshi-hub-x86_64-pc-windows-msvc.exe") -Force -ErrorAction Stop
Write-Host "Shop server built: $bin\munshi-hub-x86_64-pc-windows-msvc.exe"

# ---- the khata reader (Tesseract), bundled next to the app as a resource
$tess = if ($Tesseract) { $Tesseract } elseif ($env:MUNSHI_TESSERACT_SRC) { $env:MUNSHI_TESSERACT_SRC } else { "X:\IDES\tesseract" }
$dest = Join-Path $bin "tesseract"
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
New-Item -ItemType Directory -Force (Join-Path $dest "tessdata") -ErrorAction Stop | Out-Null
if (Test-Path (Join-Path $tess "tesseract.exe")) {
    Copy-Item (Join-Path $tess "tesseract.exe") $dest -ErrorAction Stop
    Copy-Item (Join-Path $tess "*.dll") $dest -ErrorAction Stop
    foreach ($model in "urd", "eng", "osd") {
        $file = Join-Path $tess "tessdata\$model.traineddata"
        if (-not (Test-Path $file)) { throw "The Tesseract model $model.traineddata is missing from ${tess}\tessdata." }
        Copy-Item $file (Join-Path $dest "tessdata") -ErrorAction Stop
    }
    foreach ($note in "doc\LICENSE", "doc\AUTHORS") { $f = Join-Path $tess $note; if (Test-Path $f) { Copy-Item $f $dest } }
    $mb = [math]::Round(((Get-ChildItem $dest -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB)
    Write-Host "Khata reader bundled: $dest ($mb MB)"
} else {
    Set-Content (Join-Path $dest "README.txt") "Tesseract was not found when this was built, so Khata scan has no reader in this installer." -Encoding ascii
    Write-Warning "Tesseract not found in ${tess}: the installer will have no Khata reader. Install the UB Mannheim build with the Urdu model there, or pass -Tesseract."
}
