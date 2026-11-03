"""Gera assets/icon.ico e assets/icon.png — design vetorial com paleta AMVALI.

Estratégia: desenha em alta resolução (1024 px) e reduz com LANCZOS para
obter anti-aliasing impecável em todos os tamanhos do .ico multi-resolução.

Design:
  - Fundo azul AMVALI com cantos arredondados
  - Sol amarelo no canto superior direito (recortado pelo arredondamento)
  - Silhueta de montanha verde atrás do documento (alusão ao logo)
  - Documento branco com canto dobrado, centralizado
  - Três faixas internas com paleta AMVALI (amarelo / verde / azul)
  - Pequena bandeira azul no topo (placeholder de "PDF") — só visível em
    tamanhos médios+
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

# ── Paleta AMVALI ───────────────────────────────────────────────────────────
BLUE_DARK = (26,  61, 122, 255)   # #1A3D7A — azul tipográfico
BLUE_MID  = (30, 129, 200, 255)   # #1E81C8 — azul da água
GREEN     = (89, 175,  46, 255)   # #59AF2E — verde claro montanha
GREEN_DK  = (46, 139,  46, 255)   # #2E8B2E — verde escuro montanha
YELLOW    = (244, 181, 40, 255)   # #F4B528 — sol
WHITE     = (255, 255, 255, 255)
FOLD_TONE = (220, 226, 234, 255)
SHADOW    = (0, 0, 0, 90)


def _rounded_mask(size: int, radius: int) -> Image.Image:
    """Máscara L (single-channel) com cantos arredondados — 255 dentro, 0 fora."""
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=radius, fill=255
    )
    return mask


def draw_master(canvas: int = 1024) -> Image.Image:
    """Renderiza o ícone em alta resolução. Todos os elementos são clipados pelo
    fundo arredondado via composição final com máscara."""
    s = canvas
    r = int(s * 0.20)

    # ── Camada de trabalho (vamos desenhar tudo aqui e clipar no final) ──
    work = Image.new("RGBA", (s, s), BLUE_DARK)
    d = ImageDraw.Draw(work)

    # 1. SOL — círculo amarelo no canto superior direito
    sun_cx, sun_cy = int(s * 0.78), int(s * 0.25)
    sun_r = int(s * 0.14)
    # leve halo (blur)
    halo_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    halo_d = ImageDraw.Draw(halo_layer)
    halo_d.ellipse(
        [sun_cx - sun_r * 1.4, sun_cy - sun_r * 1.4,
         sun_cx + sun_r * 1.4, sun_cy + sun_r * 1.4],
        fill=(244, 181, 40, 110),
    )
    halo_layer = halo_layer.filter(ImageFilter.GaussianBlur(radius=int(s * 0.025)))
    work.alpha_composite(halo_layer)
    d.ellipse(
        [sun_cx - sun_r, sun_cy - sun_r, sun_cx + sun_r, sun_cy + sun_r],
        fill=YELLOW,
    )

    # 2. MONTANHAS — duas silhuetas verdes atrás do documento
    # montanha de trás (verde escuro)
    d.polygon([
        (int(s * 0.55), int(s * 0.55)),
        (int(s * 0.75), int(s * 0.22)),
        (int(s * 0.95), int(s * 0.58)),
    ], fill=GREEN_DK)
    # montanha da frente (verde claro)
    d.polygon([
        (int(s * 0.38), int(s * 0.58)),
        (int(s * 0.60), int(s * 0.30)),
        (int(s * 0.82), int(s * 0.58)),
    ], fill=GREEN)

    # 3. DOCUMENTO — retângulo branco com canto dobrado
    margin_x = int(s * 0.14)
    doc_x1, doc_x2 = margin_x, s - margin_x
    doc_y1 = int(s * 0.45)
    doc_y2 = int(s * 0.85)
    fold = int(s * 0.10)

    # sombra do documento (blur)
    shadow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sh_off = int(s * 0.012)
    sd.polygon([
        (doc_x1 + sh_off, doc_y1 + sh_off),
        (doc_x2 - fold + sh_off, doc_y1 + sh_off),
        (doc_x2 + sh_off, doc_y1 + fold + sh_off),
        (doc_x2 + sh_off, doc_y2 + sh_off),
        (doc_x1 + sh_off, doc_y2 + sh_off),
    ], fill=SHADOW)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=int(s * 0.018)))
    work.alpha_composite(shadow_layer)

    # corpo do documento
    d.polygon([
        (doc_x1, doc_y1),
        (doc_x2 - fold, doc_y1),
        (doc_x2, doc_y1 + fold),
        (doc_x2, doc_y2),
        (doc_x1, doc_y2),
    ], fill=WHITE)

    # canto dobrado
    d.polygon([
        (doc_x2 - fold, doc_y1),
        (doc_x2, doc_y1 + fold),
        (doc_x2 - fold, doc_y1 + fold),
    ], fill=FOLD_TONE)

    # 4. CABEÇALHO AZUL dentro do documento (pequena faixa esquerda)
    flag_x1 = doc_x1 + int(s * 0.04)
    flag_y1 = doc_y1 + int(s * 0.04)
    flag_x2 = flag_x1 + int(s * 0.20)
    flag_y2 = flag_y1 + int(s * 0.06)
    d.rounded_rectangle([flag_x1, flag_y1, flag_x2, flag_y2],
                        radius=int(s * 0.012), fill=BLUE_DARK)

    # 5. TRÊS FAIXAS AMVALI dentro do documento (amarelo / verde / azul)
    band_pad_x = int(s * 0.05)
    band_x1 = doc_x1 + band_pad_x
    band_x2 = doc_x2 - band_pad_x
    band_y_start = int(s * 0.66)
    band_h = int(s * 0.035)
    band_gap = int(s * 0.018)
    band_radius = int(band_h * 0.45)
    for i, color in enumerate([YELLOW, GREEN, BLUE_MID]):
        y1 = band_y_start + i * (band_h + band_gap)
        y2 = y1 + band_h
        d.rounded_rectangle([band_x1, y1, band_x2, y2],
                            radius=band_radius, fill=color)

    # ── Aplica máscara arredondada final (clipa tudo aos cantos arredondados) ──
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(work, (0, 0), _rounded_mask(s, r))

    return out


def make_icons(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)

    master = draw_master(1024)
    master.save(out_dir / "icon.png")

    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [master.resize((sz, sz), Image.LANCZOS) for sz in sizes]
    images[-1].save(
        out_dir / "icon.ico",
        format="ICO",
        sizes=[(sz, sz) for sz in sizes],
        append_images=images,
    )
    print(f"[OK] {out_dir / 'icon.ico'} + icon.png (master 1024px)")


def main():
    make_icons(Path("assets"))


if __name__ == "__main__":
    main()
