@echo off
rem Builds the Windows app and its installer. Run from the project folder.
setlocal
cd /d "%~dp0"
call .venv\Scripts\activate.bat || (echo Could not find the .venv folder. & exit /b 1)
python -m pip install --quiet pyinstaller || exit /b 1
echo Building the app (several minutes)...
pyinstaller packaging\dictation.spec --noconfirm || exit /b 1
echo Checking the build...
start "" /wait dist\Dictation\Dictation.exe --self-test "%~dp0dist\self-test.txt"
type dist\self-test.txt
findstr /c:"RESULT: all components loaded" dist\self-test.txt >nul || (echo The build is incomplete; see the report above. & exit /b 1)
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
  echo.
  echo The app is built in dist\Dictation. To also make an installer, install Inno Setup 6
  echo from https://jrsoftware.org/isdl.php and run this file again.
  exit /b 0
)
echo Building the installer (several minutes)...
"%ISCC%" /Q packaging\installer.iss || exit /b 1
echo.
echo Done: dist\DictationSetup.exe
