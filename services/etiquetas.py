"""Geração do PDF de etiquetas (A4) com ReportLab."""
import io

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from services.qrcodes import FONTES, LOGO_ETIQUETA, gerar_qr

_FONTES_REGISTRADAS = False
MARCA = (0.090, 0.216, 0.369)  # #17375e, azul-marinho da marca
TEXTO_2 = (0.231, 0.329, 0.439)
SUTIL = (0.357, 0.420, 0.502)
_LOGO = None


def _logo():
    global _LOGO
    if _LOGO is None and LOGO_ETIQUETA.exists():
        _LOGO = ImageReader(str(LOGO_ETIQUETA))
    return _LOGO


def _registrar_fontes():
    global _FONTES_REGISTRADAS
    if _FONTES_REGISTRADAS:
        return
    pdfmetrics.registerFont(TTFont("DejaVu", str(FONTES / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(FONTES / "DejaVuSans-Bold.ttf")))
    _FONTES_REGISTRADAS = True


def _texto_ajustado(c, texto, fonte, tamanho, largura_max, minimo=6):
    while tamanho > minimo and pdfmetrics.stringWidth(texto, fonte, tamanho) > largura_max:
        tamanho -= 0.5
    c.setFont(fonte, tamanho)
    return tamanho


def gerar_pdf(aparelhos, url_de, estabelecimento: str = "", colunas: int = 2, linhas: int = 3) -> bytes:
    """
    PDF A4 com etiquetas em grade (padrão 2 x 3 = 6 por página, ~9 cm de largura).
    url_de(aparelho) -> URL pública do aparelho.
    """
    _registrar_fontes()
    buf = io.BytesIO()
    larg_pag, alt_pag = A4
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Etiquetas de ar-condicionado")
    c.setAuthor(estabelecimento or "Controle de ar-condicionado")

    margem = 10 * mm
    espaco = 6 * mm
    larg = (larg_pag - 2 * margem - (colunas - 1) * espaco) / colunas
    alt = (alt_pag - 2 * margem - (linhas - 1) * espaco) / linhas
    por_pagina = colunas * linhas

    aparelhos = list(aparelhos)
    for i, a in enumerate(aparelhos):
        pos = i % por_pagina
        if i and pos == 0:
            c.showPage()
        col, lin = pos % colunas, pos // colunas
        x = margem + col * (larg + espaco)
        y = alt_pag - margem - (lin + 1) * alt - lin * espaco
        _desenhar_etiqueta(c, a, url_de(a), estabelecimento, x, y, larg, alt)

    if not aparelhos:
        c.setFont("DejaVu", 14)
        c.drawCentredString(larg_pag / 2, alt_pag / 2, "Nenhum aparelho selecionado.")
    c.save()
    return buf.getvalue()


def _desenhar_etiqueta(c, a, url, estabelecimento, x, y, larg, alt):
    pad = 4 * mm
    util = larg - 2 * pad

    # Linha de corte tracejada + moldura
    c.saveState()
    c.setStrokeColorRGB(0.75, 0.75, 0.75)
    c.setDash(3, 3)
    c.rect(x, y, larg, alt)
    c.restoreState()
    c.setStrokeColorRGB(*MARCA)
    c.setLineWidth(1.5)
    c.roundRect(x + 2 * mm, y + 2 * mm, larg - 4 * mm, alt - 4 * mm, 4 * mm)

    topo = y + alt - pad - 2 * mm
    cx = x + larg / 2

    logo = _logo()
    if logo is not None:
        lw, lh = logo.getSize()
        larg_logo = min(util * 0.62, 52 * mm)
        alt_logo = larg_logo * lh / lw
        c.drawImage(logo, cx - larg_logo / 2, topo - alt_logo, larg_logo, alt_logo, mask="auto")
        topo -= alt_logo + 2.5 * mm
    elif estabelecimento:
        c.setFillColorRGB(*TEXTO_2)
        _texto_ajustado(c, estabelecimento.upper(), "DejaVu", 7.5, util)
        c.drawCentredString(cx, topo - 6, estabelecimento.upper())
        topo -= 11

    # Nome em destaque (acima do QR)
    c.setFillColorRGB(*MARCA)
    tam = _texto_ajustado(c, a["nome"], "DejaVu-Bold", 17, util)
    c.drawCentredString(cx, topo - tam, a["nome"])
    topo -= tam + 3 * mm

    # Espaço reservado abaixo do QR: código + localização + rodapé
    base_reserva = 25 * mm if a["localizacao"] else 21 * mm
    lado = min(util - 6 * mm, topo - (y + base_reserva))
    img = gerar_qr(url, box_size=10, border=1)
    c.drawImage(ImageReader(img), cx - lado / 2, topo - lado, lado, lado)
    topo -= lado + 2 * mm

    # Faixa com o código
    faixa_h = 8 * mm
    faixa_w = util - 4 * mm
    c.roundRect(cx - faixa_w / 2, topo - faixa_h, faixa_w, faixa_h, 2 * mm, stroke=0, fill=1)
    c.setFillColorRGB(1, 1, 1)
    tam = _texto_ajustado(c, a["codigo"], "DejaVu-Bold", 13, faixa_w - 4 * mm)
    c.drawCentredString(cx, topo - faixa_h / 2 - tam * 0.35, a["codigo"])
    topo -= faixa_h + 1.5 * mm

    c.setFillColorRGB(*TEXTO_2)
    if a["localizacao"]:
        tam = _texto_ajustado(c, a["localizacao"], "DejaVu", 9, util)
        c.drawCentredString(cx, topo - tam, a["localizacao"])
        topo -= tam + 1.5 * mm

    c.setFillColorRGB(*SUTIL)
    c.setFont("DejaVu", 6.5)
    c.drawCentredString(cx, topo - 6.5, "Aponte a câmera do celular para consultar")
