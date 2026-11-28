@echo off
rem Removes the Startup-folder shortcut again.
powershell -NoProfile -Command "$p=[Environment]::GetFolderPath('Startup') + '\Terminal Smooth Scroll.lnk'; if (Test-Path $p) { Remove-Item $p; Write-Host 'Startup shortcut removed' } else { Write-Host 'no startup shortcut found' }"
