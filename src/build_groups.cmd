@echo off
cd /d "%~dp0"
setlocal
set "fw=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319"
if not exist "..\lab" mkdir "..\lab"
"%fw%\csc.exe" /nologo /codepage:65001 /target:exe /optimize+ /platform:x64 /reference:"%fw%\WPF\UIAutomationClient.dll" /reference:"%fw%\WPF\UIAutomationTypes.dll" /reference:"%fw%\WPF\WindowsBase.dll" /reference:"%fw%\System.Web.Extensions.dll" /out:"..\lab\GroupsReader.exe" VisibleGroups.cs
if errorlevel 1 exit /b 1
