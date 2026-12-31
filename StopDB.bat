@echo off
cd /d "%~dp0"
node_modules\@embedded-postgres\windows-x64\native\bin\pg_ctl.exe -D ".local\pg17" -w -m fast stop
pause
