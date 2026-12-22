"""Geração de QR Codes e etiquetas em PNG."""
import io
import re
import unicodedata
import zipfile
from functools import lru_cache
from pathlib import Path

import qrcode
from qrcode.constants import ERROR_CORRECT_M
from PIL import Image, ImageDraw, ImageFont

FONTES = Path(__file__).resolve().parent.parent / "static" / "fonts"
LOGO_ETIQUETA = Path(__file__).resolve().parent.parent / "static" / "img" / "logo-horizontal-escura.png"

# Cores da identidade visual (azul-marinho da marca Hospital Rio Grande)
COR_MARCA = "#17375e"
COR_TEXTO_2 = "#3b5470"
COR_SUTIL = "#5b6b80"


@lru_cache(maxsize=4)
def _logo(largura: int) -> Image.Image | None:
    """Logo horizontal em azul-marinho (boa leitura na impressão), redimensionada."""
    try:
        logo = Image.open(LOGO_ETIQUETA).convert("RGBA")
    except OSError:
        return None
    return logo.resize((largura, round(logo.height * largura / logo.width)), Image.LANCZOS)


@lru_cache(maxsize=256)
def _fonte(tamanho: int, negrito: bool = False) -> ImageFont.FreeTypeFont:
    arquivo = FONTES / ("DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf")
    try:
        return ImageFont.truetype(str(arquivo), tamanho)
    except OSError:
        return ImageFont.load_default(size=tamanho)


def gerar_qr(url: str, box_size: int = 12, border: int = 2) -> Image.Image:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=box_size, border=border)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


def qr_png_bytes(url: str) -> bytes:
    buf = io.BytesIO()
    gerar_qr(url).save(buf, format="PNG")
    return buf.getvalue()


def _ajustar_texto(draw, texto, largura_max, tamanho_inicial, negrito=True, minimo=18):
    """Diminui a fonte até o texto caber na largura disponível."""
    tamanho = tamanho_inicial
    while tamanho > minimo:
        fonte = _fonte(tamanho, negrito)
        if draw.textlength(texto, font=fonte) <= largura_max:
            return fonte
        tamanho -= 2
    return _fonte(minimo, negrito)


def etiqueta_png(nome: str, codigo: str, localizacao: str, url: str, estabelecimento: str = "") -> Image.Image:
    """Etiqueta para impressão: nome em destaque ACIMA do QR e código abaixo (~300 dpi)."""
    largura = 900
    margem = 50
    qr = gerar_qr(url, box_size=1, border=1)  # 1 px por módulo; ampliado sem perda abaixo
    lado_qr = largura - 2 * margem - 100
    qr = qr.resize((lado_qr, lado_qr), Image.NEAREST)

    altura = 1240
    img = Image.new("RGB", (largura, altura), "white")
    d = ImageDraw.Draw(img)

    y = 44
    logo = _logo(560)
    if logo is not None:
        img.paste(logo, ((largura - logo.width) // 2, y), logo)
        y += logo.height + 30
    elif estabelecimento:
        f = _ajustar_texto(d, estabelecimento.upper(), largura - 2 * margem, 30, negrito=False, minimo=16)
        d.text((largura / 2, y), estabelecimento.upper(), font=f, fill=COR_TEXTO_2, anchor="ma")
        y += 50

    # Nome em destaque
    f_nome = _ajustar_texto(d, nome, largura - 2 * margem, 76)
    d.text((largura / 2, y), nome, font=f_nome, fill=COR_MARCA, anchor="ma")
    y += f_nome.size + 30

    x_qr = (largura - lado_qr) // 2
    img.paste(qr, (x_qr, y))
    y += lado_qr + 24

    # Faixa com código
    f_cod = _ajustar_texto(d, codigo, largura - 2 * margem - 40, 56)
    faixa_alt = f_cod.size + 36
    d.rounded_rectangle([margem, y, largura - margem, y + faixa_alt], radius=20, fill=COR_MARCA)
    d.text((largura / 2, y + faixa_alt / 2), codigo, font=f_cod, fill="white", anchor="mm")
    y += faixa_alt + 18

    if localizacao:
        f_loc = _ajustar_texto(d, localizacao, largura - 2 * margem, 36, negrito=False, minimo=16)
        d.text((largura / 2, y), localizacao, font=f_loc, fill=COR_TEXTO_2, anchor="ma")
        y += f_loc.size + 14

    f_rod = _fonte(24)
    d.text((largura / 2, y + 4), "Aponte a câmera do celular para consultar", font=f_rod, fill=COR_SUTIL, anchor="ma")
    y += 50

    img = img.crop((0, 0, largura, min(y + 20, altura)))
    ImageDraw.Draw(img).rounded_rectangle(
        [8, 8, largura - 9, img.height - 9], radius=36, outline=COR_MARCA, width=6
    )
    return img


@lru_cache(maxsize=600)
def etiqueta_png_bytes(nome: str, codigo: str, localizacao: str, url: str, estabelecimento: str = "") -> bytes:
    """PNG da etiqueta (com cache em memória: a mesma etiqueta não é redesenhada)."""
    img = etiqueta_png(nome, codigo, localizacao, url, estabelecimento)
    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(300, 300), compress_level=1)  # rápido; tamanho ainda pequeno
    return buf.getvalue()


def nome_arquivo(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    texto = re.sub(r"[^A-Za-z0-9]+", "-", texto).strip("-")
    return texto or "aparelho"


def zip_etiquetas(aparelhos, url_de, estabelecimento: str = "") -> bytes:
    """ZIP com uma etiqueta PNG por aparelho. url_de(aparelho) -> URL pública."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:  # PNG já é comprimido
        for a in aparelhos:
            png = etiqueta_png_bytes(a["nome"], a["codigo"], a["localizacao"], url_de(a), estabelecimento)
            zf.writestr(f"{nome_arquivo(a['codigo'])}_{nome_arquivo(a['nome'])}.png", png)
    return buf.getvalue()
