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
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
  echo.
  echo The app is built in dist\%FOLDER%. To also make an installer, install Inno Setup 6
  echo from https://jrsoftware.org/isdl.php and run this file again.
  exit /b 0
)
echo Building the installer (several minutes)...
"%ISCC%" /Q %ISSFLAG% packaging\installer.iss || exit /b 1
echo.
echo Done: dist\%SETUP%.exe
