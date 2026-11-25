# POS Data Assistant Auto-Installer for Windows (PowerShell)
$ErrorActionPreference = "Stop"

Write-Host "==========================================" -ForegroundColor Cyan

function Start-Step($message) {
    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] $message" -ForegroundColor Yellow
    return [System.Diagnostics.Stopwatch]::StartNew()
}

function Complete-Step($watch, $message) {
    $watch.Stop()
    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] $message (took $([math]::Round($watch.Elapsed.TotalSeconds, 1)) seconds)" -ForegroundColor Green
}
Write-Host "   POS Data Assistant: Auto-Installer    " -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan

# EDIT THIS before sharing with anyone:
$ServerUrl = $env:SERVER_URL
if (-not $ServerUrl) {
    Write-Host "ERROR: Set SERVER_URL to your central server address." -ForegroundColor Red
    Write-Host "Usage: `$env:SERVER_URL='https://your-ngrok-url.ngrok-free.dev'; irm https://... | iex" -ForegroundColor Yellow
    exit 1
}

$InstallDir = Join-Path $HOME ".pos_agent_app"
if (-not (Test-Path $InstallDir)) { New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null }
Set-Location $InstallDir
$NgrokHeaders = @{ "ngrok-skip-browser-warning" = "true" }

# 1. Download agent files
$step = Start-Step "1. Downloading POS Agent components..."
$files = @("agent.py", "rag.py", "index.html", "requirements.txt")
foreach ($f in $files) {
    Write-Host "   Downloading $f..." -ForegroundColor DarkGray
    Invoke-WebRequest -Uri "$ServerUrl/download/$f" -OutFile (Join-Path $InstallDir $f) -Headers $NgrokHeaders -UseBasicParsing
}
Complete-Step $step "   Agent components downloaded"

# 2. Write config so agent knows its central server
$step = Start-Step "2. Writing configuration..."
$ConfigDir = Join-Path $HOME ".pos_agent"
if (-not (Test-Path $ConfigDir)) { New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null }
$AgentToken = "store-$($env:COMPUTERNAME.ToLower())"
$Config = @{ main_server_url = $ServerUrl; agent_token = $AgentToken } | ConvertTo-Json
$Config | Out-File -FilePath (Join-Path $ConfigDir "config.json") -Encoding utf8
Write-Host "   Agent token: $AgentToken" -ForegroundColor DarkGray
Complete-Step $step "   Configuration written"

# 3. Ensure a working Python 3 — if nothing is found, install it
$step = Start-Step "3. Ensuring Python 3..."
function Use-Python($cmd) {
    if (-not $cmd) { return $null }
    try {
        $v = (& $cmd -c "import sys; print('.'.join(map(str, sys.version_info[:2])))" 2>$null)
        if ($v -match '^\d+\.\d+') { return $cmd }
    } catch {}
    return $null
}
$pyCmd = Use-Python "python"
if (-not $pyCmd) { $pyCmd = Use-Python "py" }
if (-not $pyCmd) {
    foreach ($p in "$env:LOCALAPPDATA\Programs\Python\*\python.exe", "C:\Python\*\python.exe") {
        $hit = Get-ChildItem -Path $p -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName -First 1
        if ($hit) { $pyCmd = $hit; break }
    }
}
if (-not $pyCmd) {
    Write-Host "   Python not found — installing it now..." -ForegroundColor Yellow
    $installed = $false
    try {
        winget install Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements | Out-Null
        $installed = $LASTEXITCODE -eq 0
    } catch {}
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
    $pyCmd = Use-Python "python"
    if (-not $pyCmd) { $pyCmd = Use-Python "py" }
}
if (-not $pyCmd) {
    Write-Host "   winget failed or unavailable — downloading python.org installer..." -ForegroundColor Yellow
    $installer = Join-Path $env:TEMP "python-312-installer.exe"
    try {
        Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.12.9/python-3.12.9-amd64.exe" -OutFile $installer -UseBasicParsing
        & $installer /quiet InstallAllUsers=1 PrependPath=1 | Out-Null
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
        $pyCmd = Use-Python "python"
        if (-not $pyCmd) { $pyCmd = Use-Python "py" }
    } catch {}
}
if (-not $pyCmd) {
    Write-Host "ERROR: Could not install Python. Install it manually from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')." -ForegroundColor Red
    exit 1
}
Write-Host "   Using: $pyCmd" -ForegroundColor DarkGray
Complete-Step $step "   Python is ready"

Write-Host "4. Setting up Python dependencies..." -ForegroundColor Yellow
if (Test-Path "$InstallDir\venv\Scripts\python.exe") {
    Write-Host "   Existing virtual environment found; reusing it." -ForegroundColor DarkGray
}
else {
    $step = Start-Step "   Creating Python virtual environment..."
    & $pyCmd -m venv "$InstallDir\venv"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: Python could not create the virtual environment." -ForegroundColor Red
        exit 1
    }
    Complete-Step $step "   Virtual environment created"
}
$py = Join-Path $InstallDir "venv\Scripts\python.exe"
$pip = Join-Path $InstallDir "venv\Scripts\pip.exe"
if (-not (Test-Path $py)) {
    Write-Host "ERROR: venv creation failed. Check agent.log for details." -ForegroundColor Red
    exit 1
}
Write-Host "   Upgrading pip (internet download may take a few minutes)..." -ForegroundColor DarkGray
$step = Start-Step "   Installing/upgrading pip..."
& $py -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Could not upgrade pip." -ForegroundColor Red
    exit 1
}
Complete-Step $step "   pip is ready"
Write-Host "   Installing packages from requirements.txt (this may take several minutes)..." -ForegroundColor DarkGray
$step = Start-Step "   Installing project requirements..."
& $py -m pip install -r (Join-Path $InstallDir "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: One or more project requirements failed to install." -ForegroundColor Red
    exit 1
}
Complete-Step $step "   Project requirements installed"

# 3b. Pre-download the ONNX embedding model (~90MB) so indexing isn't a surprise
Write-Host "3b. Downloading local embedding model (one-time, ~90MB)..." -ForegroundColor Yellow
$step = Start-Step "   Preparing embedding model..."
& $py -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/all-MiniLM-L6-v2'); print('Model ready')"
if ($LASTEXITCODE -ne 0) { Write-Host "ERROR: Embedding model setup failed." -ForegroundColor Red; exit 1 }
Complete-Step $step "   Embedding model ready"

# 4. Kill old agent instance and start fresh
Write-Host "5. Starting POS Agent..." -ForegroundColor Green
Get-Process -Name "python" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*agent.py*" } | Stop-Process -Force -ErrorAction SilentlyContinue

$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $py
$psi.Arguments = "agent.py"
$psi.WorkingDirectory = $InstallDir
$psi.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
$psi.UseShellExecute = $false
$psi.EnvironmentVariables["MAIN_SERVER_URL"] = $ServerUrl
$psi.EnvironmentVariables["AGENT_TOKEN"] = $AgentToken
$proc = [System.Diagnostics.Process]::Start($psi)
Write-Host "   Agent started (PID $($proc.Id))" -ForegroundColor DarkGray

# 5. Wait for agent to be ready
Write-Host "6. Waiting for agent to be ready..." -ForegroundColor Yellow
$ready = $false
for ($i = 1; $i -le 20; $i++) {
    Start-Sleep -Seconds 1
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/status" -ErrorAction Stop
        Write-Host "   Agent is up!" -ForegroundColor Green
        $ready = $true
        break
    } catch { Write-Host "   Waiting... ($i/20)" -ForegroundColor DarkGray }
}

if (-not $ready) { Write-Host "Agent didn't start in time. Check agent.log" -ForegroundColor Red; exit 1 }

# 6. Auto-trigger connect (scan for POS DB)
Write-Host "7. Auto-scanning for your POS database..." -ForegroundColor Yellow
try {
    Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/connect" -Method POST `
        -ContentType "application/json" -Body '{}' -ErrorAction SilentlyContinue | Out-Null
} catch {}

# 7. Wait for scan to find tables and auto-index
# Note: first run also downloads the ONNX embedding model (~90MB from HuggingFace),
# so allow up to 5 minutes for the whole indexing process.
Write-Host "8. Auto-indexing your database (first run downloads a model, may take a few minutes)..." -ForegroundColor Yellow
Start-Sleep -Seconds 5
$indexed = $false
for ($i = 1; $i -le 150; $i++) {
    try {
        $s = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/status" -ErrorAction Stop
        if ($s.ready) { Write-Host "   Ready!" -ForegroundColor Green; $indexed = $true; break }
        if ($s.need_tables) {
            Write-Host "   Database found! Auto-selecting safe tables..." -ForegroundColor Green
            $bad = [regex]"log|audit|session|user|password|token|migration|sqlite_"
            $tables = $s.tables | Where-Object { -not $bad.IsMatch($_.name) } | Select-Object -ExpandProperty name
            if ($tables.Count -gt 0) {
                $body = @{ tables = $tables } | ConvertTo-Json
                try {
                    Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/index" -Method POST `
                        -ContentType "application/json" -Body $body -ErrorAction SilentlyContinue | Out-Null
                    Write-Host "   Building knowledge index for: $($tables -join ', ')" -ForegroundColor DarkGray
                } catch {}
            }
        }
        if ($s.error) { Write-Host "   Error: $($s.error)" -ForegroundColor Red; break }
    } catch {}
    Start-Sleep -Seconds 2
}

# 8. Open browser
Write-Host "9. Opening POS Assistant in browser..." -ForegroundColor Cyan
Start-Process "http://127.0.0.1:8765?autoconnect=1"

Write-Host ""
Write-Host "==========================================" -ForegroundColor Green
Write-Host " POS Assistant is running!" -ForegroundColor Green
Write-Host " Open: http://127.0.0.1:8765" -ForegroundColor Green
Write-Host " Logs: $InstallDir\agent.log" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Green
