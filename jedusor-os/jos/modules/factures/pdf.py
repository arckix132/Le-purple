"""Rendu PDF des devis / factures / avoirs (reportlab).

Mise en page sobre : grille à deux colonnes, typographie sans empattement (Arial / Liberation Sans
embarquée si disponible, sinon Helvetica), un seul filet d'accent orange près du titre et au-dessus du total.
Le contenu vient de `mentions.build_view`, le même modèle que l'aperçu HTML.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, Image, KeepTogether, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

INK = colors.HexColor("#17171A")
TEXT2 = colors.HexColor("#3D3C39")
MUTED = colors.HexColor("#74726C")
RULE = colors.HexColor("#E2E0D9")
SOFT = colors.HexColor("#F6F5F2")
ACCENT = colors.HexColor("#FF5A1F")

PAGE_W, PAGE_H = A4
MARGIN_X = 18 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X

_FONT_CANDIDATES = [
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
]
_FONTS: tuple[str, str] | None = None


def fonts() -> tuple[str, str]:
    """Police embarquée (requis pour PDF/A) si on en trouve une ; sinon Helvetica standard."""
    global _FONTS
    if _FONTS:
        return _FONTS
    for regular, bold in _FONT_CANDIDATES:
        if Path(regular).is_file() and Path(bold).is_file():
            try:
                pdfmetrics.registerFont(TTFont("JosSans", regular))
                pdfmetrics.registerFont(TTFont("JosSans-Bold", bold))
                _FONTS = ("JosSans", "JosSans-Bold")
                return _FONTS
            except Exception:  # police illisible : on essaie la suivante
                continue
    _FONTS = ("Helvetica", "Helvetica-Bold")
    return _FONTS


def _styles() -> dict[str, ParagraphStyle]:
    reg, bold = fonts()
    base = ParagraphStyle("base", fontName=reg, fontSize=8.8, leading=12, textColor=TEXT2)
    return {
        "base": base,
        "small": ParagraphStyle("small", parent=base, fontSize=7.6, leading=10.2, textColor=MUTED),
        "label": ParagraphStyle("label", parent=base, fontName=bold, fontSize=6.8, leading=9, textColor=MUTED),
        "headline": ParagraphStyle("headline", parent=base, fontName=bold, fontSize=13, leading=16, textColor=INK),
        "title": ParagraphStyle("title", parent=base, fontName=bold, fontSize=20, leading=23, textColor=INK,
                                alignment=TA_RIGHT),
        "number": ParagraphStyle("number", parent=base, fontSize=10, leading=13, textColor=TEXT2, alignment=TA_RIGHT),
        "strong": ParagraphStyle("strong", parent=base, fontName=bold, textColor=INK),
        "line": ParagraphStyle("line", parent=base, fontName=bold, fontSize=8.8, leading=11.5, textColor=INK),
        "desc": ParagraphStyle("desc", parent=base, fontSize=7.8, leading=10.4, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=base, alignment=TA_RIGHT),
        "th": ParagraphStyle("th", parent=base, fontName=bold, fontSize=6.8, leading=9, textColor=MUTED),
        "th_r": ParagraphStyle("th_r", parent=base, fontName=bold, fontSize=6.8, leading=9, textColor=MUTED,
                               alignment=TA_RIGHT),
        "meta_l": ParagraphStyle("meta_l", parent=base, fontSize=8, leading=11, textColor=MUTED, alignment=TA_LEFT),
        "meta_v": ParagraphStyle("meta_v", parent=base, fontSize=8.6, leading=11, textColor=INK, alignment=TA_RIGHT),
        "tot_l": ParagraphStyle("tot_l", parent=base, textColor=MUTED),
        "tot_v": ParagraphStyle("tot_v", parent=base, textColor=INK, alignment=TA_RIGHT),
        "grand_l": ParagraphStyle("grand_l", parent=base, fontName=bold, fontSize=10.5, leading=14, textColor=INK),
        "grand_v": ParagraphStyle("grand_v", parent=base, fontName=bold, fontSize=12, leading=14, textColor=INK,
                                  alignment=TA_RIGHT),
        "mention": ParagraphStyle("mention", parent=base, fontSize=7.2, leading=9.6, textColor=MUTED),
    }


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)


def _label(text: str, st: dict[str, ParagraphStyle]) -> Paragraph:
    # petites capitales espacées
    return Paragraph(f'<font name="{st["label"].fontName}">{escape(text.upper())}</font>', st["label"])


class AccentBar(Flowable):
    """Filet d'accent court, aligné à droite (au-dessus du titre)."""

    def __init__(self, width: float, length: float = 16 * mm, thickness: float = 1.6, align: str = "right"):
        super().__init__()
        self.width, self.length, self.thickness, self.align = width, length, thickness, align
        self.height = thickness + 5

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        x = self.width - self.length if self.align == "right" else 0
        self.canv.setFillColor(ACCENT)
        self.canv.rect(x, self.height - self.thickness, self.length, self.thickness, stroke=0, fill=1)


def _logo(path: str | None, max_w: float = 42 * mm, max_h: float = 15 * mm) -> Image | None:
    if not path:
        return None
    try:
        reader = ImageReader(path)
        w, h = reader.getSize()
    except Exception:
        return None
    ratio = min(max_w / w, max_h / h)
    img = Image(path, width=w * ratio, height=h * ratio, mask="auto")
    img.hAlign = "LEFT"
    return img


def _numbered_canvas(view: dict[str, Any]):
    reg, _bold = fonts()

    class NumberedCanvas(rl_canvas.Canvas):
        """Pied de page « page x / y » (deux passes)."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved: list[dict] = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self._decorate(total)
                super().showPage()
            super().save()

        def _decorate(self, total: int):
            y = 12 * mm
            self.setStrokeColor(RULE)
            self.setLineWidth(0.5)
            self.line(MARGIN_X, y + 4.2 * mm, PAGE_W - MARGIN_X, y + 4.2 * mm)
            self.setFont(reg, 6.8)
            self.setFillColor(MUTED)
            self.drawString(MARGIN_X, y, view["footer"][:150])
            self.drawRightString(PAGE_W - MARGIN_X, y, f"{view['number']} · page {self._pageNumber} / {total}")

    return NumberedCanvas


def _watermark(canv: rl_canvas.Canvas, _doc) -> None:
    reg, bold = fonts()
    canv.saveState()
    canv.setFillColor(colors.HexColor("#EDEBE6"))
    canv.setFont(bold, 86)
    canv.translate(PAGE_W / 2, PAGE_H / 2)
    canv.rotate(35)
    canv.drawCentredString(0, -30, "BROUILLON")
    canv.restoreState()


def render_pdf(view: dict[str, Any]) -> bytes:
    st = _styles()
    reg, bold = fonts()
    buf = io.BytesIO()
    top, bottom_margin = 16 * mm, 22 * mm
    doc = BaseDocTemplate(
        buf, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=top, bottomMargin=bottom_margin,
        title=f"{view['title']} {view['number']}", author=view["headline"], subject=view["subject"] or view["title"],
        creator="Jédusor OS", lang="fr-FR",
    )
    frame = Frame(MARGIN_X, bottom_margin, CONTENT_W, PAGE_H - top - bottom_margin,
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame],
                                       onPage=_watermark if view["draft"] else (lambda c, d: None))])
    story: list[Any] = []

    # ---------------------------------------------------------------- en-tête
    left: list[Any] = []
    logo = _logo(view.get("logo_path"))
    if logo:
        left += [logo, Spacer(1, 4 * mm)]
    left.append(_p(view["headline"], st["headline"]))
    left.append(Spacer(1, 1.5 * mm))
    for ln in view["issuer_lines"]:
        left.append(_p(ln, st["base"]))
    if view["issuer_contact"]:
        left.append(Spacer(1, 1.5 * mm))
        left.append(_p("  ·  ".join(view["issuer_contact"]), st["small"]))
    if view["issuer_ids"]:
        left.append(_p("  ·  ".join(view["issuer_ids"]), st["small"]))

    meta = Table([[_p(k, st["meta_l"]), _p(v, st["meta_v"])] for k, v in view["meta"]],
                 colWidths=[28 * mm, 44 * mm], hAlign="RIGHT")
    meta.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
    ]))
    title_style = st["title"] if len(view["title"]) <= 10 else ParagraphStyle(
        "title_long", parent=st["title"], fontSize=14.5, leading=18)
    right = [AccentBar(70 * mm), _p(view["title"].upper(), title_style),
             _p(view["number"], st["number"]), Spacer(1, 4 * mm), meta]

    head = Table([[left, right]], colWidths=[CONTENT_W - 72 * mm, 72 * mm])
    head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story += [head, Spacer(1, 10 * mm)]

    # ---------------------------------------------------------------- parties
    def party(label: str, lines: list[str], extra: list[str]) -> list[Any]:
        out: list[Any] = [_label(label, st), Spacer(1, 1.6 * mm)]
        for i, ln in enumerate(lines):
            out.append(_p(ln, st["strong"] if i == 0 else st["base"]))
        if extra:
            out.append(Spacer(1, 1 * mm))
            out.append(_p("  ·  ".join(extra), st["small"]))
        return out

    client_block = party(view["client_label"], view["client_lines"], view["client_ids"])
    side_block: list[Any] = []
    if view["delivery_lines"]:
        side_block = party("Adresse de livraison", view["delivery_lines"], [])
    parties = Table([[client_block, side_block]], colWidths=[CONTENT_W / 2, CONTENT_W / 2])
    parties.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story += [parties, Spacer(1, 8 * mm)]

    if view["subject"]:
        story += [_label("Objet", st), Spacer(1, 1.2 * mm), _p(view["subject"], st["strong"]), Spacer(1, 6 * mm)]

    # ---------------------------------------------------------------- lignes
    cols = [("Désignation", None, "th"), ("Qté", 22 * mm, "th_r"), ("PU HT", 24 * mm, "th_r")]
    if view["show_discount"]:
        cols.append(("Remise", 16 * mm, "th_r"))
    if view["show_vat"]:
        cols.append(("TVA", 14 * mm, "th_r"))
    cols.append(("Total HT", 26 * mm, "th_r"))
    fixed = sum(w for _, w, _ in cols if w)
    widths = [CONTENT_W - fixed if w is None else w for _, w, _ in cols]
    data = [[_p(t, st[s]) for t, _, s in cols]]
    for ln in view["lines"]:
        desig: list[Any] = [_p(ln["label"], st["line"])]
        if ln["description"]:
            desig.append(_p(ln["description"], st["desc"]))
        row = [desig, _p(ln["qty"], st["cell"]), _p(ln["pu"], st["cell"])]
        if view["show_discount"]:
            row.append(_p(ln["discount"], st["cell"]))
        if view["show_vat"]:
            row.append(_p(ln["vat"], st["cell"]))
        row.append(_p(ln["total"], ParagraphStyle("tot", parent=st["cell"], textColor=INK)))
        data.append(row)
    if len(data) == 1:
        data.append([_p("Aucune ligne", st["desc"])] + [""] * (len(cols) - 1))
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (1, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, 0), 0), ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        ("TOPPADDING", (0, 1), (-1, -1), 6), ("BOTTOMPADDING", (0, 1), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 0.8, INK),
    ]))
    story += [table, Spacer(1, 5 * mm)]

    # ---------------------------------------------------------------- totaux + règlement / accord
    tot_rows = [[_p(k, st["tot_l"]), _p(v, st["tot_v"])] for k, v in view["total_rows"]]
    tot_rows.append([_p(view["grand"][0], st["grand_l"]), _p(view["grand"][1], st["grand_v"])])
    totals = Table(tot_rows, colWidths=[38 * mm, 34 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LINEABOVE", (0, -1), (-1, -1), 1.2, ACCENT),
        ("TOPPADDING", (0, -1), (-1, -1), 6),
    ]))

    aside: list[Any] = []
    if view["payment"]:
        aside += [_label("Règlement", st), Spacer(1, 1.6 * mm)]
        pay = Table([[_p(k, st["meta_l"]), _p(v, st["base"])] for k, v in view["payment"]],
                    colWidths=[26 * mm, CONTENT_W - 72 * mm - 32 * mm])
        pay.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        aside.append(pay)
    if view["acceptance"]:
        box = Table([[_p("Bon pour accord — date et signature du client", st["small"])], [""]],
                    colWidths=[CONTENT_W - 72 * mm - 10 * mm], rowHeights=[None, 22 * mm])
        box.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.6, RULE), ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
        ]))
        aside.append(box)
    bottom = Table([[aside, totals]], colWidths=[CONTENT_W - 72 * mm, 72 * mm])
    bottom.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story += [KeepTogether([bottom]), Spacer(1, 8 * mm)]

    # ---------------------------------------------------------------- notes et mentions
    if view["notes"]:
        story += [KeepTogether([_label("Notes", st), Spacer(1, 1.2 * mm), _p(view["notes"], st["base"])]),
                  Spacer(1, 6 * mm)]
    if view["mentions"]:
        block: list[Any] = [_label("Mentions légales", st), Spacer(1, 1.2 * mm)]
        block += [_p(m, st["mention"]) for m in view["mentions"]]
        story.append(KeepTogether(block))

    doc.build(story, canvasmaker=_numbered_canvas(view))
    return buf.getvalue()
