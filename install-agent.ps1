# UniversaPOS AI Agent - one-line installer for Windows (PowerShell 5.1+)
#
#   irm <platform>/install/agent.ps1 | iex
#
# Asks for the username and password of your AI-only UniversaPOS account,
# downloads the agent into %USERPROFILE%\.universapos-agent, creates a private
# Python environment, saves the sign-in to %USERPROFILE%\.pos_agent\config.json
# and starts the agent on http://127.0.0.1:8765, where you connect your database.
#
# Re-run the same command any time to update. Nothing is ever written to the
# POS database: the agent only issues read-only SELECT queries.
$ErrorActionPreference = "Stop"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

$PlatformUrl = if ($env:UNIVERSAPOS_URL) { $env:UNIVERSAPOS_URL } else { "__PLATFORM_URL__" }
$Username    = $env:UNIVERSAPOS_USERNAME
$Password    = $env:UNIVERSAPOS_PASSWORD
$InstallDir  = if ($env:UNIVERSAPOS_AGENT_DIR) { $env:UNIVERSAPOS_AGENT_DIR } else { Join-Path $HOME ".universapos-agent" }
$AgentPort   = "8765"
$Files       = @("agent.py", "rag.py", "index.html", "requirements.txt", "run.sh", "run.bat", "README.md")

function Say($message)  { Write-Host $message }
function Step($message) { Write-Host ""; Write-Host $message }
function Fail($message) { Write-Host ("Error: " + $message) -ForegroundColor Red; throw $message }

function Test-Python($candidate) {
    if (-not $candidate) { return $false }
    if (-not (Get-Command $candidate -ErrorAction SilentlyContinue)) { return $false }
    try {
        $output = & $candidate -c "import sys; print('.'.join(map(str, sys.version_info[:2])))" 2>$null
        $version = [version]($output[0])
        return ($version -ge [version]"3.8")
    } catch { return $false }
}

Say "UniversaPOS AI Agent - installer"
Say "==============================="
Say ("Platform: " + $PlatformUrl)

if (-not $PlatformUrl -or $PlatformUrl -eq "__PLATFORM_URL__") {
    $PlatformUrl = Read-Host "UniversaPOS platform URL (e.g. http://127.0.0.1:8600)"
}
$PlatformUrl = $PlatformUrl.TrimEnd("/")
if ($PlatformUrl -notmatch '^https?://') { Fail "The platform URL must start with http:// or https://" }

if (-not $Username) { $Username = Read-Host "Username" }
if (-not $Password) {
    $secure = Read-Host "Password (typing is hidden)" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $Password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}
if (-not $Username -or -not $Password) { Fail "Username and password are required." }

# ---------- 1. Python 3.8+ ----------
Step "1. Looking for Python 3.8+ ..."
$PyCmd = $null
foreach ($candidate in @("python", "py", "python3")) {
    if (Test-Python $candidate) { $PyCmd = $candidate; break }
}
if (-not $PyCmd) {
    foreach ($root in @((Join-Path $env:LOCALAPPDATA "Programs\Python"), "C:\Python")) {
        if (-not (Test-Path $root)) { continue }
        $found = Get-ChildItem -Path $root -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found -and (Test-Python $found.FullName)) { $PyCmd = $found.FullName; break }
    }
}
if (-not $PyCmd -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    Say "   Not found - installing Python 3 with winget ..."
    try {
        & winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements | Out-Null
    } catch {}
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    foreach ($candidate in @("python", "py")) {
        if (Test-Python $candidate) { $PyCmd = $candidate; break }
    }
}
if (-not $PyCmd) {
    Say "   Downloading the Python installer from python.org ..."
    $installer = Join-Path $env:TEMP "universapos-python-3.12.exe"
    try {
        Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.12.9/python-3.12.9-amd64.exe" -OutFile $installer -UseBasicParsing
        & $installer /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 | Out-Null
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
        foreach ($candidate in @("python", "py")) {
            if (Test-Python $candidate) { $PyCmd = $candidate; break }
        }
    } catch {}
}
if (-not $PyCmd) {
    Fail "Python 3.8+ is required. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this again."
}
Say ("   Using " + $PyCmd)

# ---------- 2. sign in ----------
Step ("2. Signing in to UniversaPOS as " + $Username + " ...")
$loginBody = @{ username = $Username.Trim().ToLower(); password = $Password } | ConvertTo-Json
try {
    $login = Invoke-RestMethod -Uri ($PlatformUrl + "/api/agent/login") -Method Post -ContentType "application/json" -Body $loginBody -UseBasicParsing
} catch {
    $detail = $_.Exception.Message
    if ($_.ErrorDetails -and $_.ErrorDetails.Message) {
        try { $detail = ($_.ErrorDetails.Message | ConvertFrom-Json).detail } catch {}
    }
    Fail ("Sign-in failed: " + $detail)
}
$Token = $login.token
if (-not $Token) { Fail "Sign-in returned no token." }

# ---------- 3. download ----------
Step ("3. Downloading the agent into " + $InstallDir + " ...")
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
$Headers = @{ Authorization = "Bearer " + $Token }
foreach ($file in $Files) {
    Say ("   " + $file)
    $target = Join-Path $InstallDir $file
    try {
        Invoke-WebRequest -Uri ($PlatformUrl + "/api/agent/package/" + $file) -Headers $Headers -OutFile $target -UseBasicParsing
    } catch {
        Fail ("Could not download " + $file + " from " + $PlatformUrl + ": " + $_.Exception.Message)
    }
}

# ---------- 4. dependencies ----------
Step "4. Installing dependencies (first run: 2-5 minutes) ..."
$VenvDir = Join-Path $InstallDir "venv"
$VenvPy  = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    & $PyCmd -m venv $VenvDir
    if (-not (Test-Path $VenvPy)) { Fail "Could not create the Python environment (run this as a normal user, not as an administrator)." }
}
& $VenvPy -m pip install -q --upgrade pip | Out-Null
& $VenvPy -m pip install -q -r (Join-Path $InstallDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { Fail "Installing the agent dependencies failed." }

# ---------- 5. configuration ----------
Step "5. Saving your sign-in for the agent ..."
$ConfigDir  = Join-Path $HOME ".pos_agent"
$ConfigFile = Join-Path $ConfigDir "config.json"
New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
$SetupPy = Join-Path $env:TEMP "universapos-agent-setup.py"
$env:UA_CFG = $ConfigFile
$env:UA_PLATFORM = $PlatformUrl
$env:UA_TOKEN = $Token
$env:UA_USER = $Username
@'
import json, os

path = os.environ["UA_CFG"]
try:
    with open(path, encoding="utf-8-sig") as handle:
        data = json.load(handle)
except Exception:
    data = {}
data.update(platform_url=os.environ["UA_PLATFORM"],
           agent_token=os.environ["UA_TOKEN"],
           agent_username=os.environ["UA_USER"],
           ai_mode="platform")
temporary = path + ".tmp"
with open(temporary, "w", encoding="utf-8") as handle:
    json.dump(data, handle, indent=2)
os.chmod(temporary, 0o600)
os.replace(temporary, path)
'@ | Set-Content -Path $SetupPy -Encoding UTF8
& $VenvPy $SetupPy
$setupExit = $LASTEXITCODE
Remove-Item $SetupPy -Force -ErrorAction SilentlyContinue
if ($setupExit -ne 0) { Fail ("Could not save the sign-in to " + $ConfigFile) }

# ---------- 6. start ----------
Step "6. Starting the agent ..."
$old = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and $_.CommandLine.Contains($InstallDir) -and $_.CommandLine.Contains("agent.py") }
foreach ($process in $old) { Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 500
$env:AGENT_PORT = $AgentPort
Start-Process -FilePath $VenvPy -ArgumentList "agent.py" -WorkingDirectory $InstallDir -WindowStyle Hidden

$AgentUrl = "http://127.0.0.1:" + $AgentPort
$WantedDir = $InstallDir.TrimEnd("\")
$Ready = $false
for ($i = 1; $i -le 30; $i++) {
    Start-Sleep -Seconds 1
    try {
        $statusMess = Invoke-RestMethod -Uri ($AgentUrl + "/api/status") -TimeoutSec 3 -UseBasicParsing
        # The answer must come from the copy we just installed here, not from an
        # older agent still holding port 8765.
        if (([string]$statusMess.install_dir).TrimEnd("\") -ieq $WantedDir) {
            $Ready = $true
            break
        }
    } catch {}
}
if (-not $Ready) { Fail ("The agent did not answer on " + $AgentUrl + ". Is port " + $AgentPort + " already in use?") }
Start-Process $AgentUrl

Write-Host ""
Write-Host "==========================================================="
Write-Host (" Installed and signed in as " + $Username)
Write-Host (" Agent:   " + $AgentUrl)
Write-Host (" Files:   " + $InstallDir)
Write-Host (" Sign-in: " + $ConfigFile + " (stays here)")
Write-Host (" Log:     " + (Join-Path $InstallDir "agent.log"))
Write-Host "==========================================================="
Write-Host ("Next: open " + $AgentUrl + ", connect your POS database (read-only)")
Write-Host "      and tick only the tables the assistant may read."
Write-Host "Update later: run this same installer command again."
