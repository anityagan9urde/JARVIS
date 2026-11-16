$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$node = (Get-Command node.exe -ErrorAction Stop).Source
$launcher = Join-Path $project 'desktop\launch.cjs'
Start-Process -FilePath $node -ArgumentList ('"' + $launcher + '"') -WorkingDirectory $project -WindowStyle Hidden

