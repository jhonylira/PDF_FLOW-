@echo off
title PDF Flow — Servidor
color 0A

echo =============================================
echo        PDF Flow — Iniciando servidor
echo =============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado. Instale em python.org
    pause
    exit /b 1
)

:: Check if venv exists
if not exist "venv\Scripts\activate.bat" (
    echo [INFO] Criando ambiente virtual...
    python -m venv venv
    echo [INFO] Instalando dependencias (aguarde)...
    venv\Scripts\pip install -r requirements.txt --quiet
    echo [OK] Dependencias instaladas!
    echo.
)

:: Activate venv
call venv\Scripts\activate.bat

:: Start server
echo [OK] Iniciando servidor na porta 8000...
echo [OK] Abra o navegador em: http://localhost:8000
echo.
echo Pressione Ctrl+C para parar o servidor.
echo.

cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload --timeout-keep-alive 600

pause
