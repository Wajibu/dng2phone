@echo off
rem Drag DNG files (or a folder) onto this bat to convert.
python "%~dp0dng2phone.py" %*
if errorlevel 1 (
  echo.
  echo [ERROR] Please install Python and Pillow: pip install pillow
)
echo.
pause
