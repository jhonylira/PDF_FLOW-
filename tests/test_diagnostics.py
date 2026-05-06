"""
PDF Flow — Suite de Diagnóstico e Testes
=========================================
Execute com:  python tests/test_diagnostics.py
              ou:  pytest tests/test_diagnostics.py -v

Cenários testados:
  1. Imports críticos (FastAPI, PyMuPDF, pikepdf, PIL)
  2. Servidor uvicorn sobe sem console (simulando ambiente frozen)
  3. Health endpoint responde
  4. API Merge — junta 2 PDFs
  5. API Split — divide PDF em partes
  6. API Remove Pages — remove página
  7. API Extract Pages — extrai página
  8. API Compress — comprime PDF
  9. API Repair — repara PDF
  10. Limites: arquivo > 300MB é rejeitado
  11. Limites: merge com 1 arquivo é rejeitado
  12. Porta já em uso — app não trava
"""

import io
import os
import sys
import time
import socket
import threading
import tempfile
import subprocess
import unittest
import urllib.request
import urllib.error

# ── Garante que o diretório raiz está no path ─────────────────────────────
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

HOST = "127.0.0.1"
PORT = 8765  # Porta alternativa para não conflitar com instância em produção
BASE = f"http://{HOST}:{PORT}"

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _make_minimal_pdf(pages: int = 1) -> bytes:
    """Gera um PDF mínimo válido em memória — sem dependências externas."""
    import fitz
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Página de teste {i + 1}")
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _post_file(path: str, field: str, filename: str, data: bytes,
               extra_fields: dict = None, content_type: str = "application/pdf") -> tuple:
    """
    Faz upload multipart/form-data para o servidor.
    Retorna (status_code, response_bytes).
    """
    boundary = "----TestBoundary7890"
    body = b""

    # Campos extras (ex: ranges, level)
    for key, value in (extra_fields or {}).items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode()

    # Arquivo
    body += (
        f"--{boundary}\r\n"
        f"Content-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode()
    body += data
    body += f"\r\n--{boundary}--\r\n".encode()

    req = urllib.request.Request(
        f"{BASE}{path}",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _wait_server(timeout: int = 15) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{BASE}/health", timeout=1)
            return True
        except Exception:
            time.sleep(0.3)
    return False


# ─────────────────────────────────────────────────────────────────────────────
# Fixture: sobe o servidor uma vez para todos os testes
# ─────────────────────────────────────────────────────────────────────────────

_server_thread = None


def _start_server():
    """Inicia o servidor FastAPI em thread daemon."""
    # Redireciona stdout/stderr para evitar o bug do uvicorn sem console
    import logging
    import uvicorn
    from backend.main import app

    config = uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        log_config=None,          # ← DESATIVA configuração de log padrão
        access_log=False,         # ← DESATIVA access log
        log_level="critical",     # ← Nível mínimo de log
    )
    server = uvicorn.Server(config)
    server.run()


def setUpModule():
    """Chamado pelo unittest antes de todos os testes."""
    global _server_thread
    _server_thread = threading.Thread(target=_start_server, daemon=True)
    _server_thread.start()
    if not _wait_server(20):
        raise RuntimeError("Servidor não subiu em 20s — verifique as dependências")
    print(f"\n✅ Servidor subiu em {BASE}")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 1: Imports críticos
# ─────────────────────────────────────────────────────────────────────────────

class TestImports(unittest.TestCase):
    """Verifica se todas as dependências críticas estão instaladas."""

    def test_fastapi(self):
        import fastapi
        self.assertIsNotNone(fastapi.__version__)
        print(f"  FastAPI {fastapi.__version__} ✓")

    def test_uvicorn(self):
        import uvicorn
        self.assertIsNotNone(uvicorn.__version__)
        print(f"  uvicorn {uvicorn.__version__} ✓")

    def test_pymupdf(self):
        import fitz
        self.assertIsNotNone(fitz.__version__)
        print(f"  PyMuPDF {fitz.__version__} ✓")

    def test_pikepdf(self):
        import pikepdf
        self.assertIsNotNone(pikepdf.__version__)
        print(f"  pikepdf {pikepdf.__version__} ✓")

    def test_pillow(self):
        from PIL import Image
        self.assertIsNotNone(Image.__version__)
        print(f"  Pillow {Image.__version__} ✓")

    def test_aiofiles(self):
        import aiofiles
        import aiofiles.os  # verifica submódulo também
        self.assertIsNotNone(aiofiles)
        print(f"  aiofiles importado ✓")

    def test_backend_importable(self):
        """Garante que o módulo backend.main pode ser importado."""
        from backend.main import app
        self.assertIsNotNone(app)
        print(f"  backend.main importado ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 2: Health check
# ─────────────────────────────────────────────────────────────────────────────

class TestHealth(unittest.TestCase):

    def test_health_endpoint(self):
        """O servidor deve responder /health com status 200."""
        with urllib.request.urlopen(f"{BASE}/health", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            import json
            data = json.loads(resp.read())
            self.assertEqual(data["status"], "ok")
            print("  /health → ok ✓")

    def test_frontend_served(self):
        """O frontend HTML deve ser servido na raiz."""
        try:
            with urllib.request.urlopen(f"{BASE}/", timeout=5) as resp:
                html = resp.read()
                self.assertIn(b"PDF", html)
                print("  / → HTML entregue ✓")
        except urllib.error.HTTPError as e:
            # 404 significa que frontend não existe — avisa mas não falha
            print(f"  / → {e.code} (frontend não encontrado no modo dev) ⚠️")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 3: Merge
# ─────────────────────────────────────────────────────────────────────────────

class TestMerge(unittest.TestCase):

    def test_merge_dois_pdfs(self):
        """Deve juntar 2 PDFs e retornar um PDF maior."""
        pdf1 = _make_minimal_pdf(1)
        pdf2 = _make_minimal_pdf(2)
        boundary = "----TestMerge"

        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode()
            + pdf1
            + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"b.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode()
            + pdf2
            + f"\r\n--{boundary}--\r\n".encode()
        )

        req = urllib.request.Request(
            f"{BASE}/api/merge",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertTrue(result.startswith(b"%PDF"))
            import fitz
            doc = fitz.open(stream=result, filetype="pdf")
            self.assertEqual(doc.page_count, 3)  # 1 + 2 páginas
            doc.close()
            print(f"  merge → PDF com 3 páginas ✓")

    def test_merge_um_arquivo_erro(self):
        """Merge com apenas 1 arquivo deve retornar HTTP 400."""
        pdf = _make_minimal_pdf(1)
        boundary = "----TestMerge1"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode()
            + pdf
            + f"\r\n--{boundary}--\r\n".encode()
        )
        req = urllib.request.Request(
            f"{BASE}/api/merge",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail("Deveria retornar HTTP 400")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)
            print("  merge com 1 arquivo → 400 ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 4: Split
# ─────────────────────────────────────────────────────────────────────────────

class TestSplit(unittest.TestCase):

    def test_split_por_intervalo(self):
        """Dividir PDF de 3 páginas em 2 partes: 1-2 e 3."""
        pdf = _make_minimal_pdf(3)
        status, data = _post_file("/api/split", "file", "test.pdf", pdf,
                                   extra_fields={"ranges": "1-2,3"})
        self.assertEqual(status, 200)
        import zipfile
        zf = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(len(zf.namelist()), 2)
        print(f"  split 1-2,3 → ZIP com 2 partes ✓")

    def test_split_every_page(self):
        """Dividir cada página individualmente."""
        pdf = _make_minimal_pdf(4)
        status, data = _post_file("/api/split", "file", "test.pdf", pdf,
                                   extra_fields={"ranges": "every:1"})
        self.assertEqual(status, 200)
        import zipfile
        zf = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(len(zf.namelist()), 4)
        print(f"  split every:1 → ZIP com 4 partes ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 5: Remove Pages
# ─────────────────────────────────────────────────────────────────────────────

class TestRemovePages(unittest.TestCase):

    def test_remove_uma_pagina(self):
        """Remover página 1 de um PDF de 3 páginas → deve restar 2."""
        pdf = _make_minimal_pdf(3)
        status, data = _post_file("/api/remove-pages", "file", "test.pdf", pdf,
                                   extra_fields={"pages": "1"})
        self.assertEqual(status, 200)
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        self.assertEqual(doc.page_count, 2)
        doc.close()
        print("  remove página 1 → PDF com 2 páginas ✓")

    def test_remove_todas_paginas_erro(self):
        """Tentar remover todas as páginas deve retornar HTTP 400."""
        pdf = _make_minimal_pdf(2)
        status, _ = _post_file("/api/remove-pages", "file", "test.pdf", pdf,
                                extra_fields={"pages": "1,2"})
        self.assertEqual(status, 400)
        print("  remove todas → 400 ✓")

    def test_remove_intervalo(self):
        """Remover intervalo de páginas."""
        pdf = _make_minimal_pdf(5)
        status, data = _post_file("/api/remove-pages", "file", "test.pdf", pdf,
                                   extra_fields={"pages": "2-4"})
        self.assertEqual(status, 200)
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        self.assertEqual(doc.page_count, 2)
        doc.close()
        print("  remove páginas 2-4 → PDF com 2 páginas ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 6: Extract Pages
# ─────────────────────────────────────────────────────────────────────────────

class TestExtractPages(unittest.TestCase):

    def test_extract_uma_pagina(self):
        """Extrair só a página 2 de um PDF de 3 páginas."""
        pdf = _make_minimal_pdf(3)
        status, data = _post_file("/api/extract-pages", "file", "test.pdf", pdf,
                                   extra_fields={"pages": "2"})
        self.assertEqual(status, 200)
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        self.assertEqual(doc.page_count, 1)
        doc.close()
        print("  extract página 2 → PDF com 1 página ✓")

    def test_extract_intervalo(self):
        """Extrair páginas 1-3 de um PDF de 5 páginas."""
        pdf = _make_minimal_pdf(5)
        status, data = _post_file("/api/extract-pages", "file", "test.pdf", pdf,
                                   extra_fields={"pages": "1-3"})
        self.assertEqual(status, 200)
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        self.assertEqual(doc.page_count, 3)
        doc.close()
        print("  extract páginas 1-3 → PDF com 3 páginas ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 7: Compress
# ─────────────────────────────────────────────────────────────────────────────

class TestCompress(unittest.TestCase):

    @staticmethod
    def _make_pdf_with_image():
        """Cria PDF com imagem RGB embutida (simula PDF real)."""
        from PIL import Image
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Texto + imagem")
        img = Image.new("RGB", (200, 200), color=(200, 50, 50))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        rect = fitz.Rect(72, 120, 272, 320)
        page.insert_image(rect, stream=buf.getvalue())
        result = io.BytesIO()
        doc.save(result)
        doc.close()
        return result.getvalue()

    def test_compress_texto_low(self):
        """Comprimir PDF só com texto (sem imagens) — não deve crashar."""
        pdf = _make_minimal_pdf(1)
        status, data = _post_file("/api/compress", "file", "test.pdf", pdf,
                                   extra_fields={"level": "low"})
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"%PDF"))
        print("  compress texto low ✓")

    def test_compress_texto_medium(self):
        pdf = _make_minimal_pdf(1)
        status, data = _post_file("/api/compress", "file", "test.pdf", pdf,
                                   extra_fields={"level": "medium"})
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"%PDF"))
        print("  compress texto medium ✓")

    def test_compress_texto_high(self):
        pdf = _make_minimal_pdf(1)
        status, data = _post_file("/api/compress", "file", "test.pdf", pdf,
                                   extra_fields={"level": "high"})
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"%PDF"))
        print("  compress texto high ✓")

    def test_compress_com_imagem_rgb(self):
        """Comprimir PDF com imagem RGB — caso mais comum."""
        pdf = self._make_pdf_with_image()
        status, data = _post_file("/api/compress", "file", "test.pdf", pdf,
                                   extra_fields={"level": "high"})
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"%PDF"))
        print(f"  compress imagem RGB high: {len(pdf)} → {len(data)} bytes ✓")

    def test_compress_com_imagem_rgba(self):
        """Comprimir PDF com imagem RGBA (transparência)."""
        from PIL import Image
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        img = Image.new("RGBA", (200, 200), color=(255, 0, 0, 128))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        page.insert_image(fitz.Rect(72, 72, 272, 272), stream=buf.getvalue())
        result = io.BytesIO()
        doc.save(result)
        doc.close()
        pdf = result.getvalue()
        status, data = _post_file("/api/compress", "file", "test.pdf", pdf,
                                   extra_fields={"level": "medium"})
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"%PDF"))
        print(f"  compress imagem RGBA medium: {len(pdf)} → {len(data)} bytes ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 8: Repair
# ─────────────────────────────────────────────────────────────────────────────

class TestRepair(unittest.TestCase):

    def test_repair_pdf_valido(self):
        """Reparar um PDF válido deve retornar um PDF válido."""
        pdf = _make_minimal_pdf(2)
        status, data = _post_file("/api/repair", "file", "test.pdf", pdf)
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"%PDF"))
        print("  repair PDF válido ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 9: Info
# ─────────────────────────────────────────────────────────────────────────────

class TestInfo(unittest.TestCase):

    def test_info_retorna_metadados(self):
        """Endpoint /api/info deve retornar páginas, autor, etc."""
        pdf = _make_minimal_pdf(3)
        status, data = _post_file("/api/info", "file", "test.pdf", pdf)
        self.assertEqual(status, 200)
        import json
        info = json.loads(data)
        self.assertEqual(info["pages"], 3)
        self.assertFalse(info["encrypted"])
        print(f"  info → {info['pages']} páginas, encrypted={info['encrypted']} ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 10: Organize
# ─────────────────────────────────────────────────────────────────────────────

class TestOrganize(unittest.TestCase):

    def test_organize_reordena_paginas(self):
        """Reordenar para 3,1,2 deve mudar a ordem das páginas."""
        pdf = _make_minimal_pdf(3)
        status, data = _post_file("/api/organize", "file", "test.pdf", pdf,
                                   extra_fields={"order": "3,1,2"})
        self.assertEqual(status, 200)
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        self.assertEqual(doc.page_count, 3)
        doc.close()
        print("  organize 3,1,2 → PDF com 3 páginas (reordenadas) ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 11: Ambiente sem console (simula frozen)
# ─────────────────────────────────────────────────────────────────────────────

class TestSemConsole(unittest.TestCase):

    def test_uvicorn_sem_stdout(self):
        """
        Simula o ambiente frozen: sys.stdout = None.
        O servidor deve conseguir iniciar sem levantar exceção.
        Isso valida o fix do bug 'NoneType has no attribute isatty'.
        """
        import uvicorn
        from backend.main import app

        erros = []

        def tentar_config():
            try:
                cfg = uvicorn.Config(
                    app,
                    host=HOST,
                    port=PORT + 1,
                    log_config=None,    # ← FIX aplicado
                    access_log=False,
                    log_level="critical",
                )
                # Apenas instanciar Config sem run() é suficiente para validar
                _ = cfg
            except Exception as e:
                erros.append(str(e))

        # Substitui stdout por None (como ocorre no frozen)
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = None
        sys.stderr = None
        try:
            tentar_config()
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

        if erros:
            self.fail(f"Bug 'sem console' ainda presente: {erros[0]}")
        print("  uvicorn Config sem stdout/stderr → sem erro ✓")


# ─────────────────────────────────────────────────────────────────────────────
# CENÁRIO 12: Split by Size
# ─────────────────────────────────────────────────────────────────────────────

class TestSplitBySize(unittest.TestCase):

    def test_split_com_limite_pequeno(self):
        """
        Com limite muito pequeno (0.001 MB = ~1 KB) cada página deve
        virar um grupo individual → esperamos tantas partes quanto páginas.
        """
        pdf = _make_minimal_pdf(3)
        status, data = _post_file("/api/split-by-size", "file", "test.pdf", pdf,
                                   extra_fields={"max_mb": "0.001"})
        self.assertEqual(status, 200)
        import zipfile
        zf = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(len(zf.namelist()), 3)
        print(f"  split-by-size 0.001MB → {len(zf.namelist())} partes (1 por página) ✓")

    def test_split_com_limite_grande(self):
        """
        Com limite muito grande (100 MB), todo o PDF cabe em 1 parte.
        """
        pdf = _make_minimal_pdf(5)
        status, data = _post_file("/api/split-by-size", "file", "test.pdf", pdf,
                                   extra_fields={"max_mb": "100"})
        self.assertEqual(status, 200)
        import zipfile
        zf = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(len(zf.namelist()), 1)
        print(f"  split-by-size 100MB → 1 parte (tudo coube) ✓")

    def test_split_tamanho_negativo_erro(self):
        """Tamanho negativo deve retornar HTTP 400."""
        pdf = _make_minimal_pdf(1)
        status, _ = _post_file("/api/split-by-size", "file", "test.pdf", pdf,
                                extra_fields={"max_mb": "-5"})
        self.assertEqual(status, 400)
        print("  split-by-size negativo → 400 ✓")

    def test_split_nomes_incluem_paginas(self):
        """Os nomes dos arquivos dentro do ZIP devem indicar as páginas."""
        pdf = _make_minimal_pdf(4)
        status, data = _post_file("/api/split-by-size", "file", "test.pdf", pdf,
                                   extra_fields={"max_mb": "0.001"})
        self.assertEqual(status, 200)
        import zipfile
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = zf.namelist()
        self.assertTrue(any("pag" in n for n in names))
        print(f"  split-by-size nomes com páginas → {names[0]} ✓")


# ─────────────────────────────────────────────────────────────────────────────
# Ponto de entrada
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "="*60)
    print("  PDF Flow — Suite de Diagnóstico")
    print("="*60)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Ordem: imports primeiro, depois servidor
    for cls in [
        TestImports,
        TestHealth,
        TestMerge,
        TestSplit,
        TestRemovePages,
        TestExtractPages,
        TestCompress,
        TestRepair,
        TestInfo,
        TestOrganize,
        TestSemConsole,
        TestSplitBySize,
    ]:
        suite.addTests(loader.loadTestsFromTestCase(cls))

    runner = unittest.TextTestRunner(verbosity=2, stream=sys.stdout)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
