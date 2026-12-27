@echo off
rem GigE Camera Simulator: opens the simulator window as a GigE Vision camera.
rem GigE Vision apps (e.g. built on the Hikrobot MVS SDK) find it with no app change.
rem Extra options pass through, e.g. --folder D:\images --width 1920 --height 1440
setlocal
set "ADAPTER="
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$r = Get-NetRoute -DestinationPrefix 0.0.0.0/0 -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 1; if ($r) { $b = Get-NetAdapterBinding -Name $r.InterfaceAlias -ComponentID HKR_neuGEVFilter -ErrorAction SilentlyContinue; if ($b -and $b.Enabled) { $r.InterfaceAlias } }"`) do set "ADAPTER=%%A"

if defined ADAPTER (
    echo.
    echo The MVS GigE filter driver is on adapter "%ADAPTER%".
    echo Images sent to this same PC bypass it, so apps would find the camera but get no frames.
    echo Turning it off for "%ADAPTER%" only needs administrator rights. Cameras on other adapters keep it.
    echo Undo later with: run_gige_camera_simulator.bat --restore-driver
    choice /m "Turn the driver off for %ADAPTER% now"
    if not errorlevel 2 (
        powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile','-Command','Disable-NetAdapterBinding -Name ''%ADAPTER%'' -ComponentID HKR_neuGEVFilter'"
    )
)

call "%~dp0run_simulator.bat" --gige %*
