@echo off
rem build\build_windows.bat — binario nativo Windows con Nuitka (RF-33, spec 001)
rem Windows queda PREPARADO en esta iteración: mismo flujo que Linux, con las
rem flags oficiales --standalone --onefile --enable-plugin=pyside6.
rem Uso:  build\build_windows.bat   (desde la raiz del proyecto)
rem Salida: build\dist\stlhub.exe
setlocal
cd /d "%~dp0.."

set "ENTRY=src\stlhub\__main__.py"
set "OUTDIR=build\dist"
set "PYBIN=.venv\Scripts\python.exe"
if not exist "%PYBIN%" set "PYBIN=py -3.12"
if not exist "%OUTDIR%" mkdir "%OUTDIR%"
rem src en el path del compilador: Nuitka resuelve `import stlhub` estaticamente
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"

rem sin comillas: "%PYBIN%" puede ser «py -3.12» (comando + argumento)
%PYBIN% -m nuitka --standalone --onefile --enable-plugin=pyside6 --include-package=stlhub --assume-yes-for-downloads --output-dir=%OUTDIR% --output-filename=stlhub.exe %ENTRY%
if errorlevel 1 (
  echo ERROR: la compilacion con Nuitka ha fallado.
  exit /b 1
)
echo Binario listo: %OUTDIR%\stlhub.exe
endlocal
