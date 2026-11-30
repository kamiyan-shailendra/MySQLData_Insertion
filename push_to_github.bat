@echo off
title Push to GitHub - MySQLData_Insertion
color 0B
echo ===============================================================
echo     Pushing to GitHub: kamiyan-shailendra/MySQLData_Insertion
echo ===============================================================
echo.

cd /d "%~dp0"
git push -u origin main

echo.
if %errorlevel% equ 0 (
    echo [SUCCESS] Code uploaded to GitHub successfully!
) else (
    echo [ERROR] Push failed. 
    echo Please make sure:
    echo 1. You have created the repository at https://github.com/new
    echo    with name: MySQLData_Insertion
    echo 2. You have permission / are logged in as 'kamiyan-shailendra'.
)
echo.
pause
