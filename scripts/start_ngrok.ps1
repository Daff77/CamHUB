<#
.SYNOPSIS
  CamHUB Ngrok Tunnel Launcher
.DESCRIPTION
  Launches an Ngrok public HTTPS tunnel to CamHUB on the configured loopback port.
  All camera feeds, snapshots, and telemetry are routed through CamHUB's
  built-in reverse proxy (/proxy/stream/<camera_id>), allowing full remote
  monitoring over a single HTTPS URL without Mixed Content errors.
#>

[CmdletBinding()]
param(
  [int]$Port = 3000,
  [string]$Authtoken = "",
  [int]$ReadinessTimeoutSeconds = 12,
  [switch]$NonInteractive = $false
)

$ErrorActionPreference = "Stop"

if ($Port -lt 1 -or $Port -gt 65535) {
  Write-Host "[ERROR] Invalid -Port '$Port'. Must be between 1 and 65535." -ForegroundColor Red
  exit 2
}
if ($ReadinessTimeoutSeconds -lt 1 -or $ReadinessTimeoutSeconds -gt 300) {
  Write-Host "[ERROR] Invalid -ReadinessTimeoutSeconds '$ReadinessTimeoutSeconds'. Must be between 1 and 300." -ForegroundColor Red
  exit 2
}
$isNonInteractive = $NonInteractive -or ($env:CAMHUB_NONINTERACTIVE -eq "1")

$projectRoot = Split-Path $PSScriptRoot -Parent
if (-not (Test-Path (Join-Path $projectRoot "server.py"))) {
  $projectRoot = $PSScriptRoot
}

Write-Host ""
Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "            CamHUB Ngrok Tunnel Launcher          " -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Check if ngrok is installed
$ngrokCmd = Get-Command ngrok -ErrorAction SilentlyContinue
if (-not $ngrokCmd) {
  Write-Host "[ERROR] 'ngrok' is not installed or not in your system PATH." -ForegroundColor Red
  Write-Host "To install ngrok on Windows:" -ForegroundColor Yellow
  Write-Host "  winget install ngrok" -ForegroundColor White
  Write-Host "  or download from: https://ngrok.com/download" -ForegroundColor White
  Write-Host ""
  if (-not $isNonInteractive) {
    Read-Host "Press Enter to exit..."
  }
  exit 1
}

function Test-CamHubServerReady {
  param([int]$TargetPort)
  try {
    $req = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:$TargetPort/api/auth/session")
    $req.Method = "GET"
    $req.Timeout = 500
    $req.ReadWriteTimeout = 500
    $req.AllowAutoRedirect = $false
    $resp = $req.GetResponse()
    try {
      if ([int]$resp.StatusCode -ne 200) {
        return $false
      }
      $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
      try {
        $body = $reader.ReadToEnd()
        return ($body -match '"authenticated"\s*:') -and ($body -match '"setupRequired"\s*:')
      } finally {
        $reader.Dispose()
      }
    } finally {
      $resp.Dispose()
    }
  } catch {
    return $false
  }
}

# 2. Check / launch CamHUB server on 127.0.0.1:$Port with readiness poll + crash detection
if (-not (Test-CamHubServerReady -TargetPort $Port)) {
  Write-Host "[INFO] CamHUB server is not detected on 127.0.0.1:$Port." -ForegroundColor Yellow
  Write-Host "[INFO] Starting CamHUB host server in background..." -ForegroundColor Gray
  $pyArgs = @("-u", "server.py", "--port", "$Port")
  $pyCmd = Get-Command python -ErrorAction SilentlyContinue
  $pyExe = if ($pyCmd) { $pyCmd.Source } else { "python" }
  $pyProc = Start-Process -FilePath $pyExe -ArgumentList $pyArgs -WorkingDirectory $projectRoot -WindowStyle Minimized -PassThru
  $deadline = (Get-Date).AddSeconds($ReadinessTimeoutSeconds)
  $ready = $false
  while ((Get-Date) -lt $deadline) {
    if ($pyProc.HasExited) {
      Write-Host "[ERROR] CamHUB server exited prematurely with code $($pyProc.ExitCode)." -ForegroundColor Red
      exit 1
    }
    if (Test-CamHubServerReady -TargetPort $Port) {
      $ready = $true
      break
    }
    Start-Sleep -Milliseconds 250
  }
  if (-not $ready) {
    if (-not $pyProc.HasExited) {
      Stop-Process -Id $pyProc.Id -Force -ErrorAction SilentlyContinue
    }
    Write-Host "[ERROR] Timed out waiting for CamHUB server on 127.0.0.1:$Port." -ForegroundColor Red
    exit 1
  }
}

Write-Host "[OK] CamHUB server is active on http://127.0.0.1:$Port" -ForegroundColor Green
Write-Host ""
Write-Host "--------------------------------------------------" -ForegroundColor DarkGray
Write-Host " [1] Single HTTPS URL covers Dashboard + All Feeds" -ForegroundColor Green
Write-Host " [2] Built-in Reverse Proxy (/proxy/stream/<id>)  " -ForegroundColor Green
Write-Host " [3] No Mixed Content errors on mobile or desktop " -ForegroundColor Green
Write-Host "--------------------------------------------------" -ForegroundColor DarkGray
Write-Host ""
Write-Host "Starting Ngrok tunnel..." -ForegroundColor Cyan
Write-Host "Press Ctrl + C anytime in this window to stop." -ForegroundColor DarkGray
Write-Host ""

# 3. Scope transient authtoken cleanly via NGROK_AUTHTOKEN (default ngrok user config still applies)
$hadPrevToken = Test-Path Env:NGROK_AUTHTOKEN
$prevToken = if ($hadPrevToken) { $env:NGROK_AUTHTOKEN } else { $null }
$exitCode = 0
try {
  if ($Authtoken) {
    $env:NGROK_AUTHTOKEN = $Authtoken
  }
  $ErrorActionPreference = "Continue"
  & ngrok http "http://127.0.0.1:$Port" --host-header=rewrite --inspect=false
  $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
} finally {
  if ($hadPrevToken) {
    $env:NGROK_AUTHTOKEN = $prevToken
  } elseif (Test-Path Env:NGROK_AUTHTOKEN) {
    Remove-Item Env:NGROK_AUTHTOKEN -ErrorAction SilentlyContinue
  }
}

exit $exitCode
