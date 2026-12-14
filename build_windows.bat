@echo off
REM ============================================================
REM  Fluxa - gera o executavel para Windows (dist\Fluxa\Fluxa.exe)
REM  Requisito: Python 3.10+ (64 bits) instalado - python.org
REM ============================================================
setlocal
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
echo [1/3] Criando ambiente virtual...
%PY% -m venv .venv || goto :erro
call .venv\Scripts\activate.bat
echo [2/3] Instalando dependencias (PySide6-Essentials, PyInstaller)...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt pyinstaller || goto :erro
echo [3/3] Gerando executavel...
pyinstaller --noconfirm Fluxa.spec || goto :erro
echo.
echo Pronto! Executavel em: %cd%\dist\Fluxa\Fluxa.exe
echo (a pasta dist\Fluxa inteira e portatil: copie para qualquer PC com Windows 64 bits)
set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if defined ISCC (
  echo [4/4] Gerando instalador...
  %ISCC% installer.iss && echo Instalador: %cd%\Output\Fluxa-Setup.exe
) else (
  echo Para gerar tambem o instalador Fluxa-Setup.exe, instale o Inno Setup 6 ^(gratis^) e rode este arquivo de novo.
)
pause
exit /b 0
:erro
echo.
echo Ocorreu um erro. Verifique se o Python 3.10+ esta instalado e com acesso a internet.
pause
exit /b 1
