[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$EmbeddedPython,
    [Parameter(Mandatory)][string]$PrismDll,
    [Parameter(Mandatory)][string]$PrismLicense,
    [Parameter(Mandatory)][string]$LoaderDll,
    [Parameter(Mandatory)][string]$LoaderLicense,
    [string]$Asi = (Join-Path $PSScriptRoot 'build\native\Release\CollectionAccess.asi')
)
$ErrorActionPreference = 'Stop'

$embed = (Resolve-Path -LiteralPath $EmbeddedPython).Path
$files = @($PrismDll,$PrismLicense,$LoaderDll,$LoaderLicense,$Asi)
foreach ($file in $files) { $null = Get-Item -LiteralPath $file }
if ((Get-FileHash -LiteralPath $LoaderDll).Hash -ne '031A3E5576D91DCE1E438D36B9A3D462C7334AB4791990A8FF1E3DDC0E132DAF') {
    throw 'Unexpected x64 ASI loader.'
}
if ((Get-FileHash -LiteralPath $PrismDll).Hash -ne '7C7D09C8C7306E8E1A0C46D603CCB2A391C194C77843400C11B746E7DD56A467') {
    throw 'Unexpected Prism runtime.'
}

$package = Join-Path $PSScriptRoot ('build\package-native-' + [Guid]::NewGuid().ToString('N'))
$mod = Join-Path $package 'CollectionAccess'
$scripts = Join-Path $package 'scripts'
$moduleDir = Join-Path $mod 'mvcfc_access'
$licenses = Join-Path $mod 'licenses'
New-Item -ItemType Directory -Path $moduleDir,$licenses,$scripts -Force | Out-Null
Copy-Item -LiteralPath $LoaderDll -Destination (Join-Path $package 'dinput8.dll')
Copy-Item -LiteralPath $Asi -Destination (Join-Path $scripts 'CollectionAccess.asi')
Copy-Item -LiteralPath $PrismDll -Destination (Join-Path $mod 'prism.dll')
Copy-Item -LiteralPath $PrismLicense -Destination (Join-Path $licenses 'Prism-MPL-2.0.txt')
Copy-Item -LiteralPath $LoaderLicense -Destination (Join-Path $licenses 'Ultimate-ASI-Loader.txt')
Copy-Item -LiteralPath (Join-Path $embed 'LICENSE.txt') -Destination (Join-Path $licenses 'Python.txt')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'LICENSE') -Destination (Join-Path $licenses 'Radar-Clash-GPL-3.0.txt')
Copy-Item -LiteralPath (Join-Path $embed 'python312.zip') -Destination $mod
Get-ChildItem -LiteralPath $embed -File | Where-Object Extension -In @('.dll','.pyd') | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $mod
}

$modules = @('__init__.py','arcade.py','cues.py','menu_panels.py','mvc2.py','native_host.py',
             'native_state.py','option_state.py','pause_state.py','sampler.py','session.py','win32.py')
foreach ($name in $modules) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot "mvcfc_access\$name") -Destination $moduleDir
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md') -Destination $mod
$docs = Join-Path $mod 'docs'
New-Item -ItemType Directory -Path $docs | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'docs\linux.md') -Destination $docs
Push-Location -LiteralPath $PSScriptRoot
try {
    py -3.12 -c 'import sys,wave; from mvcfc_access.cues import SAMPLE_RATE,beacon_pcm; f=wave.open(sys.argv[1],"wb"); f.setparams((2,2,SAMPLE_RATE,0,"NONE","not compressed")); f.writeframes(beacon_pcm()); f.close()' (Join-Path $mod 'distance.wav')
    if ($LASTEXITCODE) { throw 'The cue build failed.' }
}
finally {
    Pop-Location
}
$package
