"""Gera assets/icon.ico e assets/icon.png programaticamente."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def draw_icon(size: int) -> Image.Image:
    img  = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s    = size

    # Fundo vermelho com cantos arredondados
    draw.rounded_rectangle([0, 0, s-1, s-1], radius=int(s * .18), fill=(229, 37, 42, 255))

    # Página branca
    pw = int(s * .52)
    ph = int(s * .64)
    px = int(s * .20)
    py = int((s - ph) / 2)
    fold = int(pw * .30)

    draw.polygon([
        (px,          py),
        (px + pw - fold, py),
        (px + pw,     py + fold),
        (px + pw,     py + ph),
        (px,          py + ph),
    ], fill=(255, 255, 255, 235))

    # Sombra da dobra
    draw.polygon([
        (px + pw - fold, py),
        (px + pw,         py + fold),
        (px + pw - fold, py + fold),
    ], fill=(210, 210, 210, 200))

    # Linhas de conteúdo simuladas
    lm   = int(s * .07)
    lx   = px + lm
    lh   = max(2, int(s * .04))
    gap  = int(s * .09)
    for i, frac in enumerate([.46, .55, .64, .73]):
        lw = (pw - lm * 2) if i < 3 else int((pw - lm * 2) * .6)
        ly = py + int(ph * frac)
        draw.rounded_rectangle([lx, ly, lx + lw, ly + lh], radius=1, fill=(200, 50, 50, 210))

    # Letras "PF" pequenas no canto superior
    if size >= 48:
        try:
            fnt = ImageFont.truetype("arialbd.ttf", int(s * .16))
        except Exception:
            fnt = ImageFont.load_default()
        draw.text((px + lm, py + lm), "PF", font=fnt, fill=(180, 40, 40, 180))

    return img


def main():
    out = Path('assets')
    out.mkdir(exist_ok=True)

    # PNG 256px
    img256 = draw_icon(256)
    img256.save(out / 'icon.png')

    # ICO multi-resolução
    sizes  = [16, 32, 48, 64, 128, 256]
    images = [draw_icon(s) for s in sizes]
    images[0].save(
        out / 'icon.ico',
        format='ICO',
        sizes=[(s, s) for s in sizes],
        append_images=images[1:],
    )
    print('[OK] assets/icon.ico e assets/icon.png gerados.')


if __name__ == '__main__':
    main()
