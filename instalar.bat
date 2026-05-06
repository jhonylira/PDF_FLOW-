@echo off
title PDF Flow — Instalacao
color 0B

echo =============================================
echo      PDF Flow — Instalacao de dependencias
echo =============================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado!
    echo        Baixe em: https://python.org/downloads
    echo        Marque "Add Python to PATH" na instalacao!
    pause
    exit /b 1
)

echo [OK] Python encontrado.

if exist "venv" (
    echo [INFO] Removendo ambiente virtual antigo...
    rmdir /s /q venv
)

echo [INFO] Criando ambiente virtual...
python -m venv venv

echo [INFO] Instalando pacotes (pode demorar alguns minutos)...
venv\Scripts\pip install --upgrade pip --quiet
venv\Scripts\pip install -r requirements.txt

echo.
echo =============================================
echo  [OK] Instalacao concluida!
echo  Execute start.bat para iniciar o servidor.
echo =============================================
echo.
pause
