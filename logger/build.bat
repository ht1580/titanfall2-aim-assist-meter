@echo off
setlocal
if not defined VCVARS64 if exist "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -property installationPath`) do set "VCVARS64=%%i\VC\Auxiliary\Build\vcvars64.bat"
if not defined VCVARS64 (echo Set VCVARS64 to vcvars64.bat & exit /b 1)
call "%VCVARS64%" >nul
if errorlevel 1 exit /b 1
pushd "%~2"
if errorlevel 1 exit /b 1
cl /nologo /std:c++20 /O2 /MT /EHsc /W4 /WX /utf-8 /LD "%~dp0AAMeterLog.cpp" /Fe"%~1\AAMeterLog.dll" /link /NOLOGO /DYNAMICBASE /NXCOMPAT
set "result=%errorlevel%"
popd
exit /b %result%
