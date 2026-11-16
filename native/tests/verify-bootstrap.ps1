[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $Fixture,
    [Parameter(Mandatory)] [string] $Asi,
    [Parameter(Mandatory)] [string] $Loader,
    [Parameter(Mandatory)] [string] $Runtime,
    [string] $ScratchRoot = [System.IO.Path]::GetTempPath()
)

$ErrorActionPreference = 'Stop'
$fixturePath = (Resolve-Path -LiteralPath $Fixture).Path
$asiPath = (Resolve-Path -LiteralPath $Asi).Path
$loaderPath = (Resolve-Path -LiteralPath $Loader).Path
$runtimePath = (Resolve-Path -LiteralPath $Runtime).Path
$scratch = Join-Path $ScratchRoot ("CollectionAccess bootstrap " + [char]0x00fc + ' ' + [guid]::NewGuid())
$unrelated = Join-Path $scratch 'unrelated working directory'
New-Item -ItemType Directory -Path $unrelated -Force | Out-Null

$pythonEntry = @"
import _hashlib
import ctypes
import os
import sys
import winsound
from pathlib import Path


def run():
    runtime = Path(__file__).resolve().parents[1]
    assert sys.flags.isolated and sys.flags.ignore_environment and sys.flags.no_site
    assert list(map(Path, sys.path)) == [runtime / "python312.zip", runtime]
    assert Path(sys.prefix) == runtime
    assert Path(sys.executable) == runtime.parent / "BootstrapFixture.exe"
    worker_id = ctypes.WinDLL("kernel32.dll").GetCurrentThreadId()
    (runtime / "worker.txt").write_text(f"{os.getpid()} {worker_id}", encoding="ascii")
    if (runtime / "raise-system-exit.txt").exists():
        raise SystemExit(42)
"@

$cases = @(
    @{ Name = 'success'; Message = '[ASI] Worker finished.'; RanPython = $true }
    @{ Name = 'entry-error'; Message = '[ASI] Python entry failed.'; RanPython = $true }
    @{ Name = 'missing-runtime'; Message = '[ASI] Could not load bundled python312.dll'; RanPython = $false }
    @{ Name = 'missing-stdlib'; Message = '[ASI] Could not initialize bundled Python.'; RanPython = $false }
)

$oldPythonHome = $env:PYTHONHOME
$oldPythonPath = $env:PYTHONPATH
$env:PYTHONHOME = Join-Path $unrelated 'missing runtime'
$env:PYTHONPATH = $unrelated
Push-Location -LiteralPath $unrelated
try {
    foreach ($case in $cases) {
        $root = Join-Path $scratch $case.Name
        $scripts = Join-Path $root 'scripts'
        $payload = Join-Path $root 'CollectionAccess'
        $package = Join-Path $payload 'mvcfc_access'
        New-Item -ItemType Directory -Path $scripts, $package -Force | Out-Null
        Copy-Item -LiteralPath $fixturePath -Destination (Join-Path $root 'BootstrapFixture.exe')
        Copy-Item -LiteralPath $asiPath -Destination (Join-Path $scripts 'CollectionAccess.asi')
        Copy-Item -LiteralPath $loaderPath -Destination (Join-Path $root 'dinput8.dll')
        if ($case.Name -ne 'missing-runtime') {
            Get-ChildItem -LiteralPath $runtimePath -File |
                Where-Object { $_.Extension -in '.dll', '.pyd', '.zip' } |
                Where-Object { $case.Name -ne 'missing-stdlib' -or $_.Name -ne 'python312.zip' } |
                Copy-Item -Destination $payload
        }
        $pythonEntry | Set-Content -LiteralPath (Join-Path $package 'native_host.py') -Encoding ascii
        if ($case.Name -eq 'entry-error') {
            New-Item -ItemType File -Path (Join-Path $payload 'raise-system-exit.txt') | Out-Null
        }

        $identifiers = & (Join-Path $root 'BootstrapFixture.exe') $case.Message
        if ($LASTEXITCODE -ne 0) {
            throw "Fixture case '$($case.Name)' exited $LASTEXITCODE. See $payload."
        }

        if ($case.RanPython) {
            $hostProcess, $mainThread = $identifiers -split ' '
            $workerProcess, $workerThread = (Get-Content -LiteralPath (Join-Path $payload 'worker.txt')) -split ' '
            if ($hostProcess -ne $workerProcess -or $mainThread -eq $workerThread) {
                throw "Case '$($case.Name)' did not run inside the host on a separate thread."
            }
        }

        if ($case.Name -eq 'entry-error') {
            $messages = Get-Content -LiteralPath (Join-Path $payload 'native-access.log') -Raw
            if ($messages -notmatch 'SystemExit: 42') {
                throw 'The worker did not retain the entry exception in the log.'
            }
        }
        Write-Output "PASS $($case.Name)"
    }
}
finally {
    Pop-Location
    $env:PYTHONHOME = $oldPythonHome
    $env:PYTHONPATH = $oldPythonPath
}

Write-Output "Fixture evidence: $scratch"
