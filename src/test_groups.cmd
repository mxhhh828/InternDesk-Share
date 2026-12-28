@echo off
setlocal
pushd "%~dp0"
call build_groups.cmd
if errorlevel 1 exit /b 1
set "fw=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319"
"%fw%\csc.exe" /nologo /codepage:65001 /define:GROUP_TEST /target:exe /main:TestGroups /platform:x64 /reference:"%fw%\WPF\UIAutomationClient.dll" /reference:"%fw%\WPF\UIAutomationTypes.dll" /reference:"%fw%\WPF\WindowsBase.dll" /reference:"%fw%\System.Web.Extensions.dll" /reference:System.Drawing.dll /reference:System.Windows.Forms.dll /out:"..\lab\TestGroups.exe" VisibleGroups.cs test_groups.cs
if errorlevel 1 exit /b 1
"..\lab\TestGroups.exe"
if errorlevel 1 exit /b 1
popd
exit /b 0
