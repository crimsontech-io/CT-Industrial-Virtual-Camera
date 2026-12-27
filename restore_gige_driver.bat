@echo off
rem Turns the MVS GigE filter driver back on for every adapter (undo of run_gige_simulator.bat).
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile','-Command','Get-NetAdapterBinding -ComponentID HKR_neuGEVFilter | Where-Object { -not $_.Enabled } | ForEach-Object { Enable-NetAdapterBinding -Name $_.Name -ComponentID HKR_neuGEVFilter }'"
echo Driver restored.
pause
