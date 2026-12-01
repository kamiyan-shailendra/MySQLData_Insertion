@echo off
title MySQL Data Uploader & Deduplicator
color 0A
echo ===============================================================
echo       MySQL Data Uploader & Deduplicator Web App
echo ===============================================================
echo Starting application... Please wait...
echo.

cd /d "%~dp0"
python -m streamlit run app.py --server.port 8502 --browser.gatherUsageStats false

pause
