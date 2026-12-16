@echo off
rem Builds the Windows app and its installer. Run from the project folder.
rem   build.bat             the one-computer edition  -> dist\DictationSetup.exe
rem   build.bat networked   the edition that can use a dictation server -> dist\DictationNetworkedSetup.exe
setlocal
cd /d "%~dp0"
set "DICTATION_EDITION=standalone"
set "FOLDER=Dictation"
set "SETUP=DictationSetup"
set "ISSFLAG="
if /i "%~1"=="networked" (
  set "DICTATION_EDITION=networked"
  set "FOLDER=DictationNetworked"
  set "SETUP=DictationNetworkedSetup"
  set "ISSFLAG=/DNetworked"
) else if not "%~1"=="" (
  echo Unknown edition "%~1". Use: build.bat   or   build.bat networked
  exit /b 1
)
call .venv\Scripts\activate.bat || (echo Could not find the .venv folder. & exit /b 1)
python -m pip install --quiet pyinstaller || exit /b 1
echo Building the %DICTATION_EDITION% edition (several minutes)...
pyinstaller packaging\dictation.spec --noconfirm || exit /b 1
echo Checking the build...
set "DICTATION_EDITION="
start "" /wait dist\%FOLDER%\Dictation.exe --self-test "%~dp0dist\self-test.txt"
type dist\self-test.txt
findstr /c:"RESULT: all components loaded" dist\self-test.txt >nul || (echo The build is incomplete; see the report above. & exit /b 1)
rem Find the Inno Setup compiler: the usual folders, a folder chosen at install
rem time (from the registry), or anywhere on the PATH. Versions 6 and 7.
set "ISCC="
call :try "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
call :try "%ProgramFiles%\Inno Setup 6\ISCC.exe"
call :try "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
call :try "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
call :try "%ProgramFiles%\Inno Setup 7\ISCC.exe"
call :try "%LocalAppData%\Programs\Inno Setup 7\ISCC.exe"
call :registry "HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1"
call :registry "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1"
call :registry "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1"
call :registry "HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1"
call :registry "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1"
call :registry "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1"
for /f "delims=" %%i in ('where ISCC.exe 2^>nul') do call :try "%%i"
if not defined ISCC goto :no_inno
echo Building the installer with "%ISCC%" (several minutes)...
"%ISCC%" /Q %ISSFLAG% packaging\installer.iss || exit /b 1
echo.
echo Done: dist\%SETUP%.exe
exit /b 0

:no_inno
echo.
echo The app is built in dist\%FOLDER%, but the Inno Setup compiler (ISCC.exe) was not found,
echo so no installer was made. Install Inno Setup from https://jrsoftware.org/isdl.php and run
echo this file again. If it is installed somewhere unusual, add its folder to PATH.
exit /b 0

:try
if not defined ISCC if exist "%~1" set "ISCC=%~1"
exit /b 0

:registry
for /f "tokens=2,*" %%a in ('reg query "%~1" /v InstallLocation 2^>nul ^| find "InstallLocation"') do call :try "%%bISCC.exe"
exit /b 0
