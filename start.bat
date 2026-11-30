@echo off
REM CarbonVerify one-click launcher (Windows)
cd /d "%~dp0"
if not exist "models\soc_model.joblib" (
    echo First run: building the data lake, models and registry. This takes a few minutes...
    python run_pipeline.py || goto :error
)
python serve.py
goto :eof
:error
echo Pipeline failed - see messages above.
pause
