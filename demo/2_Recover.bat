@echo off
cd /d "%~dp0.."
.venv\Scripts\python.exe signal_job.py raw.orders --note "Demo: corrected batch, 3 orders" --run .venv\Scripts\python.exe demo\import_orders.py corrected.csv
pause
