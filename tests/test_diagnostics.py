"""
PDF Flow — Suíte Completa de Diagnóstico e Testes (100% Cobertura)
==================================================================
Execute com:  python tests/test_diagnostics.py
              ou:  pytest tests/test_diagnostics.py -v

Cobre todas as 16 ferramentas, todos os endpoints FastAPI, validações
criptográficas PAdES (pyHanko), limites de segurança (MAX_FILE_SIZE / senhas /
intervalos inválidos) e teste E2E de interface web via Chrome Headless (CDP).
"""

import asyncio
import base64
import datetime
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile

# ── Garante que o diretório raiz está no path e saída UTF-8 no Windows ─────
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

HOST = "127.0.0.1"


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


PORT = _pick_free_port()
BASE = f"http://{HOST}:{PORT}"


# ─────────────────────────────────────────────────────────────────────────────
# Helpers de PDF, Certificado e HTTP
# ─────────────────────────────────────────────────────────────────────────────

def _make_minimal_pdf(pages: int = 1, rotate: int = 0) -> bytes:
    """Gera um PDF válido em memória com texto único por página."""
    import fitz
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Página de teste {i + 1}")
        if rotate:
            page.set_rotation(rotate)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _make_test_pfx(password: str = "1234", expired: bool = False) -> tuple:
    """Gera um certificado digital X.509 + chave RSA em formato PKCS#12 (.pfx) em memória."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "PDF Flow Open Source Test"),
        x509.NameAttribute(NameOID.COMMON_NAME, "TESTE AUTOMATIZADO PDF FLOW:00000000000"),
    ])
    now = datetime.datetime.now(datetime.timezone.utc)
    if expired:
        not_before = now - datetime.timedelta(days=400)
        not_after = now - datetime.timedelta(days=10)
    else:
        not_before = now - datetime.timedelta(days=1)
        not_after = now + datetime.timedelta(days=365)

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    pfx_bytes = pkcs12.serialize_key_and_certificates(
        name=b"pdf-flow-test",
        key=key,
        cert=cert,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
    )
    return pfx_bytes, cert


def _post_multipart(path: str, files: list, extra_fields: dict = None, timeout: int = 45) -> tuple:
    """
    Envia requisição multipart/form-data com múltiplos arquivos/campos.
    `files`: lista de tuplas (field_name, filename, bytes_data, content_type)
    Retorna (status_code, response_bytes, headers_dict).
    """
    boundary = f"----PDFFlowTestBoundary{int(time.time() * 1000)}"
    chunks = []

    for key, value in (extra_fields or {}).items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )

    for field, filename, data, ctype in files:
        chunks.append(
            (
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
                f'Content-Type: {ctype}\r\n\r\n'
            ).encode("utf-8")
        )
        chunks.append(data)
        chunks.append(b"\r\n")

    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(chunks)

    req = urllib.request.Request(
        f"{BASE}{path}",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def _post_file(path: str, field: str, filename: str, data: bytes,
               extra_fields: dict = None, content_type: str = "application/pdf") -> tuple:
    status, body, _ = _post_multipart(
        path, [(field, filename, data, content_type)], extra_fields=extra_fields
    )
    return status, body


def _http_get(path: str, method: str = "GET") -> tuple:
    req = urllib.request.Request(f"{BASE}{path}", method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def _wait_server(timeout: int = 20) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{BASE}/health", timeout=1)
            return True
        except Exception:
            time.sleep(0.25)
    return False


# ─────────────────────────────────────────────────────────────────────────────
# Fixture Global: Servidor FastAPI + Certificado de Teste
# ─────────────────────────────────────────────────────────────────────────────

_server_thread = None
_TEST_PFX_BYTES = None
_TEST_CERT = None


def _start_server():
    import uvicorn
    from backend.main import app

    config = uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        log_config=None,
        access_log=False,
        log_level="critical",
    )
    uvicorn.Server(config).run()


def setUpModule():
    global _server_thread, _TEST_PFX_BYTES, _TEST_CERT
    _TEST_PFX_BYTES, _TEST_CERT = _make_test_pfx("1234")
    _server_thread = threading.Thread(target=_start_server, daemon=True)
    _server_thread.start()
    if not _wait_server(20):
        raise RuntimeError("Servidor não subiu em 20s — verifique as dependências")
    print(f"\n[OK] Servidor de testes ativo em {BASE}")


# ─────────────────────────────────────────────────────────────────────────────
# 1. IMPORTS & AMBIENTE FROZEN (SEM CONSOLE)
# ─────────────────────────────────────────────────────────────────────────────

class TestImportsAndFrozen(unittest.TestCase):
    """Verifica todas as bibliotecas críticas (incluindo criptografia, PAdES e Word)."""

    def test_all_critical_imports(self):
        import fastapi
        import uvicorn
        import fitz
        import pikepdf
        from PIL import Image
        import aiofiles
        import aiofiles.os
        import cryptography
        import importlib.metadata
        from pyhanko.sign import signers as pyhanko_signers
        import pdf2docx
        from backend import winsign
        from backend.main import app

        self.assertIsNotNone(fastapi.__version__)
        self.assertIsNotNone(uvicorn.__version__)
        self.assertIsNotNone(fitz.__version__)
        self.assertIsNotNone(pikepdf.__version__)
        self.assertIsNotNone(Image.__version__)
        self.assertIsNotNone(cryptography.__version__)
        self.assertIsNotNone(importlib.metadata.version("pyHanko"))
        self.assertIsNotNone(pyhanko_signers)
        self.assertIsNotNone(pdf2docx)
        self.assertIsNotNone(winsign)
        self.assertIsNotNone(app)

    def test_uvicorn_sem_stdout_frozen(self):
        """Simula executável PyInstaller --noconsole onde sys.stdout/stderr são None."""
        import uvicorn
        from backend.main import app

        old_out, old_err = sys.stdout, sys.stderr
        sys.stdout = None
        sys.stderr = None
        try:
            cfg = uvicorn.Config(
                app, host=HOST, port=PORT + 1,
                log_config=None, access_log=False, log_level="critical",
            )
            self.assertIsNotNone(cfg)
        finally:
            sys.stdout, sys.stderr = old_out, old_err


# ─────────────────────────────────────────────────────────────────────────────
# 2. HEALTH, FRONTEND & UTILITÁRIOS (/health, /, /api/info, /api/thumbnail, MAX_FILE_SIZE)
# ─────────────────────────────────────────────────────────────────────────────

class TestCoreAndLimits(unittest.TestCase):

    def test_health_and_frontend_static(self):
        st, raw, _ = _http_get("/health")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["status"], "ok")

        st_html, html, hdrs = _http_get("/")
        self.assertEqual(st_html, 200)
        self.assertIn(b"PDF Flow", html)
        self.assertIn("no-cache", hdrs.get("Cache-Control", hdrs.get("cache-control", "")))

    def test_info_and_thumbnail(self):
        pdf = _make_minimal_pdf(3)
        st, data = _post_file("/api/info", "file", "test.pdf", pdf)
        self.assertEqual(st, 200)
        info = json.loads(data)
        self.assertEqual(info["pages"], 3)
        self.assertFalse(info["encrypted"])

        st_th, jpg = _post_file("/api/thumbnail", "file", "test.pdf", pdf, extra_fields={"page": "2"})
        self.assertEqual(st_th, 200)
        self.assertTrue(jpg.startswith(b"\xff\xd8\xff"))  # Magic header JPEG

    def test_max_file_size_enforced_413(self):
        """Arquivos maiores que MAX_FILE_SIZE devem retornar HTTP 413 em upload normal e em /api/sign/prepare."""
        import backend.main as bm
        original_limit = bm.MAX_FILE_SIZE
        bm.MAX_FILE_SIZE = 512  # reduz temporariamente para 512 bytes no teste
        try:
            big_pdf = _make_minimal_pdf(3)
            self.assertGreater(len(big_pdf), 512)

            st1, _ = _post_file("/api/info", "file", "big.pdf", big_pdf)
            self.assertEqual(st1, 413)

            st2, _ = _post_file("/api/sign/prepare", "file", "big.pdf", big_pdf)
            self.assertEqual(st2, 413)
        finally:
            bm.MAX_FILE_SIZE = original_limit


# ─────────────────────────────────────────────────────────────────────────────
# 3. ORGANIZAR PDF (7 Ferramentas: Merge, Split, Split-by-Size, Remove, Extract, Organize, Rotate)
# ─────────────────────────────────────────────────────────────────────────────

class TestOrganizarTools(unittest.TestCase):

    def test_01_merge(self):
        import fitz
        pdf1 = _make_minimal_pdf(1)
        pdf2 = _make_minimal_pdf(2)
        st, res, _ = _post_multipart(
            "/api/merge",
            [
                ("files", "a.pdf", pdf1, "application/pdf"),
                ("files", "b.pdf", pdf2, "application/pdf"),
            ],
        )
        self.assertEqual(st, 200)
        with fitz.open(stream=res, filetype="pdf") as doc:
            self.assertEqual(doc.page_count, 3)

        # 1 arquivo só -> 400
        st_err, _, _ = _post_multipart("/api/merge", [("files", "a.pdf", pdf1, "application/pdf")])
        self.assertEqual(st_err, 400)

    def test_02_split(self):
        pdf = _make_minimal_pdf(4)
        st, data = _post_file("/api/split", "file", "t.pdf", pdf, extra_fields={"ranges": "1-2,3-4"})
        self.assertEqual(st, 200)
        self.assertEqual(len(zipfile.ZipFile(io.BytesIO(data)).namelist()), 2)

        st2, data2 = _post_file("/api/split", "file", "t.pdf", pdf, extra_fields={"ranges": "every:1"})
        self.assertEqual(st2, 200)
        self.assertEqual(len(zipfile.ZipFile(io.BytesIO(data2)).namelist()), 4)

        # Página fora do limite -> 400 limpo
        st_bad, _ = _post_file("/api/split", "file", "t.pdf", pdf, extra_fields={"ranges": "99"})
        self.assertEqual(st_bad, 400)

    def test_03_split_by_size(self):
        pdf = _make_minimal_pdf(3)
        st, data = _post_file("/api/split-by-size", "file", "t.pdf", pdf, extra_fields={"max_mb": "0.0005"})
        self.assertEqual(st, 200)
        zf = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(len(zf.namelist()), 3)

        st_big, data_big = _post_file("/api/split-by-size", "file", "t.pdf", pdf, extra_fields={"max_mb": "50"})
        self.assertEqual(st_big, 200)
        self.assertEqual(len(zipfile.ZipFile(io.BytesIO(data_big)).namelist()), 1)

        st_neg, _ = _post_file("/api/split-by-size", "file", "t.pdf", pdf, extra_fields={"max_mb": "-2"})
        self.assertEqual(st_neg, 400)

    def test_04_remove_pages(self):
        import fitz
        pdf = _make_minimal_pdf(4)
        st, data = _post_file("/api/remove-pages", "file", "t.pdf", pdf, extra_fields={"pages": "2-3"})
        self.assertEqual(st, 200)
        with fitz.open(stream=data, filetype="pdf") as doc:
            self.assertEqual(doc.page_count, 2)
            self.assertIn("Página de teste 1", doc[0].get_text())
            self.assertIn("Página de teste 4", doc[1].get_text())

        # Remover todas -> 400
        st_all, _ = _post_file("/api/remove-pages", "file", "t.pdf", _make_minimal_pdf(2), extra_fields={"pages": "1,2"})
        self.assertEqual(st_all, 400)

    def test_05_extract_pages(self):
        import fitz
        pdf = _make_minimal_pdf(4)
        st, data = _post_file("/api/extract-pages", "file", "t.pdf", pdf, extra_fields={"pages": "2,4"})
        self.assertEqual(st, 200)
        with fitz.open(stream=data, filetype="pdf") as doc:
            self.assertEqual(doc.page_count, 2)
            self.assertIn("Página de teste 2", doc[0].get_text())
            self.assertIn("Página de teste 4", doc[1].get_text())

        # Página inexistente -> 400
        st_bad, _ = _post_file("/api/extract-pages", "file", "t.pdf", pdf, extra_fields={"pages": "50"})
        self.assertEqual(st_bad, 400)

    def test_06_organize(self):
        import fitz
        pdf = _make_minimal_pdf(3)
        st, data = _post_file("/api/organize", "file", "t.pdf", pdf, extra_fields={"order": "3,1,2"})
        self.assertEqual(st, 200)
        with fitz.open(stream=data, filetype="pdf") as doc:
            self.assertEqual(doc.page_count, 3)
            self.assertIn("Página de teste 3", doc[0].get_text())
            self.assertIn("Página de teste 1", doc[1].get_text())
            self.assertIn("Página de teste 2", doc[2].get_text())

        st_bad, _ = _post_file("/api/organize", "file", "t.pdf", pdf, extra_fields={"order": "99,1"})
        self.assertEqual(st_bad, 400)

    def test_07_rotate(self):
        import fitz
        pdf = _make_minimal_pdf(3)
        st, data = _post_file("/api/rotate", "file", "t.pdf", pdf, extra_fields={"pages": "all", "angle": "90"})
        self.assertEqual(st, 200)
        with fitz.open(stream=data, filetype="pdf") as doc:
            self.assertEqual([p.rotation for p in doc], [90, 90, 90])

        st2, data2 = _post_file("/api/rotate", "file", "t.pdf", pdf, extra_fields={"pages": "2", "angle": "180"})
        self.assertEqual(st2, 200)
        with fitz.open(stream=data2, filetype="pdf") as doc:
            self.assertEqual([p.rotation for p in doc], [0, 180, 0])


# ─────────────────────────────────────────────────────────────────────────────
# 4. OTIMIZAR PDF (3 Ferramentas: Compress + Analyze + Stream, Repair, OCR)
# ─────────────────────────────────────────────────────────────────────────────

class TestOtimizarTools(unittest.TestCase):

    @staticmethod
    def _make_image_pdf(mode: str = "RGB") -> bytes:
        from PIL import Image
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 60), "Documento com imagem para compressão")
        color = (200, 60, 60, 140) if mode == "RGBA" else (200, 60, 60)
        img = Image.new(mode, (320, 320), color=color)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        page.insert_image(fitz.Rect(72, 90, 312, 330), stream=buf.getvalue())
        out = io.BytesIO()
        doc.save(out)
        doc.close()
        return out.getvalue()

    def test_08_gs_status_and_analyze(self):
        st_gs, raw_gs, _ = _http_get("/api/gs-status")
        self.assertEqual(st_gs, 200)
        self.assertIn("available", json.loads(raw_gs))

        pdf = self._make_image_pdf("RGB")
        st_an, raw_an = _post_file("/api/analyze", "file", "img.pdf", pdf)
        self.assertEqual(st_an, 200)
        an = json.loads(raw_an)
        self.assertEqual(an["pages"], 1)
        self.assertGreaterEqual(an["image_count"], 1)
        self.assertIn("medium", an["estimates"])

    def test_08_compress_modes_and_stream(self):
        pdf_rgb = self._make_image_pdf("RGB")
        pdf_rgba = self._make_image_pdf("RGBA")

        # Níveis + escala de cinza + motor PyMuPDF explícito
        for lvl in ("low", "medium", "high"):
            st, out = _post_file(
                "/api/compress", "file", "rgb.pdf", pdf_rgb,
                extra_fields={"level": lvl, "engine": "pymupdf"},
            )
            self.assertEqual(st, 200)
            self.assertTrue(out.startswith(b"%PDF"))

        st_gray, out_gray = _post_file(
            "/api/compress", "file", "rgba.pdf", pdf_rgba,
            extra_fields={"level": "medium", "grayscale": "true", "engine": "pymupdf"},
        )
        self.assertEqual(st_gray, 200)
        self.assertTrue(out_gray.startswith(b"%PDF"))

        # Modo tamanho-alvo direto
        st_tgt, out_tgt, hdrs = _post_multipart(
            "/api/compress",
            [("file", "rgb.pdf", pdf_rgb, "application/pdf")],
            extra_fields={"target_mb": "1.0", "priority": "balanced"},
        )
        self.assertEqual(st_tgt, 200)
        self.assertTrue(out_tgt.startswith(b"%PDF"))
        self.assertEqual(hdrs.get("X-Target-Met", hdrs.get("x-target-met")), "true")

        # Modo streaming NDJSON (/api/compress/stream -> /api/results/{id})
        st_str, raw_ndjson, _ = _post_multipart(
            "/api/compress/stream",
            [("file", "rgb.pdf", pdf_rgb, "application/pdf")],
            extra_fields={"target_mb": "1.0", "priority": "balanced"},
        )
        self.assertEqual(st_str, 200)
        events = [json.loads(line) for line in raw_ndjson.decode("utf-8").splitlines() if line.strip()]
        done_ev = next((e for e in events if e.get("event") == "done"), None)
        self.assertIsNotNone(done_ev)
        result_id = done_ev["result_id"]
        self.assertTrue(result_id)

        # 1º download retorna 200 e auto-deleta; 2º download retorna 404
        st_dl1, dl_bytes, _ = _http_get(f"/api/results/{result_id}")
        self.assertEqual(st_dl1, 200)
        self.assertTrue(dl_bytes.startswith(b"%PDF"))

        time.sleep(0.15)
        st_dl2, _, _ = _http_get(f"/api/results/{result_id}")
        self.assertEqual(st_dl2, 404)

    def test_09_repair(self):
        pdf = _make_minimal_pdf(2)
        st, out = _post_file("/api/repair", "file", "t.pdf", pdf)
        self.assertEqual(st, 200)
        self.assertTrue(out.startswith(b"%PDF"))

    def test_10_ocr(self):
        """Se Tesseract estiver instalado retorna 200 (PDF); se ausente retorna 503 amigável (nunca 500)."""
        from backend.main import _find_tesseract
        pdf = _make_minimal_pdf(1)
        st, body = _post_file("/api/ocr", "file", "scan.pdf", pdf, extra_fields={"lang": "por"})
        if _find_tesseract():
            self.assertEqual(st, 200)
            self.assertTrue(body.startswith(b"%PDF"))
        else:
            self.assertEqual(st, 503)
            err = json.loads(body)
            self.assertIn("Tesseract", err["detail"])


# ─────────────────────────────────────────────────────────────────────────────
# 5. CONVERTER PDF (2 Ferramentas: PDF → Imagens, PDF → Word)
# ─────────────────────────────────────────────────────────────────────────────

class TestConverterTools(unittest.TestCase):

    def test_11_pdf_to_images_jpg_and_png(self):
        pdf = _make_minimal_pdf(2)
        for fmt in ("jpg", "png"):
            st, zbytes = _post_file(
                "/api/to-images", "file", "t.pdf", pdf,
                extra_fields={"fmt": fmt, "dpi": "150"},
            )
            self.assertEqual(st, 200)
            zf = zipfile.ZipFile(io.BytesIO(zbytes))
            names = sorted(zf.namelist())
            self.assertEqual(names, [f"pagina_0001.{fmt}", f"pagina_0002.{fmt}"])

    def test_12_pdf_to_word(self):
        pdf = _make_minimal_pdf(2)
        st, docx_bytes = _post_file("/api/to-word", "file", "t.pdf", pdf)
        self.assertEqual(st, 200)
        # Um arquivo .docx válido é um pacote OpenXML (ZIP contendo word/document.xml)
        zf = zipfile.ZipFile(io.BytesIO(docx_bytes))
        self.assertIn("word/document.xml", zf.namelist())


# ─────────────────────────────────────────────────────────────────────────────
# 6. SEGURANÇA & ASSINATURA DIGITAL PAdES (4 Ferramentas: Protect, Unlock, Watermark, Sign)
# ─────────────────────────────────────────────────────────────────────────────

class TestSegurancaAndSignatureTools(unittest.TestCase):

    def test_13_14_protect_and_unlock(self):
        import fitz
        pdf = _make_minimal_pdf(2)
        st_p, enc_pdf = _post_file(
            "/api/protect", "file", "t.pdf", pdf,
            extra_fields={"password": "segredo123"},
        )
        self.assertEqual(st_p, 200)
        with fitz.open(stream=enc_pdf, filetype="pdf") as doc:
            self.assertTrue(doc.is_encrypted)

        # Senha errada -> 401
        st_wrong, _ = _post_file(
            "/api/unlock", "file", "enc.pdf", enc_pdf,
            extra_fields={"password": "errada"},
        )
        self.assertEqual(st_wrong, 401)

        # Senha correta -> 200 e PDF desencriptado
        st_ok, dec_pdf = _post_file(
            "/api/unlock", "file", "enc.pdf", enc_pdf,
            extra_fields={"password": "segredo123"},
        )
        self.assertEqual(st_ok, 200)
        with fitz.open(stream=dec_pdf, filetype="pdf") as doc:
            self.assertFalse(doc.is_encrypted)
            self.assertEqual(doc.page_count, 2)

    def test_15_watermark_diagonal_and_horizontal(self):
        """Testa marca d'água diagonal (45°, padrão da UI) e horizontal (0°)."""
        import fitz
        pdf = _make_minimal_pdf(2)

        for angle in ("45", "0"):
            st, out = _post_file(
                "/api/watermark", "file", "t.pdf", pdf,
                extra_fields={
                    "text": "CONFIDENCIAL",
                    "opacity": "0.2",
                    "angle": angle,
                    "color": "red",
                },
            )
            self.assertEqual(st, 200, f"Falhou marca d'água com angle={angle}")
            with fitz.open(stream=out, filetype="pdf") as doc:
                self.assertEqual(doc.page_count, 2)
                self.assertIn("CONFIDENCIAL", doc[0].get_text())
                self.assertIn("CONFIDENCIAL", doc[1].get_text())

    @staticmethod
    def _validate_pades_bytes(signed_bytes: bytes):
        """Valida criptograficamente a assinatura PAdES usando o validador oficial do pyHanko."""
        from asn1crypto import x509 as asn1_x509
        from cryptography.hazmat.primitives import serialization
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.diff_analysis import ModificationLevel
        from pyhanko.sign.validation import validate_pdf_signature
        from pyhanko_certvalidator import ValidationContext

        der = _TEST_CERT.public_bytes(serialization.Encoding.DER)
        root_asn1 = asn1_x509.Certificate.load(der)
        vc = ValidationContext(trust_roots=[root_asn1], allow_fetching=False)

        reader = PdfFileReader(io.BytesIO(signed_bytes), strict=False)
        sigs = reader.embedded_signatures
        assert len(sigs) == 1, f"Esperava 1 assinatura PAdES, encontrou {len(sigs)}"
        status = validate_pdf_signature(sigs[0], vc)
        assert status.bottom_line, f"Assinatura inválida: {status.pretty_print_details()}"
        assert status.intact and status.valid
        assert status.modification_level == ModificationLevel.NONE
        return status

    def test_16_win_certs_and_cert_info(self):
        st_w, raw_w, _ = _http_get("/api/win-certs")
        self.assertEqual(st_w, 200)
        wdata = json.loads(raw_w)
        self.assertIn("available", wdata)
        self.assertIsInstance(wdata["certs"], list)

        # /api/cert-info com senha correta
        st_ci, raw_ci = _post_file(
            "/api/cert-info", "certificate", "test.pfx", _TEST_PFX_BYTES,
            extra_fields={"cert_password": "1234"},
            content_type="application/x-pkcs12",
        )
        self.assertEqual(st_ci, 200)
        cinfo = json.loads(raw_ci)
        self.assertIn("TESTE AUTOMATIZADO PDF FLOW", cinfo["subject"])
        self.assertFalse(cinfo["expired"])

        # /api/cert-info com senha incorreta -> 401
        st_bad, _ = _post_file(
            "/api/cert-info", "certificate", "test.pfx", _TEST_PFX_BYTES,
            extra_fields={"cert_password": "errada"},
            content_type="application/x-pkcs12",
        )
        self.assertEqual(st_bad, 401)

    def test_16_prepare_preview_hq_and_discard(self):
        from PIL import Image
        pdf = _make_minimal_pdf(2)
        st, raw = _post_file("/api/sign/prepare", "file", "doc.pdf", pdf)
        self.assertEqual(st, 200)
        prep = json.loads(raw)
        doc_id = prep["doc_id"]
        self.assertEqual(len(prep["pages"]), 2)

        # Preview padrão vs HQ (2600px p/ zoom CAD em pranchas)
        st_p1, png1, _ = _http_get(f"/api/sign/preview/{doc_id}/1")
        st_p2, png2, _ = _http_get(f"/api/sign/preview/{doc_id}/1?hq=1")
        self.assertEqual(st_p1, 200)
        self.assertEqual(st_p2, 200)
        img1 = Image.open(io.BytesIO(png1))
        img2 = Image.open(io.BytesIO(png2))
        self.assertGreater(img2.width, img1.width)

        # Descartar documento -> próximo preview dá 404
        st_del, _, _ = _http_get(f"/api/sign/{doc_id}", method="DELETE")
        self.assertEqual(st_del, 200)
        st_404, _, _ = _http_get(f"/api/sign/preview/{doc_id}/1")
        self.assertEqual(st_404, 404)

    def test_16_sign_single_page_borderless_and_multi_page_batch(self):
        """Valida assinatura PAdES em página única, em lote ('Todas as páginas') sem borda, girada 90°, invisível e PDF com cabeçalho sujo."""
        import fitz
        import pikepdf

        # A) Assinatura em lote (all_pages=true) em PDF de 3 páginas
        pdf3 = _make_minimal_pdf(3)
        st_prep, raw_prep = _post_file("/api/sign/prepare", "file", "lote.pdf", pdf3)
        self.assertEqual(st_prep, 200)
        doc_id = json.loads(raw_prep)["doc_id"]

        st_sign, signed_batch, _ = _post_multipart(
            "/api/sign",
            [("certificate", "test.pfx", _TEST_PFX_BYTES, "application/x-pkcs12")],
            extra_fields={
                "doc_id": doc_id,
                "cert_password": "1234",
                "visible": "true",
                "all_pages": "true",
                "page": "1",
                "x": "0.60",
                "y": "0.82",
                "w": "0.32",
                "h": "0.09",
                "reason": "Projeto Executivo Aprovado",
                "location": "Jaraguá do Sul/SC",
            },
        )
        self.assertEqual(st_sign, 200)
        self._validate_pades_bytes(signed_batch)

        # Verifica anotações e ausência total de borda preta (/Border [0 0 0]) em todas as 3 páginas
        with pikepdf.open(io.BytesIO(signed_batch)) as pk:
            self.assertEqual(len(pk.pages), 3)
            for idx, pg in enumerate(pk.pages):
                annots = list(pg.get("/Annots", []))
                self.assertEqual(len(annots), 1, f"Página {idx + 1} deveria ter carimbo")
                annot = annots[0]
                if idx == 0:
                    self.assertEqual(str(annot.get("/FT")), "/Sig")
                else:
                    self.assertEqual(str(annot.get("/Subtype")), "/Stamp")
                    self.assertEqual(int(annot.get("/F")), 196)  # Print | ReadOnly | Locked
                    self.assertEqual([int(x) for x in annot.get("/Border")], [0, 0, 0])

        # B) Página rotacionada 90° + caixa pequena de carimbo CAD (1.5% x 1%)
        pdf_rot = _make_minimal_pdf(1, rotate=90)
        doc_id_rot = json.loads(_post_file("/api/sign/prepare", "file", "rot.pdf", pdf_rot)[1])["doc_id"]
        st_rot, signed_rot, _ = _post_multipart(
            "/api/sign",
            [("certificate", "test.pfx", _TEST_PFX_BYTES, "application/x-pkcs12")],
            extra_fields={
                "doc_id": doc_id_rot,
                "cert_password": "1234",
                "visible": "true",
                "all_pages": "false",
                "page": "1",
                "x": "0.85",
                "y": "0.92",
                "w": "0.015",
                "h": "0.010",
            },
        )
        self.assertEqual(st_rot, 200)
        self._validate_pades_bytes(signed_rot)

        # C) Assinatura invisível + PDF com cabeçalho malformado (\n\n%PDF-)
        dirty_pdf = b"\n\n   \r\n" + _make_minimal_pdf(1)
        doc_id_dirty = json.loads(_post_file("/api/sign/prepare", "file", "dirty.pdf", dirty_pdf)[1])["doc_id"]
        st_inv, signed_inv, _ = _post_multipart(
            "/api/sign",
            [("certificate", "test.pfx", _TEST_PFX_BYTES, "application/x-pkcs12")],
            extra_fields={
                "doc_id": doc_id_dirty,
                "cert_password": "1234",
                "visible": "false",
            },
        )
        self.assertEqual(st_inv, 200)
        self._validate_pades_bytes(signed_inv)

        # D) Certificado expirado deve ser recusado com HTTP 400
        exp_pfx, _ = _make_test_pfx("1234", expired=True)
        doc_id_exp = json.loads(_post_file("/api/sign/prepare", "file", "exp.pdf", _make_minimal_pdf(1))[1])["doc_id"]
        st_exp, _, _ = _post_multipart(
            "/api/sign",
            [("certificate", "exp.pfx", exp_pfx, "application/x-pkcs12")],
            extra_fields={"doc_id": doc_id_exp, "cert_password": "1234"},
        )
        self.assertEqual(st_exp, 400)


# ─────────────────────────────────────────────────────────────────────────────
# 7. TESTE E2E DE INTERFACE NO NAVEGADOR (CHROME HEADLESS + CDP)
# ─────────────────────────────────────────────────────────────────────────────

def _find_browser_exe():
    candidates = [
        shutil.which("chrome"),
        shutil.which("msedge"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return None


def _has_websockets():
    try:
        import websockets  # noqa: F401
        return True
    except ImportError:
        return False


@unittest.skipUnless(_find_browser_exe() and _has_websockets(), "Chrome/Edge ou biblioteca websockets não disponível para E2E")
class TestFrontendHeadlessBrowser(unittest.TestCase):
    """Abre a interface real no Chrome/Edge Headless, clica nos 16 cards, modais MIT e testa preview WYSIWYG + zoom CAD."""

    def test_all_16_modals_mit_footer_and_wysiwyg_signing_ui(self):
        import websockets

        browser_exe = _find_browser_exe()
        cdp_port = _pick_free_port()
        user_dir = tempfile.mkdtemp(prefix="pdfflow_cdp_")
        proc = subprocess.Popen(
            [
                browser_exe,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={user_dir}",
                f"--remote-debugging-port={cdp_port}",
                f"{BASE}/",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        try:
            # Aguarda endpoint CDP subir
            ws_url = None
            deadline = time.time() + 15
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=1) as r:
                        tabs = json.loads(r.read())
                        page_tab = next((t for t in tabs if t.get("type") == "page"), None)
                        if page_tab and page_tab.get("webSocketDebuggerUrl"):
                            ws_url = page_tab["webSocketDebuggerUrl"]
                            break
                except Exception:
                    time.sleep(0.25)
            self.assertIsNotNone(ws_url, "Chrome DevTools Protocol não respondeu")

            pdf_b64 = base64.b64encode(_make_minimal_pdf(3)).decode("ascii")
            pfx_b64 = base64.b64encode(_TEST_PFX_BYTES).decode("ascii")

            async def _run_cdp():
                js_exceptions = []
                msg_id = 0

                async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
                    async def send_cdp(method: str, params: dict = None):
                        nonlocal msg_id
                        msg_id += 1
                        cur_id = msg_id
                        await ws.send(json.dumps({"id": cur_id, "method": method, "params": params or {}}))
                        while True:
                            raw = json.loads(await ws.recv())
                            if raw.get("method") == "Runtime.exceptionThrown":
                                js_exceptions.append(raw["params"])
                            if raw.get("id") == cur_id:
                                return raw

                    async def eval_js(expr: str):
                        res = await send_cdp(
                            "Runtime.evaluate",
                            {"expression": expr, "awaitPromise": True, "returnByValue": True},
                        )
                        if "exceptionDetails" in res.get("result", {}):
                            raise AssertionError(f"Erro JS em '{expr[:80]}': {res['result']['exceptionDetails']}")
                        return res["result"]["result"].get("value")

                    await send_cdp("Runtime.enable")
                    await send_cdp("Page.enable")

                    # Aguarda DOM completo
                    for _ in range(40):
                        ready = await eval_js("document.readyState === 'complete' && document.querySelectorAll('.tool-card[data-tool]').length")
                        if ready == 16:
                            break
                        await asyncio.sleep(0.2)

                    # 1. Verifica todos os 16 cards e abertura dos 16 modais
                    tools = await eval_js("Array.from(document.querySelectorAll('.tool-card[data-tool]')).map(el => el.dataset.tool)")
                    self.assertEqual(
                        tools,
                        [
                            "merge", "split", "splitsize", "remove", "extract", "organize", "rotate",
                            "compress", "repair", "ocr",
                            "toimages", "toword",
                            "protect", "unlock", "watermark", "sign",
                        ],
                    )

                    for tool in tools:
                        diag = await eval_js(f"""
                            (() => {{
                                const el = document.querySelector('.tool-card[data-tool="{tool}"]');
                                let err = null;
                                try {{ el.click(); }} catch (e) {{ err = String(e.stack || e); }}
                                const isOpen = document.getElementById('modalOverlay').classList.contains('open');
                                const hasTitle = !!document.querySelector('#modalContent h2');
                                const html = document.getElementById('modalContent').innerHTML.slice(0, 120);
                                const info = {{ hasOnclick: typeof el?.onclick, typeofTools: typeof TOOLS, hasToolFn: typeof TOOLS?.["{tool}"], err }};
                                closeModal();
                                return {{ isOpen, hasTitle, html, info }};
                            }})()
                        """)
                        self.assertTrue(
                            diag["isOpen"] and diag["hasTitle"],
                            f"Modal '{tool}' falhou: {diag} | exceptions={js_exceptions}",
                        )

                    # 2. Verifica modais institucionais e Licença MIT
                    mit_check = await eval_js("""
                        (() => {
                            showAutor();
                            const a = document.getElementById('modalContent').textContent;
                            showFAQ();
                            const f = document.getElementById('modalContent').textContent;
                            showTermos();
                            const t = document.getElementById('modalContent').textContent;
                            closeModal();
                            return {
                                autorMit: a.includes('MIT'),
                                faqMit: f.includes('MIT') || f.includes('gratuito'),
                                termosMit: t.includes('Licença MIT'),
                            };
                        })()
                    """)
                    self.assertTrue(mit_check["autorMit"])
                    self.assertTrue(mit_check["faqMit"])
                    self.assertTrue(mit_check["termosMit"])

                    # 3. Fluxo completo de UI da Assinatura Digital (Upload PDF 3 págs -> Preview WYSIWYG -> Escopo Todas as páginas -> Zoom 400%)
                    sign_ui = await eval_js(f"""
                        (async () => {{
                            function b64ToFile(b64, name, mime) {{
                                const bin = atob(b64);
                                const arr = new Uint8Array(bin.length);
                                for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
                                return new File([arr], name, {{ type: mime }});
                            }}
                            document.querySelector('.tool-card[data-tool="sign"]').click();

                            const pdfInput = document.querySelector('#dz input[type="file"]');
                            const dtPdf = new DataTransfer();
                            dtPdf.items.add(b64ToFile("{pdf_b64}", "projeto_3pags.pdf", "application/pdf"));
                            pdfInput.files = dtPdf.files;
                            pdfInput.dispatchEvent(new Event('change', {{ bubbles: true }}));

                            // Aguarda imagem de preview carregar
                            for (let i = 0; i < 40; i++) {{
                                const img = document.getElementById('signImg');
                                const wrap = document.getElementById('signPreviewWrap');
                                if (img && img.complete && img.naturalWidth > 0 && wrap && !wrap.hidden) break;
                                await new Promise(r => setTimeout(r, 150));
                            }}

                            // Alterna para aba Arquivo .pfx e envia certificado + senha para popular preview WYSIWYG
                            document.querySelector('.cert-tabs [data-mode="pfx"]').click();
                            const pfxInput = document.querySelector('#dzCert input[type="file"]');
                            const dtPfx = new DataTransfer();
                            dtPfx.items.add(b64ToFile("{pfx_b64}", "teste.pfx", "application/x-pkcs12"));
                            pfxInput.files = dtPfx.files;
                            pfxInput.dispatchEvent(new Event('change', {{ bubbles: true }}));

                            const pwd = document.getElementById('certPass');
                            pwd.value = '1234';
                            pwd.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            await new Promise(r => setTimeout(r, 700));

                            // Alterna para 'Todas as páginas' e aplica zoom (+)
                            const allBtn = document.querySelector('#signScopeTabs [data-scope="all"]');
                            allBtn.click();
                            const zIn = document.getElementById('zmIn');
                            for (let k = 0; k < 5; k++) zIn.click();
                            await new Promise(r => setTimeout(r, 200));

                            const previewText = document.getElementById('signBoxPreview').innerText;
                            const zoomLabel = document.getElementById('zmReset').innerText;
                            const btnLabel = document.getElementById('btnGo').innerText;
                            const boxVisible = getComputedStyle(document.getElementById('signBox')).display !== 'none';
                            closeModal();
                            return {{ previewText, zoomLabel, btnLabel, boxVisible }};
                        }})()
                    """)

                    self.assertTrue(sign_ui["boxVisible"])
                    self.assertIn("Assinado digitalmente por:", sign_ui["previewText"])
                    self.assertIn("TESTE AUTOMATIZADO PDF FLOW", sign_ui["previewText"])
                    self.assertNotEqual(sign_ui["zoomLabel"], "100%")
                    self.assertIn("Assinar todas as páginas (3)", sign_ui["btnLabel"])
                    self.assertEqual(js_exceptions, [], f"Exceções JS detectadas: {js_exceptions}")

            asyncio.run(_run_cdp())
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
            shutil.rmtree(user_dir, ignore_errors=True)


# ─────────────────────────────────────────────────────────────────────────────
# Ponto de Entrada
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "=" * 68)
    print("  PDF Flow v1.2.6 — Suíte Completa 100% (API + PAdES + Chrome E2E)")
    print("=" * 68)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    for cls in [
        TestImportsAndFrozen,
        TestCoreAndLimits,
        TestOrganizarTools,
        TestOtimizarTools,
        TestConverterTools,
        TestSegurancaAndSignatureTools,
        TestFrontendHeadlessBrowser,
    ]:
        suite.addTests(loader.loadTestsFromTestCase(cls))

    runner = unittest.TextTestRunner(verbosity=2, stream=sys.stdout)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
