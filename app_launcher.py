"""
PDF Flow — ponto de entrada do app Windows.
Inicia o servidor FastAPI em background, abre o browser e exibe tray icon.

FIX: uvicorn.run() recebe o objeto `app` diretamente (não como string),
pois no executável empacotado pelo PyInstaller a importação dinâmica
por string falha ('backend.main:app' não é resolvida).
"""
import sys
import os
import threading
import time
import webbrowser
import traceback
from pathlib import Path

# ── LOG DE ERROS (salvo em %TEMP%/pdfflow_error.log) ─────────────────────────
def _log_error(msg: str):
    """Grava erros em arquivo — útil para diagnóstico quando não há console."""
    import tempfile
    log_path = Path(tempfile.gettempdir()) / 'pdfflow_error.log'
    try:
        with open(log_path, 'a', encoding='utf-8') as f:
            import datetime
            f.write(f"[{datetime.datetime.now().isoformat()}] {msg}\n")
    except Exception:
        pass


# ── RESOURCE PATH (funciona tanto em dev quanto empacotado) ───────────────
def res(relative: str) -> str:
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
    return str(base / relative)


# Informa ao backend onde estão os arquivos estáticos
os.environ['PDFFLOW_FRONTEND'] = res('frontend')
os.environ['PDFFLOW_PACKED']   = '1'


# ── INICIAR SERVIDOR ──────────────────────────────────────────────────────
def _run_server():
    """
    Inicia o servidor FastAPI com uvicorn.

    IMPORTANTE: passamos o objeto `app` diretamente (não como string).
    Quando empacotado com PyInstaller, uvicorn.run('backend.main:app') falha
    porque a importação dinâmica por string não funciona em ambientes frozen.
    Ao importar diretamente e passar o objeto, o problema é contornado.
    """
    try:
        # Importação direta — funciona tanto em dev quanto empacotado
        from backend.main import app  # noqa: E402
        import uvicorn

        # ── FIX CRÍTICO: log_config=None ──────────────────────────────────
        # No executável empacotado com console=False, sys.stdout e sys.stderr
        # são None. O uvicorn usa dictConfig() que chama stream.isatty() →
        # AttributeError: 'NoneType' has no attribute 'isatty'.
        # Passando log_config=None desativamos completamente o setup de logging
        # do uvicorn, evitando o crash sem perder funcionalidade.
        # ──────────────────────────────────────────────────────────────────
        config = uvicorn.Config(
            app,
            host='127.0.0.1',
            port=8000,
            log_config=None,          # ← DESATIVA dictConfig (fix do crash)
            access_log=False,         # ← sem log de acesso
            log_level='critical',     # ← mínimo possível
            timeout_keep_alive=600,
        )
        server = uvicorn.Server(config)
        server.run()

    except Exception:
        _log_error(f'Erro ao iniciar servidor:\n{traceback.format_exc()}')


def wait_for_server(timeout=15) -> bool:
    import urllib.request
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=1)
            return True
        except Exception:
            time.sleep(0.3)
    return False


# ── CRIAR ÍCONE PROGRAMATICAMENTE ────────────────────────────────────────
def make_icon_image(size=64):
    from PIL import Image, ImageDraw

    img  = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    r    = size // 8

    # Fundo vermelho arredondado
    draw.rounded_rectangle([0, 0, size-1, size-1], radius=r*2, fill=(229, 37, 42, 255))

    # Ícone de página com dobra
    m  = size // 8
    pw = size - m * 3
    ph = int(pw * 1.3)
    px = m + m // 2
    py = (size - ph) // 2
    fold = pw // 3

    # Fundo da página
    draw.polygon([
        (px, py), (px + pw - fold, py),
        (px + pw, py + fold), (px + pw, py + ph),
        (px, py + ph)
    ], fill=(255, 255, 255, 230))

    # Triângulo de dobra
    draw.polygon([
        (px + pw - fold, py), (px + pw, py + fold),
        (px + pw - fold, py + fold)
    ], fill=(220, 220, 220, 200))

    # Linhas de texto simuladas
    lx = px + m // 2
    lw = pw - m
    lh = max(2, size // 20)
    for i, ratio in enumerate([.45, .55, .65, .75]):
        ly    = py + int(ph * ratio)
        width = lw if i < 3 else int(lw * .6)
        draw.rounded_rectangle([lx, ly, lx + width, ly + lh], radius=1, fill=(180, 40, 40, 200))

    return img


def make_tray_icon(size=22):
    """Ícone menor para a system tray."""
    return make_icon_image(size)


# ── GERAR ARQUIVO .ICO PARA O WINDOWS ────────────────────────────────────
def generate_ico(path: str):
    from PIL import Image
    imgs = [make_icon_image(s) for s in (16, 32, 48, 64, 256)]
    imgs[0].save(path, format='ICO', sizes=[(s, s) for s in (16, 32, 48, 64, 256)],
                 append_images=imgs[1:])


# ── TRAY ICON ─────────────────────────────────────────────────────────────
# A versão na URL faz o navegador tratar cada versão do app como uma página
# nova, ignorando HTML antigo guardado em cache após uma atualização.
APP_VERSION = '1.2.4'
APP_URL = f'http://127.0.0.1:8000/?v={APP_VERSION}'


def run_tray(icon_img):
    import pystray

    def on_open(icon, _):
        webbrowser.open(APP_URL)

    def on_quit(icon, _):
        icon.stop()
        os._exit(0)

    menu = pystray.Menu(
        pystray.MenuItem('Abrir PDF Flow', on_open, default=True),
        pystray.MenuItem('─────────────', lambda *_: None, enabled=False),
        pystray.MenuItem('Sair', on_quit),
    )

    tray = pystray.Icon('PDFFlow', icon_img, 'PDF Flow', menu)
    tray.run()


# ── MAIN ──────────────────────────────────────────────────────────────────
def main():
    _log_error('=== PDF Flow iniciando ===')

    # Inicia servidor em thread daemon
    t = threading.Thread(target=_run_server, daemon=True)
    t.start()

    # Aguarda o servidor subir
    ready = wait_for_server(timeout=30)  # aumentado para máquinas lentas

    if not ready:
        _log_error('Servidor NAO subiu em 30s — verifique pdfflow_error.log')
        # Abre o browser mesmo assim; pode aparecer página de erro do uvicorn

    # Abre o browser
    webbrowser.open(APP_URL)

    # Inicia tray icon (bloqueia até sair)
    try:
        icon_img = make_tray_icon(22)
        run_tray(icon_img)
    except Exception:
        # Fallback sem tray (ex: ambiente headless)
        _log_error(f'Tray icon falhou, aguardando thread:\n{traceback.format_exc()}')
        t.join()


if __name__ == '__main__':
    main()
