param([Parameter(Mandatory=$true)][string]$ClientSecret)
$ErrorActionPreference = 'Stop'
$resolvedSecret = (Resolve-Path -LiteralPath $ClientSecret).Path
Push-Location $PSScriptRoot
try { & .venv/Scripts/python.exe -m shukatu_analytics.security $resolvedSecret }
finally { Pop-Location }
