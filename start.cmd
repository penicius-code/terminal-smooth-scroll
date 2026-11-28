@echo off
rem Starts terminal-smooth-scroll hidden (no console window). Safe to run twice.
start "" /min pythonw.exe -I "%~dp0terminal-smooth-scroll.py"
