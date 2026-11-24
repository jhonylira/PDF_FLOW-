# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec para PDF Flow.
Execute:  pyinstaller pdf_flow.spec
"""
import sys
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None

# ── DADOS A INCLUIR ───────────────────────────────────────────────────────
datas = [
    # Frontend (HTML/CSS/JS)
    ('frontend', 'frontend'),
]

# Arquivos de dados das bibliotecas PDF
datas += collect_data_files('fitz')
datas += collect_data_files('pikepdf')
datas += collect_data_files('PIL')
datas += collect_data_files('pdf2docx')
datas += collect_data_files('docx')

# ── IMPORTS OCULTOS ───────────────────────────────────────────────────────
hiddenimports = [
    # ── Módulo principal do app ────────────────────────────────────────────
    # OBRIGATÓRIO: garante que PyInstaller inclua o backend no .exe empacotado
    'backend',
    'backend.main',
    'backend.winsign',

    # FastAPI / Starlette
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.loops.asyncio',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.on',
    'starlette.routing',
    'starlette.staticfiles',
    'starlette.responses',
    'fastapi.staticfiles',
    'multipart',
    'multipart.multipart',
    'aiofiles',
    'aiofiles.os',
    # PDF
    'fitz',
    'fitz.fitz',
    'pikepdf',
    'pikepdf._core',
    'PIL',
    'PIL.Image',
    'PIL.ImageDraw',
    # OCR (opcional)
    'pytesseract',
    # Conversão PDF → Word
    'pdf2docx',
    'pdf2docx.converter',
    'docx',
    'fontTools',
    'fontTools.ttLib',
    'fire',
    'cv2',
    'numpy',
    # Tray
    'pystray',
    'pystray._win32',
]

# Assinatura digital (pyHanko usa imports dinâmicos → coleta todos os submódulos)
for _pkg in ('pyhanko', 'pyhanko_certvalidator', 'asn1crypto', 'cryptography', 'tzlocal'):
    hiddenimports += collect_submodules(_pkg)
datas += collect_data_files('pyhanko')
datas += collect_data_files('pyhanko_certvalidator')
datas += collect_data_files('tzdata')

# ── BINÁRIOS EXTRAS ───────────────────────────────────────────────────────
binaries = []
binaries += collect_dynamic_libs('fitz')

# ── ANÁLISE ───────────────────────────────────────────────────────────────
a = Analysis(
    ['app_launcher.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter', 'matplotlib', 'scipy',
        'pandas', 'jupyter', 'IPython',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='PDFFlow',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,          # Sem janela de console
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.ico',  # Gerado pelo build.bat
    version='version_info.txt',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='PDFFlow',
)
