import os
import uuid
import shutil
import asyncio
import tempfile
import zipfile
from pathlib import Path
from typing import List, Optional

import fitz  # PyMuPDF
import pikepdf
import aiofiles
from fastapi import FastAPI, File, UploadFile, Form, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="PDF Flow", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path(tempfile.gettempdir()) / "pdfflow"
UPLOAD_DIR.mkdir(exist_ok=True)

MAX_FILE_SIZE = 300 * 1024 * 1024  # 300MB


def cleanup_file(path: str):
    try:
        os.unlink(path)
    except Exception:
        pass


def cleanup_dir(path: str):
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


async def save_upload(file: UploadFile) -> Path:
    suffix = Path(file.filename).suffix or ".pdf"
    dest = UPLOAD_DIR / f"{uuid.uuid4()}{suffix}"
    async with aiofiles.open(dest, "wb") as f:
        while chunk := await file.read(1024 * 1024):  # 1MB chunks
            await f.write(chunk)
    return dest


@app.get("/health")
async def health():
    return {"status": "ok"}


# ── MERGE ─────────────────────────────────────────────────────────────────────
@app.post("/api/merge")
async def merge_pdfs(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
):
    if len(files) < 2:
        raise HTTPException(400, "Envie pelo menos 2 arquivos PDF")

    paths = []
    try:
        for f in files:
            paths.append(await save_upload(f))

        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
        merger = fitz.open()
        for p in paths:
            doc = fitz.open(str(p))
            merger.insert_pdf(doc)
            doc.close()
        merger.save(str(out_path), garbage=4, deflate=True)
        merger.close()

        for p in paths:
            background_tasks.add_task(cleanup_file, str(p))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(
            str(out_path),
            media_type="application/pdf",
            filename="merged.pdf",
            headers={"X-Filename": "merged.pdf"},
        )
    except Exception as e:
        for p in paths:
            cleanup_file(str(p))
        raise HTTPException(500, f"Erro ao juntar PDFs: {e}")


# ── SPLIT ─────────────────────────────────────────────────────────────────────
@app.post("/api/split")
async def split_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    ranges: str = Form(...),  # e.g. "1-3,4-6,7" or "every:1"
):
    src = await save_upload(file)
    try:
        doc = fitz.open(str(src))
        total = doc.page_count
        zip_path = UPLOAD_DIR / f"{uuid.uuid4()}.zip"
        out_files = []

        if ranges.startswith("every:"):
            step = int(ranges.split(":")[1])
            parts = []
            for start in range(0, total, step):
                end = min(start + step, total)
                parts.append(list(range(start, end)))
        else:
            parts = []
            for seg in ranges.split(","):
                seg = seg.strip()
                if "-" in seg:
                    a, b = seg.split("-")
                    parts.append(list(range(int(a) - 1, int(b))))
                else:
                    parts.append([int(seg) - 1])

        with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
            for i, pages in enumerate(parts, 1):
                out = fitz.open()
                out.insert_pdf(doc, from_page=pages[0], to_page=pages[-1])
                tmp = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
                out.save(str(tmp), garbage=4, deflate=True)
                out.close()
                out_files.append(tmp)
                zf.write(str(tmp), f"parte_{i}.pdf")

        doc.close()
        background_tasks.add_task(cleanup_file, str(src))
        for f in out_files:
            background_tasks.add_task(cleanup_file, str(f))
        background_tasks.add_task(cleanup_file, str(zip_path))

        return FileResponse(
            str(zip_path),
            media_type="application/zip",
            filename="dividido.zip",
        )
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao dividir PDF: {e}")


# ── REMOVE PAGES ──────────────────────────────────────────────────────────────
@app.post("/api/remove-pages")
async def remove_pages(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    pages: str = Form(...),  # comma-separated 1-based page numbers
):
    src = await save_upload(file)
    try:
        doc = fitz.open(str(src))
        total = doc.page_count
        to_remove = set()
        for p in pages.split(","):
            p = p.strip()
            if "-" in p:
                a, b = p.split("-")
                to_remove.update(range(int(a) - 1, int(b)))
            elif p:
                to_remove.add(int(p) - 1)

        keep = [i for i in range(total) if i not in to_remove]
        if not keep:
            raise HTTPException(400, "Não é possível remover todas as páginas")

        out = fitz.open()
        for i in keep:
            out.insert_pdf(doc, from_page=i, to_page=i)
        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
        out.save(str(out_path), garbage=4, deflate=True)
        out.close()
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="sem_paginas.pdf")
    except HTTPException:
        raise
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao remover páginas: {e}")


# ── EXTRACT PAGES ─────────────────────────────────────────────────────────────
@app.post("/api/extract-pages")
async def extract_pages(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    pages: str = Form(...),
):
    src = await save_upload(file)
    try:
        doc = fitz.open(str(src))
        to_extract = []
        for p in pages.split(","):
            p = p.strip()
            if "-" in p:
                a, b = p.split("-")
                to_extract.extend(range(int(a) - 1, int(b)))
            elif p:
                to_extract.append(int(p) - 1)

        out = fitz.open()
        for i in sorted(set(to_extract)):
            if 0 <= i < doc.page_count:
                out.insert_pdf(doc, from_page=i, to_page=i)

        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
        out.save(str(out_path), garbage=4, deflate=True)
        out.close()
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="extraidas.pdf")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao extrair páginas: {e}")


# ── ORGANIZE (REORDER) ────────────────────────────────────────────────────────
@app.post("/api/organize")
async def organize_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    order: str = Form(...),  # comma-separated 1-based new order
):
    src = await save_upload(file)
    try:
        doc = fitz.open(str(src))
        new_order = [int(p.strip()) - 1 for p in order.split(",")]

        out = fitz.open()
        for i in new_order:
            if 0 <= i < doc.page_count:
                out.insert_pdf(doc, from_page=i, to_page=i)

        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
        out.save(str(out_path), garbage=4, deflate=True)
        out.close()
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="organizado.pdf")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao organizar PDF: {e}")


# ── COMPRESS ──────────────────────────────────────────────────────────────────
@app.post("/api/compress")
async def compress_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    level: str = Form("medium"),  # low | medium | high
):
    src = await save_upload(file)
    try:
        image_quality = {"low": 85, "medium": 60, "high": 35}.get(level, 60)
        image_dpi = {"low": 150, "medium": 100, "high": 72}.get(level, 100)

        doc = fitz.open(str(src))
        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"

        for page in doc:
            for img in page.get_images(full=True):
                xref = img[0]
                base_img = doc.extract_image(xref)
                img_bytes = base_img["image"]
                img_ext = base_img["ext"]

                from PIL import Image
                import io
                pil_img = Image.open(io.BytesIO(img_bytes))

                # Convert to RGB if needed
                if pil_img.mode in ("RGBA", "P", "LA"):
                    bg = Image.new("RGB", pil_img.size, (255, 255, 255))
                    if pil_img.mode == "RGBA":
                        bg.paste(pil_img, mask=pil_img.split()[3])
                    else:
                        bg.paste(pil_img.convert("RGBA"), mask=pil_img.convert("RGBA").split()[3])
                    pil_img = bg
                elif pil_img.mode != "RGB":
                    pil_img = pil_img.convert("RGB")

                # Resize if too large
                w, h = pil_img.size
                scale = image_dpi / 150.0
                if scale < 1.0:
                    pil_img = pil_img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)

                buf = io.BytesIO()
                pil_img.save(buf, format="JPEG", quality=image_quality, optimize=True)
                buf.seek(0)
                doc.update_stream(xref, buf.read())

        doc.save(str(out_path), garbage=4, deflate=True, clean=True)
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="comprimido.pdf")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao comprimir PDF: {e}")


# ── REPAIR ────────────────────────────────────────────────────────────────────
@app.post("/api/repair")
async def repair_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    src = await save_upload(file)
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
    try:
        # Try pikepdf first (better at repairing)
        try:
            with pikepdf.open(str(src), allow_overwriting_input=False) as pdf:
                pdf.save(str(out_path))
        except Exception:
            # Fallback: PyMuPDF
            doc = fitz.open(str(src))
            doc.save(str(out_path), garbage=4, deflate=True, clean=True)
            doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="reparado.pdf")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao reparar PDF: {e}")


# ── OCR ───────────────────────────────────────────────────────────────────────
@app.post("/api/ocr")
async def ocr_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    lang: str = Form("por"),  # por | eng | por+eng
):
    src = await save_upload(file)
    try:
        import pytesseract
        from PIL import Image
        import io

        doc = fitz.open(str(src))
        out = fitz.open()

        for page_num in range(doc.page_count):
            page = doc[page_num]
            # Render at 200 DPI for good OCR accuracy
            mat = fitz.Matrix(200 / 72, 200 / 72)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img = Image.open(io.BytesIO(pix.tobytes("png")))

            # Get OCR text as PDF
            pdf_bytes = pytesseract.image_to_pdf_or_hocr(img, extension="pdf", lang=lang, config="--psm 3")
            ocr_page = fitz.open("pdf", pdf_bytes)
            out.insert_pdf(ocr_page)
            ocr_page.close()

        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
        out.save(str(out_path), garbage=4, deflate=True)
        out.close()
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="ocr.pdf")
    except ImportError:
        cleanup_file(str(src))
        raise HTTPException(503, "Tesseract não instalado. Instale via: choco install tesseract")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao aplicar OCR: {e}")


# ── PAGE INFO ─────────────────────────────────────────────────────────────────
@app.post("/api/info")
async def pdf_info(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    src = await save_upload(file)
    try:
        doc = fitz.open(str(src))
        info = {
            "pages": doc.page_count,
            "title": doc.metadata.get("title", ""),
            "author": doc.metadata.get("author", ""),
            "size_mb": round(os.path.getsize(str(src)) / (1024 * 1024), 2),
            "encrypted": doc.is_encrypted,
        }
        doc.close()
        background_tasks.add_task(cleanup_file, str(src))
        return JSONResponse(info)
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao ler PDF: {e}")


# ── THUMBNAIL ─────────────────────────────────────────────────────────────────
@app.post("/api/thumbnail")
async def get_thumbnail(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    page: int = Form(1),
):
    src = await save_upload(file)
    try:
        doc = fitz.open(str(src))
        pg = doc[min(page - 1, doc.page_count - 1)]
        mat = fitz.Matrix(0.5, 0.5)
        pix = pg.get_pixmap(matrix=mat, alpha=False)
        img_path = UPLOAD_DIR / f"{uuid.uuid4()}.jpg"
        pix.save(str(img_path))
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(img_path))

        return FileResponse(str(img_path), media_type="image/jpeg")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao gerar thumbnail: {e}")


# ── SPLIT BY SIZE ─────────────────────────────────────────────────────────────
@app.post("/api/split-by-size")
async def split_by_size(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    max_mb: float = Form(...),  # limite em MB (ex: 20, 25, 30)
):
    """
    Divide um PDF em grupos onde cada grupo não ultrapassa max_mb megabytes.

    Algoritmo:
      1. Abre o PDF original.
      2. Varre página a página, adicionando cada uma a um PDF temporário.
      3. Após cada adição, salva o PDF temporário e verifica o tamanho.
      4. Se ultrapassou o limite, remove a última página do grupo, salva o
         grupo anterior e começa um novo grupo com essa página.
      5. Se uma página sozinha já ultrapassa o limite, ela vira um grupo
         individual (não há como dividir uma página).
      6. Retorna um ZIP com todos os PDFs gerados.
    """
    if max_mb <= 0:
        raise HTTPException(400, "O tamanho máximo deve ser maior que 0 MB")

    max_bytes = int(max_mb * 1024 * 1024)
    src = await save_upload(file)

    try:
        doc = fitz.open(str(src))
        total = doc.page_count
        if total == 0:
            raise HTTPException(400, "O PDF não contém páginas")

        groups = []           # lista de listas de índices de página (0-based)
        current_pages = []    # páginas do grupo atual
        out_files = []        # paths dos PDFs temporários

        for page_idx in range(total):
            current_pages.append(page_idx)

            # Gera PDF temporário com as páginas do grupo atual para medir
            tmp_doc = fitz.open()
            for pidx in current_pages:
                tmp_doc.insert_pdf(doc, from_page=pidx, to_page=pidx)
            tmp_path = UPLOAD_DIR / f"{uuid.uuid4()}_measure.pdf"
            tmp_doc.save(str(tmp_path), garbage=4, deflate=True)
            tmp_doc.close()
            size = tmp_path.stat().st_size

            if size > max_bytes and len(current_pages) > 1:
                # Ultrapassou → remove a última página e fecha o grupo anterior
                cleanup_file(str(tmp_path))
                current_pages.pop()  # remove a página que causou overflow
                groups.append(current_pages)
                current_pages = [page_idx]  # inicia novo grupo com esta página
            else:
                # Cabe ou é página única (forçada) → continua
                cleanup_file(str(tmp_path))

        # Última parte pendente
        if current_pages:
            groups.append(current_pages)

        # Gera os PDFs finais e empacota no ZIP
        zip_path = UPLOAD_DIR / f"{uuid.uuid4()}.zip"
        with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
            for i, page_list in enumerate(groups, 1):
                part_doc = fitz.open()
                for pidx in page_list:
                    part_doc.insert_pdf(doc, from_page=pidx, to_page=pidx)
                part_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
                part_doc.save(str(part_path), garbage=4, deflate=True)
                part_doc.close()
                out_files.append(part_path)

                first = page_list[0] + 1
                last = page_list[-1] + 1
                fname = f"parte_{i}_pag{first}-{last}.pdf"
                zf.write(str(part_path), fname)

        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        for f in out_files:
            background_tasks.add_task(cleanup_file, str(f))
        background_tasks.add_task(cleanup_file, str(zip_path))

        return FileResponse(
            str(zip_path),
            media_type="application/zip",
            filename=f"dividido_max{int(max_mb)}mb.zip",
        )
    except HTTPException:
        cleanup_file(str(src))
        raise
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao dividir PDF por tamanho: {e}")


# ── STATIC FILES ──────────────────────────────────────────────────────────────
# Quando empacotado com PyInstaller, PDFFLOW_FRONTEND aponta para o dir correto
_frontend_env = os.environ.get('PDFFLOW_FRONTEND')
if _frontend_env and Path(_frontend_env).exists():
    frontend_dir = Path(_frontend_env)
else:
    frontend_dir = Path(__file__).parent.parent / "frontend"

if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="static")
