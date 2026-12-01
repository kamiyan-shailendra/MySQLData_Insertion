@echo off
title Push to GitHub - MySQLData_Insertion
color 0B
echo ===============================================================
echo     Pushing to GitHub: kamiyan-shailendra/MySQLData_Insertion
echo ===============================================================
echo.

cd /d "%~dp0"
git remote set-url origin https://kamiyan-shailendra@github.com/kamiyan-shailendra/MySQLData_Insertion.git
git push -u origin main

echo.
if %errorlevel% equ 0 (
    echo [SUCCESS] Code uploaded to GitHub successfully!
) else (
    echo [ERROR] Push failed.
    echo If GitHub asks for sign in in your browser, please approve it.
)
echo.
pause
