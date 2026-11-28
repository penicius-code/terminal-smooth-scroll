@echo off
rem Adds a shortcut to the user's Startup folder so the script runs at logon.
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup') + '\Terminal Smooth Scroll.lnk'); $s.TargetPath='pythonw.exe'; $s.Arguments='-I \"%~dp0terminal-smooth-scroll.py\"'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; $s.Save(); Write-Host 'Startup shortcut created'"
