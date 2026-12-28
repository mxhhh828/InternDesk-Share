@echo off
setlocal
pushd "%~dp0"
set "fw=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319"
set "wm=%WINDIR%\System32\WinMetadata"
set refs=/reference:"%fw%\WPF\UIAutomationClient.dll" /reference:"%fw%\WPF\UIAutomationTypes.dll" /reference:"%fw%\WPF\WindowsBase.dll" /reference:"%fw%\System.Web.Extensions.dll" /reference:System.Drawing.dll
set wgc=/define:WGC /reference:"%fw%\System.Runtime.dll" /reference:"%fw%\System.Runtime.WindowsRuntime.dll" /reference:"%fw%\System.Runtime.InteropServices.WindowsRuntime.dll" /reference:"%wm%\Windows.Foundation.winmd" /reference:"%wm%\Windows.Storage.winmd" /reference:"%wm%\Windows.Graphics.winmd" /reference:"%wm%\Windows.Media.winmd"
"%fw%\csc.exe" /nologo /codepage:65001 /target:exe /optimize+ /platform:x64 %refs% %wgc% /out:"WeChatSurface.exe" "WeChatSurface.cs"
if errorlevel 1 exit /b 1
popd
exit /b 0
