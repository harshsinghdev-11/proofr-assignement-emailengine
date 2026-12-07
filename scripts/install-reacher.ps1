# Install Reacher (check-if-email-exists) via WSL — no official Windows release binary.
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BashScript = Join-Path $PSScriptRoot "install-reacher.sh"

if (-not (Get-Command wsl -ErrorAction SilentlyContinue)) {
    Write-Host "WSL is required on Windows. Install Ubuntu, then re-run." -ForegroundColor Red
    exit 1
}

$ToolsDir = Join-Path $ProjectRoot "tools\reacher"
New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null
$driveLetter = $ProjectRoot.Substring(0, 1).ToLower()
$projectUnix = "/mnt/$driveLetter" + ($ProjectRoot.Substring(2) -replace '\\', '/')
$installUnix = "$projectUnix/tools/reacher"

Write-Host "Installing Reacher inside WSL -> $ToolsDir ..."
$driveLetter = $BashScript.Substring(0, 1).ToLower()
$rest = $BashScript.Substring(2) -replace '\\', '/'
$wslPath = "/mnt/$driveLetter$rest"
wsl bash -lc "export REACHER_INSTALL_DIR='$installUnix'; sed -i 's/\r$//' '$wslPath' 2>/dev/null; bash '$wslPath'"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Install failed (exit $LASTEXITCODE)" -ForegroundColor Red
    exit $LASTEXITCODE
}

$WrapperDir = Join-Path $ProjectRoot "bin"
New-Item -ItemType Directory -Force -Path $WrapperDir | Out-Null

$cmdPath = Join-Path $WrapperDir "check_if_email_exists.cmd"
@'
@echo off
setlocal
set EMAIL=%~1
if "%EMAIL%"=="" (
  echo Usage: check_if_email_exists.cmd email@domain.com
  exit /b 1
)
wsl __REACHER_BIN__ %EMAIL%
'@.Replace('__REACHER_BIN__', $installUnix + '/check_if_email_exists') | Set-Content -Path $cmdPath -Encoding ASCII

$ps1Path = Join-Path $WrapperDir "check_if_email_exists.ps1"
@'
param([Parameter(Mandatory)][string]$Email)
wsl __REACHER_BIN__ $Email
'@.Replace('__REACHER_BIN__', $installUnix + '/check_if_email_exists') | Set-Content -Path $ps1Path -Encoding UTF8

Write-Host ""
Write-Host "Reacher wrapper: $cmdPath" -ForegroundColor Green
Write-Host "Quick test:"
Write-Host "  & '$cmdPath' reacher.email@gmail.com"
Write-Host "  founder-finder https://stripe.com --no-search --verify --json"