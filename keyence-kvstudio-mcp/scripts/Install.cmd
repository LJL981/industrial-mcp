@echo off
chcp 65001 >nul
"%~dp0app\KeyenceKv.exe" --install
if errorlevel 1 (echo Installation stopped.) else (echo Installed. Use client.json from the directory above.)
pause
