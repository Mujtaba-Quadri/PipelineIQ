@echo off
cd /d "%~dp0.."
.venv\Scripts\python.exe signal_job.py raw.orders --note "Demo: duplicate order ID 1002" --run .venv\Scripts\python.exe demo\import_orders.py duplicate.csv
pause
