@echo off
setlocal EnableDelayedExpansion
title PDF Flow — Build
color 0B

echo.
echo  =====================================================
echo    PDF Flow — Build do Instalador Windows
echo  =====================================================
echo.

:: ── Localizar Python ─────────────────────────────────────────────
set PYTHON=

py --version >nul 2>&1
if not errorlevel 1 set PYTHON=py

if "!PYTHON!"=="" (
    python --version >nul 2>&1
    if not errorlevel 1 set PYTHON=python
)

if "!PYTHON!"=="" (
    for %%p in (
        "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
        "C:\Python313\python.exe"
        "C:\Python312\python.exe"
        "C:\Python311\python.exe"
    ) do (
        if exist %%p set PYTHON=%%p
    )
)

if "!PYTHON!"=="" (
    echo [ERRO] Python nao encontrado. Instale em python.org
    echo        Marque "Add Python to PATH" na instalacao!
    pause & exit /b 1
)
echo [OK] Python: !PYTHON!

:: ── Ativar venv (cria se nao existir) ───────────────────────────
if not exist "venv\Scripts\activate.bat" (
    echo [1/6] Criando ambiente virtual...
    !PYTHON! -m venv venv
) else (
    echo [1/6] Ambiente virtual encontrado.
)
call venv\Scripts\activate.bat
echo [1/6] Instalando/atualizando dependencias do requirements.txt...
venv\Scripts\pip install -r requirements.txt --quiet

:: ── Instalar PyInstaller e pystray ──────────────────────────────
echo [2/6] Instalando PyInstaller e pystray...
venv\Scripts\pip install pyinstaller pystray --quiet

:: ── Gerar icone ─────────────────────────────────────────────────
echo [3/6] Gerando icone...
mkdir assets 2>nul
venv\Scripts\python generate_icon.py
if errorlevel 1 echo [AVISO] Icone padrao sera usado.

:: ── Limpar builds anteriores ────────────────────────────────────
echo [4/6] Limpando builds anteriores...
if exist "dist\PDFFlow" rmdir /s /q "dist\PDFFlow"
if exist "build\PDFFlow" rmdir /s /q "build\PDFFlow"

:: ── Rodar PyInstaller ────────────────────────────────────────────
echo [5/6] Empacotando com PyInstaller (3-8 min, aguarde)...
set PYI_WORK=%TEMP%\pdfflow_pyi_work
if exist "!PYI_WORK!" rmdir /s /q "!PYI_WORK!"
venv\Scripts\pyinstaller pdf_flow.spec --noconfirm --workpath "!PYI_WORK!"
set PYI_ERR=!ERRORLEVEL!
if exist "!PYI_WORK!" rmdir /s /q "!PYI_WORK!"
if not "!PYI_ERR!"=="0" (
    echo.
    echo [ERRO] PyInstaller falhou. Veja o log acima.
    pause & exit /b 1
)
echo [5/6] PyInstaller concluido!

:: ── Inno Setup ──────────────────────────────────────────────────
echo [6/6] Gerando instalador...
set INNO=

for %%p in (
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    "C:\Program Files\Inno Setup 6\ISCC.exe"
    "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
) do ( if exist %%p set INNO=%%p )

if "!INNO!"=="" (
    echo [AVISO] Inno Setup nao encontrado em Program Files.
    echo         Distribuicao como pasta em: dist\PDFFlow\
) else (
    !INNO! installer\installer.iss
    if errorlevel 1 (
        echo [ERRO] Inno Setup falhou.
    ) else (
        echo.
        echo  =====================================================
        echo   [OK] Instalador: dist\PDFFlow_Setup_v1.2.6.exe
        echo  =====================================================
        if exist "dist\PDFFlow" rmdir /s /q "dist\PDFFlow"
    )
)

echo.
echo  Build concluido! Pressione qualquer tecla para fechar.
pause
