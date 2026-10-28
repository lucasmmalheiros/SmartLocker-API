@echo off
REM Script de inicialização da API Smart Locker para ambiente Windows
echo Iniciando Smart Locker API no Windows...
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
pause