<#
.SYNOPSIS
    Starts MigraForge backend services (M1, M2, M3) and optionally M4 frontend.

.DESCRIPTION
    Launches:
      - M1 Repository Intelligence      on http://127.0.0.1:8001
      - M2 Dependency & Analytics       on http://127.0.0.1:8002
      - M3 Migration Engine (handoff)   on http://127.0.0.1:8003
      - M4 Frontend (with -WithFrontend) on http://127.0.0.1:5173 (if package.json exists)

    Uses each folder's .venv\Scripts\python.exe if present, otherwise falls back
    to `python` on PATH. Logs are written to $env:TEMP so the repo stays clean.
    Press Ctrl+C to stop all started processes.
#>

param(
    [switch]$WithFrontend,
    [switch]$NoReload,
    [switch]$CheckOnly,
    [switch]$Detach
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot

$M1Dir = Join-Path $RepoRoot "1_repo_intelligence"
$M2Dir = Join-Path $RepoRoot "2_dependency_analytics"
$M3Dir = Join-Path $RepoRoot "3_migration_engine"
$M4Dir = Join-Path $RepoRoot "4_frontend"

$M1Url = "http://127.0.0.1:8001"
$M2Url = "http://127.0.0.1:8002"
$M3Url = "http://127.0.0.1:8003"

function Resolve-Python {
    param([string]$ServiceDir)
    $venvPy = Join-Path $ServiceDir ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) {
        return $venvPy
    }
    return "python"
}

function Wait-Health {
    param(
        [string]$Name,
        [string]$Url,
        [int]$TimeoutSeconds = 20
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri "$Url/health" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
            if ($resp.StatusCode -eq 200) {
                Write-Host "  [OK] $Name -> $Url/health" -ForegroundColor Green
                return $true
            }
        } catch {
            Start-Sleep -Milliseconds 300
        }
    }
    Write-Host "  [!!] $Name did not respond at $Url/health within ${TimeoutSeconds}s" -ForegroundColor Yellow
    return $false
}

$M1Py = Resolve-Python $M1Dir
$M2Py = Resolve-Python $M2Dir
$M3Py = Resolve-Python $M3Dir

$ReloadFlag = ""
if (-not $NoReload) {
    $ReloadFlag = " --reload"
}

$Services = @(
    @{
        Name = "M1-RepoIntel"
        Dir  = $M1Dir
        Url  = $M1Url
        Py   = $M1Py
        Args = "-m uvicorn api:app --host 127.0.0.1 --port 8001$ReloadFlag"
        Env  = @{}
        Log  = Join-Path $env:TEMP "migraforge_m1.log"
    },
    @{
        Name = "M2-DepsAnalytics"
        Dir  = $M2Dir
        Url  = $M2Url
        Py   = $M2Py
        Args = "-m uvicorn api:app --host 127.0.0.1 --port 8002$ReloadFlag"
        Env  = @{
            "M1_BASE_URL"    = $M1Url
            "M3_BASE_URL"    = $M3Url
            "M3_SANDBOX_URL" = $M3Url
        }
        Log  = Join-Path $env:TEMP "migraforge_m2.log"
    },
    @{
        Name = "M3-MigrationEngine"
        Dir  = $M3Dir
        Url  = $M3Url
        Py   = $M3Py
        Args = "-m uvicorn app.handoff_main:app --host 127.0.0.1 --port 8003$ReloadFlag"
        Env  = @{
            "M2_BASE_URL"  = $M2Url
            "DATABASE_URL" = "sqlite:///./migration_runs.db"
        }
        Log  = Join-Path $env:TEMP "migraforge_m3.log"
    }
)

if ($CheckOnly) {
    Write-Host "MigraForge Launcher Configuration:" -ForegroundColor Cyan
    foreach ($svc in $Services) {
        Write-Host "  $($svc.Name): $($svc.Py) $($svc.Args) (cwd: $($svc.Dir))"
        Write-Host "    log: $($svc.Log)"
    }
    if ($WithFrontend) {
        $hasPkg = Test-Path (Join-Path $M4Dir "package.json")
        Write-Host "  M4-Frontend: package.json present = $hasPkg ($M4Dir)"
    }
    exit 0
}

$Started = @()
$PreviousEnv = @{}

try {
    foreach ($svc in $Services) {
        Write-Host "Starting $($svc.Name) on $($svc.Url) ..." -ForegroundColor Cyan
        $saved = @{}
        foreach ($key in $svc.Env.Keys) {
            $saved[$key] = [Environment]::GetEnvironmentVariable($key, "Process")
            [Environment]::SetEnvironmentVariable($key, $svc.Env[$key], "Process")
        }
        $errLog = "$($svc.Log).err"
        $proc = Start-Process -FilePath $svc.Py -ArgumentList $svc.Args -WorkingDirectory $svc.Dir `
            -RedirectStandardOutput $svc.Log -RedirectStandardError $errLog -NoNewWindow -PassThru
        foreach ($key in $saved.Keys) {
            [Environment]::SetEnvironmentVariable($key, $saved[$key], "Process")
        }
        $Started += @{ Name = $svc.Name; Process = $proc; Log = $svc.Log; ErrLog = $errLog }
    }

    if ($WithFrontend -and (Test-Path (Join-Path $M4Dir "package.json"))) {
        Write-Host "Starting M4-Frontend on http://127.0.0.1:5173 ..." -ForegroundColor Cyan
        $feLog = Join-Path $env:TEMP "migraforge_m4.log"
        $feErr = "$feLog.err"
        $feProc = Start-Process -FilePath "npm.cmd" -ArgumentList "run dev -- --host 127.0.0.1 --port 5173" `
            -WorkingDirectory $M4Dir -RedirectStandardOutput $feLog -RedirectStandardError $feErr -NoNewWindow -PassThru
        $Started += @{ Name = "M4-Frontend"; Process = $feProc; Log = $feLog; ErrLog = $feErr }
    } elseif ($WithFrontend) {
        Write-Host "  [skip] 4_frontend/package.json not found yet." -ForegroundColor Yellow
    }

    Write-Host "`nWaiting for service health checks..." -ForegroundColor Cyan
    $allOk = $true
    foreach ($svc in $Services) {
        if (-not (Wait-Health -Name $svc.Name -Url $svc.Url -TimeoutSeconds 25)) {
            $allOk = $false
        }
    }

    Write-Host "`nServices:" -ForegroundColor Cyan
    Write-Host "  M1 Swagger: $M1Url/docs"
    Write-Host "  M2 Swagger: $M2Url/docs"
    Write-Host "  M3 Swagger: $M3Url/docs"
    if ($WithFrontend -and (Test-Path (Join-Path $M4Dir "package.json"))) {
        Write-Host "  M4 UI:      http://127.0.0.1:5173"
    }
    Write-Host "  Logs dir:   $env:TEMP\migraforge_m*.log"

    if ($Detach) {
        $pids = ($Started | ForEach-Object { "$($_.Name)=$($_.Process.Id)" }) -join ", "
        Write-Host "`nRunning detached ($pids)." -ForegroundColor Green
        if (-not $allOk) { exit 1 }
        exit 0
    }

    Write-Host "`nPress Ctrl+C to stop all services." -ForegroundColor Green
    while ($true) {
        Start-Sleep -Seconds 1
    }
} finally {
    if (-not $Detach -and $Started.Count -gt 0) {
        Write-Host "`nStopping started services..." -ForegroundColor Cyan
        foreach ($item in $Started) {
            try {
                if (-not $item.Process.HasExited) {
                    Stop-Process -Id $item.Process.Id -Force -ErrorAction SilentlyContinue
                    Write-Host "  Stopped $($item.Name) (PID $($item.Process.Id))"
                }
            } catch {
                # Ignore already-exited processes.
            }
        }
    }
}
