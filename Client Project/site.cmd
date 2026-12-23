@echo off
rem Starts and stops the Client Project website on this computer.
rem Usage: site start | stop | status | restart | open | help
rem Double-click this file for a menu.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0server\site.ps1" %*
exit /b %ERRORLEVEL%
