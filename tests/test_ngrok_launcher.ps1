$ErrorActionPreference = "Stop"

$repoRoot = Split-Path $PSScriptRoot -Parent
$launcherPs1 = Join-Path $repoRoot "scripts\start_ngrok.ps1"
$rootBat = Join-Path $repoRoot "start_ngrok.bat"
$ngrokConfig = Join-Path $repoRoot "config\ngrok.yml"

$failures = 0

function Assert-True {
    param([bool]$Cond, [string]$Message)
    if (-not $Cond) {
        Write-Host "[FAIL] $Message" -ForegroundColor Red
        $script:failures++
    } else {
        Write-Host "[PASS] $Message" -ForegroundColor Green
    }
}

function Get-FreeTcpPort {
    $l = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $l.Start()
    $p = $l.LocalEndpoint.Port
    $l.Stop()
    return $p
}

# 1. Invalid ports reject cleanly with non-zero exit code
foreach ($badPort in @(0, -1, 65536)) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $badPort -NonInteractive *> $null
    Assert-True ($LASTEXITCODE -ne 0) "Invalid -Port $badPort exits non-zero (got $LASTEXITCODE)"
}

# 2. Valid config/ngrok.yml passes ngrok config check and lacks invalid authtoken_from_env
$ymlText = Get-Content -Raw -Path $ngrokConfig
Assert-True (-not ($ymlText -match "authtoken_from_env")) "config/ngrok.yml omits authtoken_from_env"
$ngrokExe = Get-Command ngrok -ErrorAction SilentlyContinue
if ($ngrokExe) {
    & ngrok config check --config $ngrokConfig *> $null
    Assert-True ($LASTEXITCODE -eq 0) "ngrok config check passes for config/ngrok.yml"
}

$tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("camhub_ngrok_test_" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null
try {
    $argLog = Join-Path $tmpDir "ngrok_args.txt"
    $envLog = Join-Path $tmpDir "ngrok_token.txt"
    $pyArgLog = Join-Path $tmpDir "python_args.txt"
    $ngrokExitFile = Join-Path $tmpDir "ngrok_exit.txt"
    "0" | Set-Content -Path $ngrokExitFile -Encoding ASCII

    $shimNgrok = Join-Path $tmpDir "ngrok.cmd"
    @"
@echo off
echo %* > "$argLog"
echo %NGROK_AUTHTOKEN% > "$envLog"
set /p NGROK_EC=<"$ngrokExitFile"
exit /b %NGROK_EC%
"@ | Set-Content -Path $shimNgrok -Encoding ASCII

    $nodeExe = (Get-Command node -ErrorAction Stop).Source

    # 3. Existing CamHUB-like HTTP server on /api/auth/session: token override/restore + native exit code
    $httpServerJs = Join-Path $tmpDir "existing_camhub.js"
    @'
const http = require('http');
const srv = http.createServer((req, res) => {
  if (req.url === '/api/auth/session') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ authenticated: false, setupRequired: false }));
  } else {
    res.writeHead(404);
    res.end();
  }
});
srv.listen(0, '127.0.0.1', () => {
  console.log(srv.address().port);
});
'@ | Set-Content -Path $httpServerJs -Encoding ASCII

    $httpProc = Start-Process -FilePath $nodeExe -ArgumentList @($httpServerJs) -RedirectStandardOutput (Join-Path $tmpDir "http_port.txt") -WindowStyle Hidden -PassThru
    $boundPort = 0
    for ($i = 0; $i -lt 25; $i++) {
        Start-Sleep -Milliseconds 100
        if (Test-Path (Join-Path $tmpDir "http_port.txt")) {
            $txt = (Get-Content -Raw -Path (Join-Path $tmpDir "http_port.txt")).Trim()
            if ($txt -match '^\d+$') { $boundPort = [int]$txt; break }
        }
    }
    Assert-True ($boundPort -gt 0) "Stub CamHUB HTTP server bound port $boundPort"

    $origPath = $env:PATH
    $hadOrigToken = Test-Path Env:NGROK_AUTHTOKEN
    $origToken = if ($hadOrigToken) { $env:NGROK_AUTHTOKEN } else { $null }
    try {
        $env:PATH = "$tmpDir;$origPath"
        $env:NGROK_AUTHTOKEN = "orig_token_value"
        & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $boundPort -Authtoken "scoped_secret_tok" -NonInteractive *> $null
        Assert-True ($LASTEXITCODE -eq 0) "Launcher exits 0 when CamHUB HTTP probe active and ngrok succeeds"
        $recordedArgs = (Get-Content -Raw -Path $argLog).Trim()
        $recordedTok = (Get-Content -Raw -Path $envLog).Trim()
        Assert-True ($recordedArgs -eq "http http://127.0.0.1:$boundPort --host-header=rewrite --inspect=false") "Launcher invokes expected ngrok args (got '$recordedArgs')"
        Assert-True ($recordedTok -eq "scoped_secret_tok") "Launcher overrides NGROK_AUTHTOKEN when -Authtoken is supplied"
        Assert-True ($env:NGROK_AUTHTOKEN -eq "orig_token_value") "Launcher restores prior NGROK_AUTHTOKEN after run"

        # Omitting -Authtoken preserves existing NGROK_AUTHTOKEN and native exit code propagates
        "7" | Set-Content -Path $ngrokExitFile -Encoding ASCII
        & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $boundPort -NonInteractive *> $null
        Assert-True ($LASTEXITCODE -eq 7) "Launcher propagates native ngrok exit code 7 (got $LASTEXITCODE)"
        $recordedTokPreserved = (Get-Content -Raw -Path $envLog).Trim()
        Assert-True ($recordedTokPreserved -eq "orig_token_value") "Launcher preserves existing NGROK_AUTHTOKEN when -Authtoken omitted"

        # When NGROK_AUTHTOKEN was originally unset, launcher clears it after -Authtoken run
        Remove-Item Env:NGROK_AUTHTOKEN -ErrorAction SilentlyContinue
        "0" | Set-Content -Path $ngrokExitFile -Encoding ASCII
        & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $boundPort -Authtoken "temp_tok" -NonInteractive *> $null
        Assert-True (-not (Test-Path Env:NGROK_AUTHTOKEN)) "Launcher clears NGROK_AUTHTOKEN after run when originally unset"
    } finally {
        $env:PATH = $origPath
        if ($hadOrigToken) { $env:NGROK_AUTHTOKEN = $origToken } else { Remove-Item Env:NGROK_AUTHTOKEN -ErrorAction SilentlyContinue }
        if ($httpProc -and -not $httpProc.HasExited) { Stop-Process -Id $httpProc.Id -Force -ErrorAction SilentlyContinue }
    }

    # 3b. Unrelated non-CamHUB TCP listener must NOT satisfy readiness probe
    $nonCamHubListener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $nonCamHubListener.Start()
    $roguePort = $nonCamHubListener.LocalEndpoint.Port
    try {
        $pyModeFile = Join-Path $tmpDir "py_mode.txt"
        $pyServerJs = Join-Path $tmpDir "fake_server.js"
        @'
const http = require('http');
const fs = require('fs');
const mode = fs.readFileSync(process.argv[2], 'utf8').trim();
const portIdx = process.argv.indexOf('--port');
const port = portIdx >= 0 ? parseInt(process.argv[portIdx + 1], 10) : 3000;
if (mode === 'exit_early') {
  process.exit(3);
} else if (mode === 'timeout') {
  setTimeout(() => process.exit(0), 10000);
} else if (mode === 'delayed_ready') {
  setTimeout(() => {
    const s = http.createServer((req, res) => {
      if (req.url === '/api/auth/session') {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ authenticated: false, setupRequired: false }));
      } else {
        res.writeHead(404);
        res.end();
      }
    });
    s.listen(port, '127.0.0.1');
    setTimeout(() => { s.close(); process.exit(0); }, 4000);
  }, 450);
}
'@ | Set-Content -Path $pyServerJs -Encoding ASCII

        $shimPython = Join-Path $tmpDir "python.cmd"
        @"
@echo off
echo %* > "$pyArgLog"
"$nodeExe" "$pyServerJs" "$pyModeFile" %*
exit /b %ERRORLEVEL%
"@ | Set-Content -Path $shimPython -Encoding ASCII

        $env:PATH = "$tmpDir;$origPath"
        "exit_early" | Set-Content -Path $pyModeFile -Encoding ASCII
        & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $roguePort -ReadinessTimeoutSeconds 3 -NonInteractive *> $null
        Assert-True ($LASTEXITCODE -ne 0) "Unrelated non-CamHUB listener is rejected instead of tunneled (got $LASTEXITCODE)"
    } finally {
        $env:PATH = $origPath
        $nonCamHubListener.Stop()
    }

    # 4. Delayed readiness, early process exit, and readiness timeout via fake python shim
    $env:PATH = "$tmpDir;$origPath"
    try {
        $customPort = Get-FreeTcpPort
        "delayed_ready" | Set-Content -Path $pyModeFile -Encoding ASCII
        "0" | Set-Content -Path $ngrokExitFile -Encoding ASCII
        Remove-Item -Path $argLog -ErrorAction SilentlyContinue
        Remove-Item -Path $pyArgLog -ErrorAction SilentlyContinue
        & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $customPort -ReadinessTimeoutSeconds 6 -NonInteractive *> $null
        Assert-True ($LASTEXITCODE -eq 0) "Delayed readiness succeeds with exit 0 (got $LASTEXITCODE)"
        $pyArgsSeen = (Get-Content -Raw -Path $pyArgLog).Trim()
        $ngrokArgsSeen = (Get-Content -Raw -Path $argLog).Trim()
        Assert-True ($pyArgsSeen -match "--port\s+$customPort") "Custom port $customPort passed to python server (got '$pyArgsSeen')"
        Assert-True ($ngrokArgsSeen -eq "http http://127.0.0.1:$customPort --host-header=rewrite --inspect=false") "Custom port $customPort passed to ngrok (got '$ngrokArgsSeen')"

        # Early child exit fails before readiness
        $earlyPort = Get-FreeTcpPort
        "exit_early" | Set-Content -Path $pyModeFile -Encoding ASCII
        & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $earlyPort -ReadinessTimeoutSeconds 5 -NonInteractive *> $null
        Assert-True ($LASTEXITCODE -ne 0) "Early python exit before readiness returns non-zero (got $LASTEXITCODE)"

        # Timeout before readiness fails cleanly
        $timeoutPort = Get-FreeTcpPort
        "timeout" | Set-Content -Path $pyModeFile -Encoding ASCII
        & powershell -NoProfile -ExecutionPolicy Bypass -File $launcherPs1 -Port $timeoutPort -ReadinessTimeoutSeconds 1 -NonInteractive *> $null
        Assert-True ($LASTEXITCODE -ne 0) "Readiness timeout returns non-zero (got $LASTEXITCODE)"
    } finally {
        $env:PATH = $origPath
    }

    # 5. Verify .bat wrapper forwards arguments (including -NonInteractive without duplicate binding) and propagates exit code
    $env:CAMHUB_NO_PAUSE = "1"
    try {
        & cmd.exe /c "`"$rootBat`" -Port 70000 -NonInteractive" *> $null
        Assert-True ($LASTEXITCODE -eq 2) "start_ngrok.bat forwards arguments and propagates exit code 2 (got $LASTEXITCODE)"
    } finally {
        Remove-Item Env:CAMHUB_NO_PAUSE -ErrorAction SilentlyContinue
    }
} finally {
    Remove-Item -Recurse -Force -Path $tmpDir -ErrorAction SilentlyContinue
}

if ($failures -gt 0) {
    Write-Host "Ngrok launcher tests failed: $failures failure(s)." -ForegroundColor Red
    exit 1
}
Write-Host "All ngrok launcher checks passed!" -ForegroundColor Green
exit 0
