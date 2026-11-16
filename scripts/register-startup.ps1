param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$shortcutPath = Join-Path ([Environment]::GetFolderPath('Startup')) 'JARVIS.lnk'
if ($Remove) {
    Remove-Item -LiteralPath $shortcutPath -ErrorAction SilentlyContinue
    Write-Output "JARVIS sign-in startup removed."
    exit 0
}
$project = Split-Path -Parent $PSScriptRoot
$script = Join-Path $PSScriptRoot 'start-jarvis.ps1'
$powerShell = Join-Path $PSHOME 'powershell.exe'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
$shortcut.TargetPath = $powerShell
$shortcut.Arguments = '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $script + '"'
$shortcut.WorkingDirectory = $project
$shortcut.WindowStyle = 7
$shortcut.Description = 'Start JARVIS after Windows sign-in'
$shortcut.Save()
Write-Output "JARVIS sign-in startup registered: $shortcutPath"

