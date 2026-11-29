@echo off
setlocal DisableDelayedExpansion
start "" "%~dp0payload\runtime\pythonw.exe" -B "%~dp0payload\setup.py" --uninstall
