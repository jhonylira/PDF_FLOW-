import os
import re
import json
import uuid
import shutil
import asyncio
import tempfile
import zipfile
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

import fitz  # PyMuPDF
import pikepdf
import aiofiles
from fastapi import FastAPI, File, UploadFile, Form, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

def _winsign():
    """
    Importa o módulo winsign funcionando nos dois modos de execução:
      - app empacotado / testes:  backend.main  → "from backend import winsign"
      - start.bat (cd backend):   main          → "import winsign"
    """
    try:
        from backend import winsign
    except ImportError:
        import winsign  # type: ignore
    return winsign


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
    total = 0
    try:
        async with aiofiles.open(dest, "wb") as f:
            while chunk := await file.read(1024 * 1024):  # 1MB chunks
                total += len(chunk)
                if total > MAX_FILE_SIZE:
                    raise HTTPException(413, "O arquivo excede o limite máximo de 300 MB")
                await f.write(chunk)
    except Exception:
        cleanup_file(str(dest))
        raise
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

        try:
            if ranges.startswith("every:"):
                step = int(ranges.split(":")[1])
                if step < 1:
                    raise ValueError
                parts = []
                for start in range(0, total, step):
                    end = min(start + step, total)
                    parts.append(list(range(start, end)))
            else:
                parts = []
                for seg in ranges.split(","):
                    seg = seg.strip()
                    if not seg:
                        continue
                    if "-" in seg:
                        a_s, b_s = seg.split("-", 1)
                        a, b = int(a_s), int(b_s)
                        if a < 1 or b < a or b > total:
                            raise ValueError
                        parts.append(list(range(a - 1, b)))
                    else:
                        idx = int(seg)
                        if idx < 1 or idx > total:
                            raise ValueError
                        parts.append([idx - 1])
            if not parts:
                raise ValueError
        except ValueError:
            doc.close()
            raise HTTPException(400, f"Intervalo de páginas inválido (o PDF possui {total} página(s))")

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
    except HTTPException:
        cleanup_file(str(src))
        raise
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

        if out.page_count == 0:
            out.close()
            doc.close()
            raise HTTPException(400, f"Nenhuma página válida selecionada (o PDF possui {doc.page_count if not doc.is_closed else 0} página(s))")

        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
        out.save(str(out_path), garbage=4, deflate=True)
        out.close()
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="extraidas.pdf")
    except HTTPException:
        cleanup_file(str(src))
        raise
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
        try:
            new_order = [int(p.strip()) - 1 for p in order.split(",") if p.strip()]
        except ValueError:
            doc.close()
            raise HTTPException(400, "Ordem de páginas inválida")

        if not new_order or any(i < 0 or i >= doc.page_count for i in new_order):
            total = doc.page_count
            doc.close()
            raise HTTPException(400, f"Ordem de páginas fora do limite (1 a {total})")

        out = fitz.open()
        for i in new_order:
            out.insert_pdf(doc, from_page=i, to_page=i)

        out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
        out.save(str(out_path), garbage=4, deflate=True)
        out.close()
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(str(out_path), media_type="application/pdf", filename="organizado.pdf")
    except HTTPException:
        cleanup_file(str(src))
        raise
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao organizar PDF: {e}")


# ── COMPRESSION PROFILES ──────────────────────────────────────────────────────
COMPRESS_PROFILES = {
    "low":     {"quality": 75, "max_dpi": 200, "ratio": 0.65, "gs_setting": "/printer", "gs_dpi": 200},
    "medium":  {"quality": 50, "max_dpi": 120, "ratio": 0.40, "gs_setting": "/ebook",   "gs_dpi": 120},
    "high":    {"quality": 30, "max_dpi": 90,  "ratio": 0.20, "gs_setting": "/screen",  "gs_dpi": 90},
    "extreme": {"quality": 20, "max_dpi": 72,  "ratio": 0.10, "gs_setting": "/screen",  "gs_dpi": 72},
}


# ── GHOSTSCRIPT DETECTION ─────────────────────────────────────────────────────
_GS_CACHE = {"checked": False, "path": None, "version": None}

def _find_ghostscript() -> Optional[str]:
    """Locate Ghostscript console binary. Cached after first call."""
    if _GS_CACHE["checked"]:
        return _GS_CACHE["path"]
    _GS_CACHE["checked"] = True

    # 1. PATH lookups (Windows + POSIX names)
    for name in ("gswin64c", "gswin32c", "gs"):
        found = shutil.which(name)
        if found:
            _GS_CACHE["path"] = found
            return found

    # 2. Common Windows install dirs
    if os.name == "nt":
        candidates: List[Path] = []
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if not base:
                continue
            for sub in ("gs", "Programs/gs"):
                root = Path(base) / sub
                if root.exists():
                    for ver_dir in root.iterdir():
                        if ver_dir.is_dir():
                            for exe in ("gswin64c.exe", "gswin32c.exe"):
                                p = ver_dir / "bin" / exe
                                if p.exists():
                                    candidates.append(p)
        if candidates:
            # Prefer the most recently modified (latest install)
            candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            _GS_CACHE["path"] = str(candidates[0])
            return _GS_CACHE["path"]

    return None


def _gs_version(gs_path: str) -> Optional[str]:
    if _GS_CACHE["version"] is not None:
        return _GS_CACHE["version"]
    try:
        r = subprocess.run(
            [gs_path, "--version"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        v = (r.stdout or "").strip()
        _GS_CACHE["version"] = v or None
        return _GS_CACHE["version"]
    except Exception:
        return None


def _compress_with_ghostscript(
    gs_path: str,
    src: Path,
    dst: Path,
    level: str,
    grayscale: bool = False,
) -> Tuple[bool, str]:
    """Run Ghostscript pdfwrite. Returns (success, error_msg)."""
    prof = COMPRESS_PROFILES.get(level, COMPRESS_PROFILES["medium"])
    args = [
        gs_path,
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.5",
        f"-dPDFSETTINGS={prof['gs_setting']}",
        "-dNOPAUSE", "-dQUIET", "-dBATCH",
        "-dSAFER",
        # Force downsampling at the requested DPI
        "-dDownsampleColorImages=true",
        "-dDownsampleGrayImages=true",
        "-dDownsampleMonoImages=true",
        f"-dColorImageResolution={prof['gs_dpi']}",
        f"-dGrayImageResolution={prof['gs_dpi']}",
        f"-dMonoImageResolution={max(prof['gs_dpi'] * 2, 200)}",
        "-dColorImageDownsampleType=/Bicubic",
        "-dGrayImageDownsampleType=/Bicubic",
        "-dDetectDuplicateImages=true",
        "-dCompressFonts=true",
        "-dSubsetFonts=true",
    ]
    if grayscale:
        args += [
            "-sColorConversionStrategy=Gray",
            "-dProcessColorModel=/DeviceGray",
        ]
    args += [f"-sOutputFile={dst}", str(src)]

    try:
        r = subprocess.run(
            args,
            capture_output=True, text=True, timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if r.returncode != 0:
            return False, (r.stderr or r.stdout or "Ghostscript falhou").strip()[:300]
        if not dst.exists() or dst.stat().st_size == 0:
            return False, "Ghostscript não gerou saída"
        return True, ""
    except subprocess.TimeoutExpired:
        return False, "Ghostscript excedeu o tempo limite (5min)"
    except Exception as e:
        return False, str(e)


# ── GS STATUS ─────────────────────────────────────────────────────────────────
@app.get("/api/gs-status")
async def gs_status():
    gs = _find_ghostscript()
    if not gs:
        return {"available": False}
    return {
        "available": True,
        "path": gs,
        "version": _gs_version(gs),
    }


def _convert_for_jpeg(pil_img, grayscale=False):
    """Normalize image mode so it can be saved as JPEG."""
    from PIL import Image
    if pil_img.mode in ("RGBA", "LA"):
        bg = Image.new("RGB", pil_img.size, (255, 255, 255))
        bg.paste(pil_img, mask=pil_img.split()[-1])
        pil_img = bg
    elif pil_img.mode == "P":
        pil_img = pil_img.convert("RGBA")
        bg = Image.new("RGB", pil_img.size, (255, 255, 255))
        bg.paste(pil_img, mask=pil_img.split()[3])
        pil_img = bg
    elif pil_img.mode != "RGB":
        pil_img = pil_img.convert("RGB")
    if grayscale:
        pil_img = pil_img.convert("L")
    return pil_img


# ── ANALYZE (size estimate per level) ─────────────────────────────────────────
@app.post("/api/analyze")
async def analyze_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    src = await save_upload(file)
    try:
        total_bytes = os.path.getsize(str(src))
        doc = fitz.open(str(src))
        pages = doc.page_count

        image_bytes = 0
        image_count = 0
        max_dpi = 0
        seen = set()

        for page in doc:
            page_w_in = max(page.rect.width / 72.0, 0.01)
            page_h_in = max(page.rect.height / 72.0, 0.01)
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in seen:
                    continue
                seen.add(xref)
                try:
                    base = doc.extract_image(xref)
                except Exception:
                    continue
                image_count += 1
                image_bytes += len(base.get("image", b""))
                w, h = base.get("width", 0), base.get("height", 0)
                dpi = max(w / page_w_in, h / page_h_in)
                if dpi > max_dpi:
                    max_dpi = dpi

        doc.close()
        non_image = max(total_bytes - image_bytes, 0)

        # Better ratios when Ghostscript is available
        gs_available = _find_ghostscript() is not None
        nonimg_factor = 0.85 if gs_available else 0.95
        gs_image_bonus = 0.75 if gs_available else 1.0  # GS reduces images further

        estimates = {}
        for lvl, prof in COMPRESS_PROFILES.items():
            img_est = image_bytes * prof["ratio"] * gs_image_bonus
            est = int(non_image * nonimg_factor + img_est)
            est = min(est, total_bytes)
            estimates[lvl] = {
                "bytes": est,
                "saved_pct": round((1 - est / total_bytes) * 100) if total_bytes else 0,
            }

        background_tasks.add_task(cleanup_file, str(src))
        return JSONResponse({
            "pages": pages,
            "total_bytes": total_bytes,
            "image_count": image_count,
            "image_bytes": image_bytes,
            "non_image_bytes": non_image,
            "max_dpi": round(max_dpi),
            "engine": "ghostscript" if gs_available else "pymupdf",
            "estimates": estimates,
        })
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao analisar PDF: {e}")


# ── COMPRESSION HELPERS ──────────────────────────────────────────────────────
def _pymupdf_compress_pass(src: Path, dst: Path, quality: int, max_dpi: int, grayscale: bool):
    """Single PyMuPDF compression pass — re-encode embedded images only.
    Preserves text and vector content. Returns nothing; raises on failure."""
    from PIL import Image
    import io

    doc = fitz.open(str(src))
    try:
        doc.set_metadata({})
    except Exception:
        pass

    seen = set()
    for page in doc:
        page_w_in = max(page.rect.width / 72.0, 0.01)
        page_h_in = max(page.rect.height / 72.0, 0.01)
        for img in page.get_images(full=True):
            xref = img[0]
            if xref in seen:
                continue
            seen.add(xref)
            try:
                base = doc.extract_image(xref)
            except Exception:
                continue
            img_bytes = base.get("image", b"")
            w, h = base.get("width", 0), base.get("height", 0)
            if not img_bytes or w == 0 or h == 0:
                continue
            try:
                pil_img = Image.open(io.BytesIO(img_bytes))
            except Exception:
                continue
            pil_img = _convert_for_jpeg(pil_img, grayscale=grayscale)
            actual_dpi = max(w / page_w_in, h / page_h_in)
            if actual_dpi > max_dpi:
                scale = max_dpi / actual_dpi
                nw = max(int(w * scale), 1)
                nh = max(int(h * scale), 1)
                pil_img = pil_img.resize((nw, nh), Image.LANCZOS)
            buf = io.BytesIO()
            pil_img.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
            new_bytes = buf.getvalue()
            if len(new_bytes) < len(img_bytes):
                try:
                    doc.update_stream(xref, new_bytes)
                except Exception:
                    pass

    save_kwargs = dict(garbage=4, deflate=True, clean=True)
    try:
        doc.save(str(dst), **save_kwargs, deflate_images=True, deflate_fonts=True, linear=False)
    except TypeError:
        doc.save(str(dst), **save_kwargs)
    doc.close()


def _rasterize_pdf(src: Path, dst: Path, dpi: int, quality: int, grayscale: bool):
    """Rasterize each PDF page into a single JPEG embedded in a new PDF.
    Destroys text searchability — used only as last-resort for size targets."""
    from PIL import Image
    import io

    src_doc = fitz.open(str(src))
    out_doc = fitz.open()
    mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
    try:
        for page in src_doc:
            pix = page.get_pixmap(matrix=mat, alpha=False)
            mode = "L" if grayscale else "RGB"
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            if grayscale:
                img = img.convert("L")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
            buf.seek(0)
            new_page = out_doc.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(page.rect, stream=buf.getvalue())
        out_doc.save(str(dst), garbage=4, deflate=True, clean=True)
    finally:
        out_doc.close()
        src_doc.close()


# Profiles for target-size mode, ordered from softest (preserves most quality)
# to hardest (extreme size reduction). Each tuple: (quality, max_dpi, grayscale, raster_dpi or None).
_TARGET_PROFILES_TEXT = [   # priority="text" — only image re-encode, keep text intact
    (85, 200, False, None),
    (75, 150, False, None),
    (60, 120, False, None),
    (45, 100, False, None),
    (35, 90,  False, None),
    (25, 75,  False, None),
    (20, 60,  False, None),
]
_TARGET_PROFILES_BALANCED = _TARGET_PROFILES_TEXT + [
    (20, 60,  True,  None),   # color → grayscale
    (15, 50,  True,  None),
    (10, 40,  True,  None),
]
_TARGET_PROFILES_MINIMUM  = _TARGET_PROFILES_BALANCED + [
    (60, 120, False, 120),    # rasterize @120dpi
    (50, 100, False, 100),
    (40, 80,  False, 80),
    (35, 72,  True,  72),     # rasterize grayscale
    (25, 60,  True,  60),
]

_PRIORITY_PROFILES = {
    "text":     _TARGET_PROFILES_TEXT,
    "balanced": _TARGET_PROFILES_BALANCED,
    "minimum":  _TARGET_PROFILES_MINIMUM,
}


def _compress_to_target(src: Path, dst: Path, target_bytes: int, priority: str):
    """Iteratively compress until target met or profiles exhausted.
    Returns (final_size, attempts, profile_idx, target_met, rasterized)."""
    profiles = _PRIORITY_PROFILES.get(priority, _TARGET_PROFILES_BALANCED)
    attempts = 0
    last_size = None
    rasterized = False
    for idx, (q, dpi, gs_, raster_dpi) in enumerate(profiles):
        attempts += 1
        try:
            if raster_dpi is None:
                _pymupdf_compress_pass(src, dst, quality=q, max_dpi=dpi, grayscale=gs_)
                rasterized = False
            else:
                _rasterize_pdf(src, dst, dpi=raster_dpi, quality=q, grayscale=gs_)
                rasterized = True
        except Exception:
            continue
        if not dst.exists():
            continue
        size = dst.stat().st_size
        last_size = size
        if size <= target_bytes:
            return (size, attempts, idx, True, rasterized)
    # Exhausted profiles — return last attempt
    return (last_size or 0, attempts, len(profiles) - 1, False, rasterized)


# ── COMPRESS ──────────────────────────────────────────────────────────────────
@app.post("/api/compress")
async def compress_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    # Mode 1: by level (legacy)
    level: str = Form("medium"),       # low | medium | high | extreme
    grayscale: bool = Form(False),
    engine: str = Form("auto"),        # auto | ghostscript | pymupdf
    # Mode 2: by target size (new)
    target_mb: float = Form(0.0),      # 0 = ignore, >0 = iterative target mode
    priority: str = Form("balanced"),  # text | balanced | minimum
):
    src = await save_upload(file)
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"

    # ── Mode: target size (iterative) ─────────────────────────────────────
    if target_mb and target_mb > 0:
        target_bytes = int(target_mb * 1024 * 1024)
        try:
            size, attempts, prof_idx, met, rasterized = _compress_to_target(
                src, out_path, target_bytes, priority
            )
            if size == 0 or not out_path.exists():
                raise HTTPException(500, "Não foi possível comprimir o PDF.")

            original_size = os.path.getsize(str(src))
            background_tasks.add_task(cleanup_file, str(src))
            background_tasks.add_task(cleanup_file, str(out_path))

            return FileResponse(
                str(out_path),
                media_type="application/pdf",
                filename="comprimido.pdf",
                headers={
                    "X-Original-Size": str(original_size),
                    "X-Compressed-Size": str(size),
                    "X-Compression-Engine": "pymupdf",
                    "X-Compression-Attempts": str(attempts),
                    "X-Compression-Profile-Index": str(prof_idx),
                    "X-Target-Met": "true" if met else "false",
                    "X-Rasterized": "true" if rasterized else "false",
                    "Access-Control-Expose-Headers":
                        "X-Original-Size, X-Compressed-Size, X-Compression-Engine, "
                        "X-Compression-Attempts, X-Compression-Profile-Index, "
                        "X-Target-Met, X-Rasterized",
                },
            )
        except HTTPException:
            cleanup_file(str(src))
            raise
        except Exception as e:
            cleanup_file(str(src))
            raise HTTPException(500, f"Erro ao comprimir por tamanho-alvo: {e}")

    # ── Mode: by level — try Ghostscript first when available ─────────────
    used_engine = "pymupdf"
    if engine in ("auto", "ghostscript"):
        gs = _find_ghostscript()
        if gs:
            ok, err = _compress_with_ghostscript(gs, src, out_path, level, grayscale)
            if ok:
                used_engine = "ghostscript"
                original_size = os.path.getsize(str(src))
                compressed_size = os.path.getsize(str(out_path))
                background_tasks.add_task(cleanup_file, str(src))
                background_tasks.add_task(cleanup_file, str(out_path))
                return FileResponse(
                    str(out_path),
                    media_type="application/pdf",
                    filename="comprimido.pdf",
                    headers={
                        "X-Original-Size": str(original_size),
                        "X-Compressed-Size": str(compressed_size),
                        "X-Compression-Engine": used_engine,
                        "Access-Control-Expose-Headers": "X-Original-Size, X-Compressed-Size, X-Compression-Engine",
                    },
                )
            elif engine == "ghostscript":
                cleanup_file(str(src))
                raise HTTPException(500, f"Ghostscript falhou: {err}")
        elif engine == "ghostscript":
            cleanup_file(str(src))
            raise HTTPException(
                503,
                "Ghostscript não está instalado. Baixe em https://www.ghostscript.com/releases/gsdnld.html",
            )

    # ── Mode: by level — PyMuPDF (single pass) ────────────────────────────
    try:
        prof = COMPRESS_PROFILES.get(level, COMPRESS_PROFILES["medium"])
        _pymupdf_compress_pass(src, out_path, prof["quality"], prof["max_dpi"], grayscale)

        original_size = os.path.getsize(str(src))
        compressed_size = os.path.getsize(str(out_path))
        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))

        return FileResponse(
            str(out_path),
            media_type="application/pdf",
            filename="comprimido.pdf",
            headers={
                "X-Original-Size": str(original_size),
                "X-Compressed-Size": str(compressed_size),
                "X-Compression-Engine": used_engine,
                "Access-Control-Expose-Headers": "X-Original-Size, X-Compressed-Size, X-Compression-Engine",
            },
        )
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
def _find_tesseract() -> Optional[str]:
    """Localiza o executável do Tesseract OCR no PATH ou nas pastas padrão do Windows."""
    found = shutil.which("tesseract")
    if found:
        return found
    if os.name == "nt":
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if not base:
                continue
            for sub in ("Tesseract-OCR", "Programs/Tesseract-OCR"):
                p = Path(base) / sub / "tesseract.exe"
                if p.exists():
                    return str(p)
    return None


@app.post("/api/ocr")
async def ocr_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    lang: str = Form("por"),  # por | eng | por+eng | spa
):
    src = await save_upload(file)
    try:
        import pytesseract
        from PIL import Image
        import io

        tess_bin = _find_tesseract()
        if not tess_bin:
            raise HTTPException(
                503,
                "O motor Tesseract OCR não está instalado no Windows. "
                "Instale via 'winget install UB-Mannheim.TesseractOCR' ou em github.com/UB-Mannheim/tesseract/wiki",
            )
        pytesseract.pytesseract.tesseract_cmd = tess_bin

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
    except HTTPException:
        cleanup_file(str(src))
        raise
    except ImportError:
        cleanup_file(str(src))
        raise HTTPException(503, "Tesseract não instalado. Instale via: winget install UB-Mannheim.TesseractOCR")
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


# ── PROTECT (ADD PASSWORD) ────────────────────────────────────────────────────
@app.post("/api/protect")
async def protect_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    password: str = Form(...),
    owner_password: str = Form(""),
):
    src = await save_upload(file)
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
    try:
        owner = owner_password.strip() or password
        with pikepdf.open(str(src)) as pdf:
            pdf.save(
                str(out_path),
                encryption=pikepdf.Encryption(
                    user=password,
                    owner=owner,
                    R=6,
                ),
            )
        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))
        return FileResponse(str(out_path), media_type="application/pdf", filename="protegido.pdf")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao proteger PDF: {e}")


# ── UNLOCK (REMOVE PASSWORD) ──────────────────────────────────────────────────
@app.post("/api/unlock")
async def unlock_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    password: str = Form(...),
):
    src = await save_upload(file)
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
    try:
        with pikepdf.open(str(src), password=password) as pdf:
            pdf.save(str(out_path))
        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))
        return FileResponse(str(out_path), media_type="application/pdf", filename="desbloqueado.pdf")
    except pikepdf.PasswordError:
        cleanup_file(str(src))
        raise HTTPException(401, "Senha incorreta")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao desbloquear PDF: {e}")


# ── WATERMARK ─────────────────────────────────────────────────────────────────
@app.post("/api/watermark")
async def watermark_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    text: str = Form(...),
    opacity: float = Form(0.15),
    angle: float = Form(45.0),
    color: str = Form("gray"),  # gray | red | blue
):
    src = await save_upload(file)
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
    try:
        color_map = {
            "gray": (0.6, 0.6, 0.6),
            "red":  (0.8, 0.1, 0.1),
            "blue": (0.1, 0.2, 0.8),
        }
        rgb = color_map.get(color, (0.6, 0.6, 0.6))

        doc = fitz.open(str(src))
        for page in doc:
            w, h = page.rect.width, page.rect.height
            center = fitz.Point(w / 2, h / 2)
            font_size = max(24, min(72, int(w / max(len(text), 1) * 1.4)))
            tw = fitz.get_text_length(text, fontname="helv", fontsize=font_size)
            pt = fitz.Point(w / 2 - tw / 2, h / 2 + font_size / 3)
            # No PyMuPDF, `rotate` só aceita múltiplos de 90°; `morph` gira em qualquer ângulo (ex.: 45°) em torno do centro!
            morph = (center, fitz.Matrix(-angle)) if angle else None
            page.insert_text(
                pt,
                text,
                fontname="helv",
                fontsize=font_size,
                color=rgb,
                morph=morph,
                overlay=True,
                fill_opacity=opacity,
            )
        doc.save(str(out_path), garbage=4, deflate=True)
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))
        return FileResponse(str(out_path), media_type="application/pdf", filename="marca_dagua.pdf")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao adicionar marca d'água: {e}")


# ── ASSINATURA DIGITAL (CERTIFICADO .PFX / .P12) ──────────────────────────────
# Assinatura criptográfica no padrão PAdES (o mesmo que o Adobe valida).
# O certificado A1 (.pfx/.p12) contém a chave privada + certificado do titular.
# A assinatura é gravada de forma INCREMENTAL: o conteúdo original não é
# reescrito, então assinaturas anteriores continuam válidas (múltiplos signatários).

def _load_pkcs12_info(pfx_bytes: bytes, password: str) -> dict:
    """Lê o certificado do .pfx e devolve dados legíveis do titular."""
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID
    from datetime import datetime, timezone

    try:
        key, cert, _extra = pkcs12.load_key_and_certificates(
            pfx_bytes, password.encode("utf-8") if password else None
        )
    except ValueError:
        raise HTTPException(401, "Senha do certificado incorreta ou arquivo inválido")
    if cert is None or key is None:
        raise HTTPException(400, "O arquivo não contém certificado com chave privada")

    def _cn(name):
        attrs = name.get_attributes_for_oid(NameOID.COMMON_NAME)
        return attrs[0].value if attrs else name.rfc4514_string()

    not_before = cert.not_valid_before_utc
    not_after = cert.not_valid_after_utc
    now = datetime.now(timezone.utc)
    return {
        "subject": _cn(cert.subject),
        "issuer": _cn(cert.issuer),
        "valid_from": not_before.strftime("%d/%m/%Y"),
        "valid_to": not_after.strftime("%d/%m/%Y"),
        "expired": now > not_after,
        "not_yet_valid": now < not_before,
        "serial": format(cert.serial_number, "X"),
    }


@app.post("/api/cert-info")
async def cert_info(
    certificate: UploadFile = File(...),
    cert_password: str = Form(""),
):
    pfx_bytes = await certificate.read()
    return JSONResponse(_load_pkcs12_info(pfx_bytes, cert_password))


# Documento enviado uma única vez; a pré-visualização busca páginas pelo ID.
SIGN_DOC_RE = re.compile(r"^[0-9a-f]{32}$")


def _sign_doc_path(doc_id: str) -> Path:
    if not SIGN_DOC_RE.match(doc_id or ""):
        raise HTTPException(400, "Identificador de documento inválido")
    p = UPLOAD_DIR / f"sign_{doc_id}.pdf"
    if not p.exists():
        raise HTTPException(404, "Documento expirou — envie o PDF novamente")
    return p


@app.post("/api/sign/prepare")
async def sign_prepare(file: UploadFile = File(...)):
    doc_id = uuid.uuid4().hex
    dest = UPLOAD_DIR / f"sign_{doc_id}.pdf"
    total = 0
    try:
        async with aiofiles.open(dest, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_FILE_SIZE:
                    raise HTTPException(413, "O arquivo excede o limite máximo de 300 MB")
                await f.write(chunk)
    except Exception:
        cleanup_file(str(dest))
        raise
    try:
        doc = fitz.open(str(dest))
        if doc.needs_pass:
            doc.close()
            cleanup_file(str(dest))
            raise HTTPException(400, "O PDF está protegido por senha. Remova a senha antes de assinar.")
        pages = [[round(p.rect.width, 2), round(p.rect.height, 2)] for p in doc]
        doc.close()
    except HTTPException:
        raise
    except Exception as e:
        cleanup_file(str(dest))
        raise HTTPException(400, f"PDF inválido: {e}")
    return {"doc_id": doc_id, "pages": pages}


@app.get("/api/sign/preview/{doc_id}/{page}")
async def sign_preview(doc_id: str, page: int, hq: int = 0):
    src = _sign_doc_path(doc_id)
    doc = fitz.open(str(src))
    try:
        pg = doc[max(0, min(page - 1, doc.page_count - 1))]
        target_px = 2600 if hq else 1300
        max_zoom = 4.0 if hq else 2.5
        zoom = min(max_zoom, target_px / max(pg.rect.width, pg.rect.height, 1))
        pix = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return Response(pix.tobytes("png"), media_type="image/png")
    finally:
        doc.close()


@app.delete("/api/sign/{doc_id}")
async def sign_discard(doc_id: str):
    if SIGN_DOC_RE.match(doc_id or ""):
        cleanup_file(str(UPLOAD_DIR / f"sign_{doc_id}.pdf"))
    return {"ok": True}


def _box_from_fractions(page: "fitz.Page", fx: float, fy: float, fw: float, fh: float):
    """
    Converte o retângulo desenhado na pré-visualização (frações 0..1, origem no
    canto SUPERIOR esquerdo da página como o usuário a vê) para coordenadas PDF
    (pontos, origem no canto INFERIOR esquerdo, espaço sem rotação).
    """
    vis = page.rect  # página como exibida (já considera /Rotate)
    r = fitz.Rect(
        vis.x0 + fx * vis.width,
        vis.y0 + fy * vis.height,
        vis.x0 + (fx + fw) * vis.width,
        vis.y0 + (fy + fh) * vis.height,
    )
    r = r * page.derotation_matrix            # desfaz a rotação da página
    r = r * ~page.transformation_matrix       # MuPDF (y p/ baixo) → PDF (y p/ cima)
    r.normalize()
    return (r.x0, r.y0, r.x1, r.y1)


def _rotated_stamp_style_cls():
    """
    Cria (sob demanda) um estilo de carimbo que compensa o /Rotate da página.

    Por que: se a página está girada 90°, o PDF a exibe girada, e um carimbo
    "normal" apareceria de lado. Pelo padrão PDF (ISO 32000, §12.5.5), o
    appearance stream pode ter uma /Matrix: aplicamos a rotação inversa para
    o texto ficar sempre na horizontal para quem lê.
    """
    from dataclasses import dataclass
    from pyhanko.stamp import TextStampStyle
    from pyhanko.pdf_utils.layout import BoxConstraints
    from pyhanko.pdf_utils.generic import ArrayObject, FloatObject, NameObject

    @dataclass(frozen=True)
    class RotatedTextStampStyle(TextStampStyle):
        page_rotation: int = 0

        def create_stamp(self, writer, box, text_params):
            rot = self.page_rotation % 360
            if rot in (90, 270) and box.width_defined and box.height_defined:
                box = BoxConstraints(width=box.height, height=box.width)
            stamp = super().create_stamp(writer, box, text_params)
            if rot:
                import math
                c = round(math.cos(math.radians(rot)))
                s = round(math.sin(math.radians(rot)))
                original = stamp.as_form_xobject

                def as_form_xobject():
                    xobj = original()
                    xobj[NameObject("/Matrix")] = ArrayObject(
                        [FloatObject(v) for v in (c, s, -s, c, 0, 0)]
                    )
                    return xobj

                stamp.as_form_xobject = as_form_xobject
            return stamp

    return RotatedTextStampStyle


def _pdf_has_signatures(src: Path) -> bool:
    """Retorna True se o PDF já possui algum campo de assinatura digital assinado."""
    doc = fitz.open(str(src))
    try:
        for page in doc:
            for widget in page.widgets():
                if widget.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE and getattr(widget, "is_signed", False):
                    return True
        return False
    finally:
        doc.close()


def _prepare_clean_pdf_for_signing(src: Path) -> Path:
    """
    Normaliza PDFs cujo cabeçalho (ex.: bytes extras antes de %PDF-) ou
    tabela xref não são aceitos diretamente pelo pyHanko.
    - Se já houver assinatura anterior, apenas remove o prefixo antes de %PDF-
      para não invalidar as assinaturas existentes.
    - Caso contrário, regrava via pikepdf (com fallback para PyMuPDF).
    """
    norm_path = UPLOAD_DIR / f"{uuid.uuid4()}_norm.pdf"
    if _pdf_has_signatures(src):
        raw = src.read_bytes()
        idx = raw.find(b"%PDF-", 0, 1024)
        if idx > 0:
            norm_path.write_bytes(raw[idx:])
            return norm_path
        raise ValueError("Este PDF já está assinado e possui estrutura incompatível com nova assinatura incremental.")

    try:
        with pikepdf.open(str(src), allow_overwriting_input=False) as pdf:
            pdf.save(str(norm_path))
    except Exception:
        doc = fitz.open(str(src))
        try:
            doc.save(str(norm_path), garbage=4, deflate=True, clean=True)
        finally:
            doc.close()
    return norm_path


def _sign_pdf_sync(
    src: Path, out_path: Path, signer_factory,
    visible: bool, page_idx: int, box_fracs: Tuple[float, float, float, float],
    reason: str, location: str, contact: str, tsa_url: str,
    all_pages: bool = False,
):
    """
    Executa a assinatura (síncrona — roda numa thread separada).
    `signer_factory` é uma função que devolve o "assinador" do pyHanko:
      - arquivo .pfx  → SimpleSigner (chave carregada do arquivo)
      - Windows       → WindowsStoreSigner (chave fica no Windows/token)

    Quando `visible=True` e `all_pages=True`, o campo clicável `/Sig` fica em
    `page_idx` e as demais páginas recebem o mesmo carimbo visual (`/Stamp`
    somente-leitura/imprimível) na mesma escrita incremental, antes de o
    `sign_pdf` selar criptograficamente o documento inteiro de uma só vez.
    """
    from datetime import datetime
    import tzlocal
    from pyhanko.sign import signers, fields
    from pyhanko.sign.timestamps import HTTPTimeStamper
    from pyhanko.pdf_utils import generic
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.layout import (
        AxisAlignment, BoxConstraints, InnerScaling, Margins, SimpleBoxLayoutRule,
    )
    from pyhanko.pdf_utils.text import TextBoxStyle

    signer = signer_factory()

    # Nome de campo único → permite várias assinaturas no mesmo PDF
    field_name = f"Assinatura_{uuid.uuid4().hex[:8]}"

    norm_path: Optional[Path] = None
    sign_src = src
    try:
        try:
            with open(sign_src, "rb") as probe:
                w_probe = IncrementalPdfFileWriter(probe, strict=False)
                if getattr(w_probe.prev.xrefs, "hybrid_xrefs_present", False):
                    raise ValueError("hybrid xref")
        except Exception:
            norm_path = _prepare_clean_pdf_for_signing(src)
            sign_src = norm_path

        new_field_spec = None
        page_rotation = 0
        extra_stamps: List[Tuple[int, int, Tuple[float, float, float, float]]] = []
        if visible:
            doc = fitz.open(str(sign_src))
            try:
                total_pages = doc.page_count
                page_idx = max(0, min(page_idx, total_pages - 1))
                page_rotation = doc[page_idx].rotation
                box = _box_from_fractions(doc[page_idx], *box_fracs)
                if all_pages and total_pages > 1:
                    for p_i in range(total_pages):
                        if p_i != page_idx:
                            extra_stamps.append(
                                (p_i, doc[p_i].rotation, _box_from_fractions(doc[p_i], *box_fracs))
                            )
            finally:
                doc.close()
            new_field_spec = fields.SigFieldSpec(
                sig_field_name=field_name, on_page=page_idx, box=box,
            )

        meta = signers.PdfSignatureMetadata(
            field_name=field_name,
            reason=reason or None,
            location=location or None,
            contact_info=contact or None,
            subfilter=fields.SigSeedSubFilter.PADES,
            md_algorithm="sha256",
        )

        # Texto do carimbo visual (estilo Adobe)
        lines = ["Assinado digitalmente por:", "%(signer)s", "Data: %(ts)s"]
        if reason:
            lines.append("Motivo: %(reason)s")
        if location:
            lines.append("Local: %(location)s")
        stamp_text = "\n".join(lines)
        ts_fmt = "%d/%m/%Y %H:%M:%S %z"
        RotatedCls = _rotated_stamp_style_cls()
        fit_layout = SimpleBoxLayoutRule(
            x_align=AxisAlignment.ALIGN_MID,
            y_align=AxisAlignment.ALIGN_MID,
            margins=Margins(left=0, right=0, top=0, bottom=0),
            inner_content_scaling=InnerScaling.STRETCH_TO_FIT,
        )

        def _make_style(rot: int):
            return RotatedCls(
                page_rotation=rot,
                stamp_text=stamp_text,
                timestamp_format=ts_fmt,
                border_width=0,
                inner_content_layout=fit_layout,
                text_box_style=TextBoxStyle(font_size=8, border_width=0),
            )

        stamp_style = _make_style(page_rotation)
        timestamper = HTTPTimeStamper(tsa_url.strip()) if tsa_url.strip() else None

        pdf_signer = signers.PdfSigner(
            meta, signer=signer, timestamper=timestamper,
            stamp_style=stamp_style, new_field_spec=new_field_spec,
        )

        with open(sign_src, "rb") as inf:
            w = IncrementalPdfFileWriter(inf, strict=False)

            if extra_stamps:
                ts_now = datetime.now(tzlocal.get_localzone()).strftime(ts_fmt)
                extra_text_params = {
                    "signer": signer.subject_name or "",
                    "ts": ts_now,
                    "reason": reason,
                    "location": location,
                }
                for p_i, p_rot, p_box in extra_stamps:
                    bw = max(abs(p_box[2] - p_box[0]), 1.0)
                    bh = max(abs(p_box[3] - p_box[1]), 1.0)
                    st_obj = _make_style(p_rot).create_stamp(
                        w, BoxConstraints(width=bw, height=bh), extra_text_params
                    )
                    page_ref, _ = w.find_page_for_modification(p_i)
                    annot = generic.DictionaryObject({
                        generic.pdf_name("/Type"): generic.pdf_name("/Annot"),
                        generic.pdf_name("/Subtype"): generic.pdf_name("/Stamp"),
                        generic.pdf_name("/Rect"): generic.ArrayObject(
                            [generic.FloatObject(v) for v in p_box]
                        ),
                        generic.pdf_name("/Border"): generic.ArrayObject(
                            [generic.NumberObject(0), generic.NumberObject(0), generic.NumberObject(0)]
                        ),
                        generic.pdf_name("/P"): page_ref,
                        # 4 (Print) | 64 (ReadOnly) | 128 (Locked) = 196
                        generic.pdf_name("/F"): generic.NumberObject(196),
                        generic.pdf_name("/NM"): generic.TextStringObject(f"{field_name}_p{p_i + 1}"),
                    })
                    st_obj.apply_appearance(annot)
                    w.register_annotation(page_ref, w.add_object(annot))

            # Se invisível, o pyHanko cria automaticamente um campo sem retângulo
            with open(out_path, "wb") as outf:
                pdf_signer.sign_pdf(
                    w,
                    appearance_text_params={"reason": reason, "location": location},
                    output=outf,
                )
    finally:
        if norm_path is not None:
            cleanup_file(str(norm_path))


def _pfx_signer_factory(pfx_path: Path, password: str):
    def factory():
        from pyhanko.sign import signers
        signer = signers.SimpleSigner.load_pkcs12(
            pfx_file=str(pfx_path),
            passphrase=password.encode("utf-8") if password else None,
        )
        if signer is None:
            raise HTTPException(401, "Não foi possível carregar o certificado (senha incorreta?)")
        # Completa a cadeia (ACs intermediárias) se o .pfx não trouxer
        try:
            winsign = _winsign()
            signer.cert_registry.register_multiple(winsign._collect_chain(signer.signing_cert))
        except Exception:
            pass
        return signer
    return factory


def _win_signer_factory(thumbprint: str):
    def factory():
        winsign = _winsign()
        try:
            signer, _info = winsign.make_pyhanko_signer(thumbprint)
        except winsign.WinCertError as e:
            raise HTTPException(400, str(e))
        return signer
    return factory


@app.get("/api/win-certs")
async def win_certs():
    """Lista os certificados digitais instalados no Windows (com chave privada)."""
    winsign = _winsign()
    if not winsign.IS_WINDOWS:
        return {"available": False, "certs": []}
    certs = await asyncio.to_thread(winsign.list_certificates)
    return {"available": True, "certs": certs}


@app.post("/api/sign")
async def sign_pdf(
    background_tasks: BackgroundTasks,
    doc_id: str = Form(...),           # obtido em /api/sign/prepare
    certificate: Optional[UploadFile] = File(None),  # modo arquivo .pfx
    cert_password: str = Form(""),
    win_thumbprint: str = Form(""),    # modo certificado do Windows
    visible: bool = Form(True),
    all_pages: bool = Form(False),     # True = estampa o carimbo em todas as páginas
    page: int = Form(1),               # 1-based
    x: float = Form(0.6),              # frações 0..1 (origem canto sup. esquerdo)
    y: float = Form(0.85),
    w: float = Form(0.35),
    h: float = Form(0.1),
    reason: str = Form(""),
    location: str = Form(""),
    contact: str = Form(""),
    tsa_url: str = Form(""),           # carimbo de tempo opcional (requer internet)
):
    src = _sign_doc_path(doc_id)
    pfx_path = UPLOAD_DIR / f"{uuid.uuid4()}.pfx"
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
    try:
        if win_thumbprint.strip():
            winsign = _winsign()
            cert = next((c for c in winsign.list_certificates()
                         if c["thumbprint"] == win_thumbprint.strip().upper()), None)
            if not cert:
                raise HTTPException(404, "Certificado não encontrado no Windows")
            info = cert
            factory = _win_signer_factory(cert["thumbprint"])
        elif certificate is not None:
            pfx_bytes = await certificate.read()
            info = _load_pkcs12_info(pfx_bytes, cert_password)  # valida senha antes
            pfx_path.write_bytes(pfx_bytes)
            factory = _pfx_signer_factory(pfx_path, cert_password)
        else:
            raise HTTPException(400, "Selecione um certificado")
        if info["expired"]:
            raise HTTPException(400, f"Certificado expirado em {info['valid_to']}")

        # Sanitiza o retângulo (permite caixas pequenas em carimbos de pranchas A1/A0)
        x = min(max(x, 0.0), 0.995); y = min(max(y, 0.0), 0.995)
        w = min(max(w, 0.005), 1.0 - x); h = min(max(h, 0.005), 1.0 - y)

        await asyncio.to_thread(
            _sign_pdf_sync, src, out_path, factory,
            visible, page - 1, (x, y, w, h), reason, location, contact, tsa_url,
            all_pages,
        )

        # Sucesso: apaga tudo (o .pfx NUNCA fica salvo em disco)
        for p in (src, pfx_path, out_path):
            background_tasks.add_task(cleanup_file, str(p))
        return FileResponse(
            str(out_path), media_type="application/pdf", filename="assinado.pdf",
            headers={"X-Signer": __import__("urllib.parse").parse.quote(info["subject"])},
        )
    except HTTPException:
        # Erro: mantém o PDF (src) para o usuário tentar de novo
        for p in (pfx_path, out_path):
            cleanup_file(str(p))
        raise
    except Exception as e:
        for p in (pfx_path, out_path):
            cleanup_file(str(p))
        msg = str(e)
        if "encrypt" in msg.lower():
            msg = "O PDF está protegido por senha. Remova a senha antes de assinar."
        raise HTTPException(500, f"Erro ao assinar PDF: {msg}")


# ── ROTATE PAGES ──────────────────────────────────────────────────────────────
@app.post("/api/rotate")
async def rotate_pages(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    pages: str = Form("all"),   # "all" or "1,3,5-7"
    angle: int = Form(90),       # 90 | 180 | 270
):
    src = await save_upload(file)
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.pdf"
    try:
        doc = fitz.open(str(src))
        total = doc.page_count

        if pages.strip().lower() == "all":
            targets = set(range(total))
        else:
            targets = set()
            for seg in pages.split(","):
                seg = seg.strip()
                if "-" in seg:
                    a, b = seg.split("-")
                    targets.update(range(int(a) - 1, int(b)))
                elif seg:
                    targets.add(int(seg) - 1)

        for i in targets:
            if 0 <= i < total:
                page = doc[i]
                page.set_rotation((page.rotation + angle) % 360)

        doc.save(str(out_path), garbage=4, deflate=True)
        doc.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))
        return FileResponse(str(out_path), media_type="application/pdf", filename="rotacionado.pdf")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao girar páginas: {e}")


# ── TO IMAGES ─────────────────────────────────────────────────────────────────
@app.post("/api/to-images")
async def pdf_to_images(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    fmt: str = Form("jpg"),   # jpg | png
    dpi: int = Form(150),     # 72 | 150 | 200
):
    src = await save_upload(file)
    out_files = []
    zip_path = UPLOAD_DIR / f"{uuid.uuid4()}.zip"
    try:
        doc = fitz.open(str(src))
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        media_type = "image/jpeg" if fmt == "jpg" else "image/png"

        with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
            for i, page in enumerate(doc, 1):
                pix = page.get_pixmap(matrix=mat, alpha=(fmt == "png"))
                img_path = UPLOAD_DIR / f"{uuid.uuid4()}.{fmt}"
                pix.save(str(img_path))
                out_files.append(img_path)
                zf.write(str(img_path), f"pagina_{i:04d}.{fmt}")

        doc.close()
        background_tasks.add_task(cleanup_file, str(src))
        for f in out_files:
            background_tasks.add_task(cleanup_file, str(f))
        background_tasks.add_task(cleanup_file, str(zip_path))

        return FileResponse(str(zip_path), media_type="application/zip", filename="imagens.zip")
    except Exception as e:
        cleanup_file(str(src))
        for f in out_files:
            cleanup_file(str(f))
        raise HTTPException(500, f"Erro ao converter PDF para imagens: {e}")


# ── TO WORD ───────────────────────────────────────────────────────────────────
@app.post("/api/to-word")
async def pdf_to_word(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    src = await save_upload(file)
    out_path = UPLOAD_DIR / f"{uuid.uuid4()}.docx"
    try:
        from pdf2docx import Converter
        cv = Converter(str(src))
        cv.convert(str(out_path), start=0, end=None)
        cv.close()

        background_tasks.add_task(cleanup_file, str(src))
        background_tasks.add_task(cleanup_file, str(out_path))
        return FileResponse(
            str(out_path),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename="convertido.docx",
        )
    except ImportError:
        cleanup_file(str(src))
        raise HTTPException(503, "pdf2docx não instalado. Execute: pip install pdf2docx")
    except Exception as e:
        cleanup_file(str(src))
        raise HTTPException(500, f"Erro ao converter para Word: {e}")


# ── COMPRESS STREAM (target mode com progresso por tentativa) ────────────────
# Diretório para armazenar resultados temporários até o frontend baixar.
RESULTS_DIR = UPLOAD_DIR / "results"
RESULTS_DIR.mkdir(exist_ok=True)


def _profile_label(idx: int, total: int, q: int, dpi: int, gs: bool, raster_dpi):
    parts = [f"Tentativa {idx + 1}/{total}"]
    if raster_dpi:
        parts.append(f"rasterizando @ {raster_dpi} DPI")
    else:
        parts.append(f"comprimindo (q={q}, ≤{dpi} DPI)")
    if gs:
        parts.append("escala de cinza")
    return " — ".join(parts)


@app.post("/api/compress/stream")
async def compress_stream(
    file: UploadFile = File(...),
    target_mb: float = Form(...),
    priority: str = Form("balanced"),
):
    """NDJSON stream of compression progress.

    Each line is a JSON event:
      {"event":"start", "filename":..., "original_size":...}
      {"event":"attempt", "n":1, "total":7, "label":"...", "profile":{...}}
      {"event":"result", "n":1, "size":..., "target_met":bool}
      {"event":"done", "result_id":..., "compressed_size":..., "attempts":..., "target_met":bool, "rasterized":bool}
      {"event":"error", "message":...}

    The compressed file is kept under RESULTS_DIR/{result_id}.pdf and can be
    downloaded once via GET /api/results/{result_id} (auto-deleted after).
    """
    if target_mb <= 0:
        raise HTTPException(400, "target_mb deve ser > 0")

    src = await save_upload(file)
    target_bytes = int(target_mb * 1024 * 1024)
    profiles = _PRIORITY_PROFILES.get(priority, _TARGET_PROFILES_BALANCED)
    total = len(profiles)
    result_id = str(uuid.uuid4())
    out_path = RESULTS_DIR / f"{result_id}.pdf"
    original_size = os.path.getsize(str(src))

    async def emit():
        last_size = None
        last_attempt = 0
        rasterized = False
        target_met = False
        try:
            yield json.dumps({
                "event": "start",
                "filename": file.filename or "documento.pdf",
                "original_size": original_size,
                "target_bytes": target_bytes,
                "total_attempts": total,
                "priority": priority,
            }) + "\n"

            for idx, (q, dpi, gs_, raster_dpi) in enumerate(profiles):
                last_attempt = idx + 1
                yield json.dumps({
                    "event": "attempt",
                    "n": last_attempt,
                    "total": total,
                    "label": _profile_label(idx, total, q, dpi, gs_, raster_dpi),
                    "profile": {
                        "quality": q, "dpi": dpi,
                        "grayscale": gs_, "rasterize": bool(raster_dpi),
                    },
                }) + "\n"

                # Yield to event loop so the chunk flushes before the heavy work.
                await asyncio.sleep(0)

                try:
                    if raster_dpi is None:
                        await asyncio.to_thread(
                            _pymupdf_compress_pass, src, out_path, q, dpi, gs_
                        )
                    else:
                        await asyncio.to_thread(
                            _rasterize_pdf, src, out_path, raster_dpi, q, gs_
                        )
                except Exception as e:
                    yield json.dumps({
                        "event": "attempt-error",
                        "n": last_attempt,
                        "message": str(e)[:200],
                    }) + "\n"
                    continue

                if not out_path.exists():
                    continue
                size = out_path.stat().st_size
                last_size = size
                target_met = size <= target_bytes
                rasterized = raster_dpi is not None

                yield json.dumps({
                    "event": "result",
                    "n": last_attempt,
                    "size": size,
                    "saved_pct": round((1 - size / original_size) * 100) if original_size else 0,
                    "target_met": target_met,
                }) + "\n"

                if target_met:
                    break

            yield json.dumps({
                "event": "done",
                "result_id": result_id if last_size else None,
                "original_size": original_size,
                "compressed_size": last_size or 0,
                "attempts": last_attempt,
                "target_met": target_met,
                "rasterized": rasterized,
            }) + "\n"

        except Exception as e:
            yield json.dumps({"event": "error", "message": str(e)[:300]}) + "\n"
        finally:
            cleanup_file(str(src))

    return StreamingResponse(
        emit(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/results/{result_id}")
async def download_result(result_id: str, background_tasks: BackgroundTasks):
    """Download a streamed-compression result. Auto-deleted after first hit."""
    try:
        uuid.UUID(result_id)  # validate format → prevent path traversal
    except ValueError:
        raise HTTPException(404)
    out_path = RESULTS_DIR / f"{result_id}.pdf"
    if not out_path.exists():
        raise HTTPException(404, "Resultado expirado ou não encontrado")
    background_tasks.add_task(cleanup_file, str(out_path))
    return FileResponse(
        str(out_path),
        media_type="application/pdf",
        filename="comprimido.pdf",
    )


# ── STATIC FILES ──────────────────────────────────────────────────────────────
# Quando empacotado com PyInstaller, PDFFLOW_FRONTEND aponta para o dir correto
_frontend_env = os.environ.get('PDFFLOW_FRONTEND')
if _frontend_env and Path(_frontend_env).exists():
    frontend_dir = Path(_frontend_env)
else:
    frontend_dir = Path(__file__).parent.parent / "frontend"

if frontend_dir.exists():
    # Evita que o navegador use HTML/JS/CSS antigos do cache depois de uma
    # atualização do app (sintoma: o card novo aparece, mas o clique não faz nada
    # porque o app.js em cache é da versão anterior). "no-cache" NÃO desativa o
    # cache: obriga o navegador a revalidar (ETag) — se não mudou, recebe 304.
    @app.middleware("http")
    async def _no_cache_frontend(request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response

    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="static")
