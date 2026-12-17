@echo off
"F:\ComfyUI-aki\ComfyUI-aki-v3.2\python\python.exe" -B -X utf8 "%~dp0server.py" %*
if errorlevel 1 pause
