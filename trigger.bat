@echo off
rem Fire the camera simulator's Line0 (hardware trigger): one frame per pulse.
rem Usage: trigger.bat [--image D:\packs\ng_01.png] [--count 10 --interval-ms 300] [--port 5599]
setlocal
set "PY="
where py >nul 2>nul && py -3.10 -c "import sys" >nul 2>nul && set "PY=py -3.10"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3 was not found.
    exit /b 2
)
%PY% "%~dp0launch.py" trigger %*
