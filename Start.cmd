@echo off
cd /d "%~dp0backend"
if not exist dist\app.js (
 echo Run Setup.ps1 first.
 exit /b 1
)
node dist\app.js
