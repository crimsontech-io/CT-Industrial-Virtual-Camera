@echo off
rem GigE Camera Simulator - launcher (window).
rem Usage: run_simulator.bat [--profile NAME] [--folder D:\images ^| --video D:\clip.mp4 ^| --webcam 0 ^| --stream rtsp://...] [--order loop^|random^|once] [--fps 5] [--port 5599] [--name Simulator]
rem        add --gige [--ip IP] [--width W --height H] to also be a GigE Vision camera the plain MVS SDK finds (README).
rem Works from a source checkout under any folder name (runs launch.py).
setlocal

set "PY="
where py >nul 2>nul && py -3.10 -c "import sys" >nul 2>nul && set "PY=py -3.10"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3.8 or newer was not found. Install it from https://www.python.org and run this again.
    pause
    exit /b 1
)

%PY% -c "import PyQt5, cv2, numpy" >nul 2>nul
if errorlevel 1 (
    echo The simulator needs PyQt5, numpy and opencv-python ^(requirements.txt^).
    choice /m "Install them now with pip"
    if errorlevel 2 exit /b 1
    %PY% -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 (
        echo Install failed.
        pause
        exit /b 1
    )
)

%PY% "%~dp0launch.py" %*
if errorlevel 1 pause
