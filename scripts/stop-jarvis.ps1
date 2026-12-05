# Turns a running JARVIS off cleanly: the camera and music stop properly before everything exits.
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$node = (Get-Command node.exe -ErrorAction Stop).Source
Start-Process -FilePath $node -ArgumentList ('"' + (Join-Path $project 'desktop\launch.cjs') + '"', '--quit') -WorkingDirectory $project -WindowStyle Hidden -Wait
