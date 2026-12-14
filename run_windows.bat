@echo off
REM Executa o Fluxa direto do codigo-fonte (sem gerar .exe)
cd /d "%~dp0"
if not exist .venv ( py -3 -m venv .venv || python -m venv .venv )
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt
start "" pythonw run_fluxa.py %*
