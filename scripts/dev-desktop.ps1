# Runs the Munshi desktop app from this source folder, with its own shop server (Python running this folder), in one command:
#
#     .\scripts\dev-desktop.ps1            the full app: Today, Ask, Customers, Money, Stock, Records ... (your own shop server)
#     .\scripts\dev-desktop.ps1 -Fresh     first moves this computer's old shop folder aside (keeps it as hub-before-<time>), for a clean start
#
# Accounts live on the Munshi server, not here: log in or sign up in the app and the server decides. What stays on this computer is the shop's own
# POS data and tables, in %APPDATA%\pk.munshi.desktop\hub.
#
# For the developer only. A shop owner installs Munshi: the installer carries the shop server as a program of its own (scripts/build-hub.ps1).
param(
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

if (-not $Python) {
    $main = Split-Path -Parent (git -C $root rev-parse --path-format=absolute --git-common-dir)      # a git worktree uses the main checkout's .venv
    foreach ($candidate in @("$root\.venv\Scripts\python.exe", "$main\.venv\Scripts\python.exe")) {
        if (Test-Path $candidate) { $Python = (Resolve-Path $candidate).Path; break }
    }
}
if (-not $Python) { $Python = (Get-Command python -ErrorAction Stop).Source }
& $Python -c "import aiohttp, cryptography, sqlcipher3" 2>$null
if ($LASTEXITCODE -ne 0) { throw "$Python is missing packages the shop server needs (aiohttp, cryptography, sqlcipher3-wheels). Pass -Python <path to a Python that has them>." }
$settings = @{ python = $Python; agent_path = $root } | ConvertTo-Json
[IO.File]::WriteAllText($settingsFile, $settings, (New-Object Text.UTF8Encoding $false))
Write-Host "Shop server: Python $Python, source $root"

Set-Location (Join-Path $root "apps\desktop")
if (-not (Test-Path "node_modules")) { npm ci }
npx tauri dev --config src-tauri/tauri.dev.conf.json      # a development build runs Python, so it does not need the bundled shop server program
