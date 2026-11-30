@echo off
REM Run the full CarbonVerify test suite (unit, verification, pipeline, API and browser E2E).
REM Requires the pipeline to have been run once (python run_pipeline.py).
cd /d "%~dp0"
python -m pytest -v %*
pause
