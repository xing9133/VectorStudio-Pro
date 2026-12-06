@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
if errorlevel 1 goto :fail

set "PYTHONUTF8=1"
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=1"
set "BUILD_PY=%CD%\.venv-build\Scripts\python.exe"
for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss-fff"') do set "BUILD_ID=%%I"
if not defined BUILD_ID goto :fail
set "DIST_ROOT=%CD%\dist\build-%BUILD_ID%"
set "APP_DIR=%DIST_ROOT%\VectorStudioPro"

if not exist "pyproject.toml" (
    echo [ERROR] Run this file from the VectorStudio Pro source folder.
    goto :fail
)

if not exist "%BUILD_PY%" (
    where uv >nul 2>nul
    if not errorlevel 1 (
        uv venv --python 3.12 --seed ".venv-build"
    ) else (
        py -3.12 -m venv ".venv-build"
    )
    if errorlevel 1 goto :fail
)
"%BUILD_PY%" -c "import sys,tkinter; assert sys.version_info[:2] == (3,12), 'Python 3.12 with Tk is required'"
if errorlevel 1 goto :fail

echo [1/4] Installing locked project dependencies and PyInstaller...
"%BUILD_PY%" -m pip install -c requirements-stage1.lock ".[siwc]" pyinstaller==6.17.0
if errorlevel 1 goto :fail

echo [2/4] Building one-folder Windows application...
"%BUILD_PY%" -m PyInstaller --noconfirm --clean --onedir --console --name VectorStudioPro --distpath "%DIST_ROOT%" --collect-submodules vectorstudio --collect-all resvg_py --collect-all pathops --collect-submodules scipy._external --collect-submodules scipy._lib --collect-all skimage --collect-all jwt --collect-all cryptography vectorstudio\portable_entry.py
if errorlevel 1 goto :fail

echo [3/4] Copying notices and build information...
copy /y "LICENSE-Free-Svg" "%APP_DIR%\" >nul
if errorlevel 1 goto :fail
copy /y "THIRD_PARTY_NOTICES.md" "%APP_DIR%\" >nul
if errorlevel 1 goto :fail
copy /y "docs\DELIVERY_GATES.md" "%APP_DIR%\" >nul
if errorlevel 1 goto :fail
copy /y "packaging\PORTABLE_README.txt" "%APP_DIR%\" >nul
if errorlevel 1 goto :fail
git rev-parse HEAD >"%APP_DIR%\BUILD_COMMIT.txt" 2>nul
if errorlevel 1 echo Git commit unavailable >"%APP_DIR%\BUILD_COMMIT.txt"

echo [4/4] Running the packaged EXE self-test...
"%APP_DIR%\VectorStudioPro.exe" --self-test >"%APP_DIR%\package-smoke.json"
if errorlevel 1 goto :fail
findstr /c:"\"package_smoke\": \"PASS\"" "%APP_DIR%\package-smoke.json" >nul
if errorlevel 1 (
    echo [ERROR] EXE self-test did not report PASS.
    goto :fail
)

echo.
echo Build and EXE self-test passed.
echo Output: "%APP_DIR%\VectorStudioPro.exe"
echo Keep the entire "%APP_DIR%" folder together.
echo Self-test report: "%APP_DIR%\package-smoke.json"
pause
exit /b 0

:fail
echo.
echo [ERROR] Build or self-test failed. Review the output above.
pause
exit /b 1
