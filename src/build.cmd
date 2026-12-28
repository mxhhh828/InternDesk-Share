@echo off
setlocal
cd /d "%~dp0"
if exist "..\release\InternDesk" (
  echo Use a clean build directory or run maintain.py build from the project root.
  exit /b 2
)
call build_surface.cmd
if errorlevel 1 exit /b 1
call build_groups.cmd
if errorlevel 1 exit /b 1
python "%~dp0build_window.py"
if errorlevel 1 exit /b 1
python -m PyInstaller --windowed --onedir --name InternDesk --icon "%~dp0studio\desk.ico" --add-binary "%~dp0..\lab\GroupsReader.exe;." --add-binary "%~dp0WeChatSurface.exe;." --add-data "%~dp0studio;studio" --add-data "%~dp0..\lab\wv-host;window" --collect-submodules winrt --collect-data rapidocr_onnxruntime --collect-binaries onnxruntime --distpath ../release --workpath ../lab/work --specpath ../lab app.py
if errorlevel 1 exit /b 1
