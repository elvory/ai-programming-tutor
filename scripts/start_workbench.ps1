[CmdletBinding()]
param(
    [string]$Python,
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [switch]$Demo,
    [switch]$Check,
    [switch]$ManagedDemo
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if ($ManagedDemo -and -not $Demo) { throw '-ManagedDemo requires -Demo.' }
$probe = @"
import importlib.util, sys
required = ('fastapi', 'pydantic', 'starlette', 'uvicorn', 'dotenv')
if sys.version_info < (3, 10):
    sys.exit(10)
if not all(importlib.util.find_spec(name) for name in required):
    sys.exit(11)
try:
    from fastapi import FastAPI
    from pydantic import ConfigDict, field_validator
    import uvicorn, dotenv, starlette
except ImportError:
    sys.exit(12)
"@

function Test-WorkbenchPython([string]$Candidate) {
    if (-not $Candidate -or -not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { return $false }
    try {
        & $Candidate -I -B -c $probe *> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}
if (-not $Python) {
    $candidates = @(
        (Join-Path $projectRoot 'work\.venv\Scripts\python.exe')
        (Join-Path $projectRoot '.venv\Scripts\python.exe')
    )
    if ($env:VIRTUAL_ENV) { $candidates += Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe' }
    if ($env:CONDA_PREFIX) { $candidates += Join-Path $env:CONDA_PREFIX 'python.exe' }
    $candidates += @(Get-Command python.exe -CommandType Application -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notmatch '\\Microsoft\\WindowsApps\\' } |
        Select-Object -ExpandProperty Source)
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
        $candidates += Join-Path $projectRoot 'work/.venv/bin/python'
        $candidates += Join-Path $projectRoot '.venv/bin/python'
        $candidates += @(Get-Command python3 -CommandType Application -All -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty Source)
    }
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (Test-WorkbenchPython $candidate) {
            $Python = $candidate
            break
        }
    }
    if (-not $Python -and [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) {
        # An inactive Conda may expose only its older base Python on PATH.
        # Look under its own envs directory, never scan drives or run conda.
        $conda = Get-Command conda.exe -CommandType Application -ErrorAction SilentlyContinue
        if ($conda) {
            $root = Split-Path -Parent (Split-Path -Parent $conda.Source)
            $envs = Join-Path $root 'envs'
            $matchingEnvs = @(Get-ChildItem -LiteralPath $envs -Directory -ErrorAction SilentlyContinue |
                Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } |
                Where-Object {
                    $packages = Join-Path $_.FullName 'Lib\site-packages'
                    (Test-Path -LiteralPath (Join-Path $packages 'fastapi')) -and
                    (Test-Path -LiteralPath (Join-Path $packages 'uvicorn')) -and
                    (Test-Path -LiteralPath (Join-Path $packages 'dotenv'))
                })
            if ($matchingEnvs.Count -gt 1) {
                throw 'Multiple Conda environments found. Activate one or specify -Python with its path.'
            }
            if ($matchingEnvs.Count -eq 1) {
                $candidate = Join-Path $matchingEnvs[0].FullName 'python.exe'
                if (Test-WorkbenchPython $candidate) { $Python = $candidate }
            }
        }
    }
} elseif (-not (Test-WorkbenchPython $Python)) {
    throw 'The selected Python is not ready. Use Python 3.10+ with requirements-workbench.txt installed.'
}
if (-not $Python) {
    throw 'No ready Python 3.10+ found. Install requirements-workbench.txt in a virtual environment and supply -Python.'
}
$Python = (Resolve-Path -LiteralPath $Python).ProviderPath
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'frontend/dist/index.html') -PathType Leaf)) {
    throw 'Build the frontend first. Run npm.cmd --prefix frontend ci and npm.cmd --prefix frontend run build.'
}
if ($Check) {
    Write-Host "Ready: $Python | frontend/dist/index.html"
    return
}
if ($env:AI_TUTOR_EXECUTION_ENABLED -eq '1' -and $Port -notin 8000,5173) {
    Write-Warning 'This port is for editing and tutoring only. Use port 8000 for local execution.'
}
Push-Location -LiteralPath $projectRoot
try {
    Write-Host "Local workbench http://127.0.0.1:$Port"
    if ($Demo) {
        $demoArgs = @('-B', '-u', 'tests/browser_server.py', '--port', $Port)
        if ($ManagedDemo) { $demoArgs += '--managed' }
        & $Python @demoArgs
    } else {
        & $Python -B -m uvicorn backend.app:app --host 127.0.0.1 --port $Port --workers 1 --no-proxy-headers
    }
    if ($LASTEXITCODE -ne 0) { throw "Workbench exited with code $LASTEXITCODE" }
} finally {
    Pop-Location
}
