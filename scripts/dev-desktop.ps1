# Runs the Munshi desktop app from this source folder, with its own shop server, in one command:
#
#     .\scripts\dev-desktop.ps1            the full app: Day Book, Ask, Customers, Stock, Reports, Records ... (your own shop server)
#     .\scripts\dev-desktop.ps1 -Cloud     the cloud account page only (the live service)
#
#     .\scripts\dev-desktop.ps1 -Fresh     first moves this computer's old shop folder aside (keeps it as hub-before-<time>), for a clean start
#
# Accounts live on the Munshi server, not here: log in or sign up in the app and the server decides. What stays on this computer is the shop's own
# POS data and tables, in %APPDATA%\pk.munshi.desktop\hub.
#
# For the developer only. A shop owner never runs this: once the installer carries the shop server inside it, installing is all that is needed.
param(
    [switch]$Cloud,
    [switch]$Fresh,
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$settingsDir = Join-Path $env:APPDATA "pk.munshi.desktop"
$settingsFile = Join-Path $settingsDir "settings.json"
New-Item -ItemType Directory -Force $settingsDir | Out-Null

if ($Fresh -and (Test-Path (Join-Path $settingsDir "hub"))) {
    $aside = "hub-before-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    Rename-Item (Join-Path $settingsDir "hub") $aside
    Write-Host "Moved the old shop folder to $settingsDir\$aside"
}

if ($Cloud) {
    if (Test-Path $settingsFile) { Remove-Item $settingsFile }
    Write-Host "Cloud mode: the app opens the live service."
} else {
    if (-not $Python) {
        foreach ($candidate in @("$root\.venv\Scripts\python.exe", "$root\..\..\munshi\.venv\Scripts\python.exe", "$root\..\munshi\.venv\Scripts\python.exe")) {
            if (Test-Path $candidate) { $Python = (Resolve-Path $candidate).Path; break }
        }
    }
    if (-not $Python) { $Python = (Get-Command python -ErrorAction Stop).Source }
    & $Python -c "import aiohttp, cryptography, sqlalchemy" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "$Python is missing packages the shop server needs (aiohttp, cryptography, sqlalchemy). Pass -Python <path to a Python that has them>." }
    $settings = @{ mode = "server"; cloud_url = ""; python = $Python; agent_path = $root } | ConvertTo-Json
    [IO.File]::WriteAllText($settingsFile, $settings, (New-Object Text.UTF8Encoding $false))
    Write-Host "Shop-server mode: Python $Python, source $root"
}

Set-Location (Join-Path $root "apps\desktop")
if (-not (Test-Path "node_modules")) { npm ci }
npx tauri dev
