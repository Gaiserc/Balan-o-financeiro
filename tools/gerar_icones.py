"""Gera os ícones PNG do PWA (necessários para instalar como WebAPK no Android).

Uso (precisa do Pillow só para este script):
    pip install pillow
    python tools/gerar_icones.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DESTINO = Path(__file__).resolve().parent.parent / "frontend"
FUNDO, VERDE = (15, 23, 42), (34, 197, 94)
FONTES = ["arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"]


def fonte(tamanho: int) -> ImageFont.FreeTypeFont:
    for nome in FONTES:
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    raise SystemExit("Nenhuma fonte TrueType encontrada; ajuste FONTES.")


def icone(tamanho: int, maskable: bool) -> Image.Image:
    esc = 4  # supersampling para bordas suaves
    t = tamanho * esc
    img = Image.new("RGB", (t, t), FUNDO)
    d = ImageDraw.Draw(img)
    # maskable: conteúdo dentro dos 80% centrais (zona segura); normal: círculo maior
    raio = int(t * (0.30 if maskable else 0.38))
    c = t // 2
    d.ellipse((c - raio, c - raio, c + raio, c + raio), fill=VERDE)
    d.text((c, c), "$", font=fonte(int(raio * 1.5)), fill=FUNDO, anchor="mm")
    return img.resize((tamanho, tamanho), Image.LANCZOS)


if __name__ == "__main__":
    icone(192, False).save(DESTINO / "icon-192.png")
    icone(512, False).save(DESTINO / "icon-512.png")
    icone(512, True).save(DESTINO / "icon-maskable-512.png")
    icone(180, True).save(DESTINO / "apple-touch-icon.png")
    print("Ícones gerados em", DESTINO)
