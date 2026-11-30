"""PDF sobres à signer : split sheet et contrat de licence (reportlab, polices standard Helvetica)."""
from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

from . import contracts

INK = colors.HexColor("#17171A")
TEXT2 = colors.HexColor("#3D3C39")
MUTED = colors.HexColor("#74726C")
RULE = colors.HexColor("#CFCCC3")
SOFT = colors.HexColor("#F0EFEB")
ACCENT = colors.HexColor("#FF5A1F")
BAD = colors.HexColor("#D02F35")
BAD_SOFT = colors.HexColor("#FBE2E2")
WARN_SOFT = colors.HexColor("#FBF0D5")

MARGIN = 18 * mm
WIDTH = A4[0] - 2 * MARGIN

S = {
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=19, leading=23, textColor=INK, spaceAfter=2),
    "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=10.5, leading=14, textColor=MUTED),
    "section": ParagraphStyle("section", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=MUTED,
                              spaceBefore=12, spaceAfter=5),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.4, leading=13.2, textColor=TEXT2,
                           alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=10.5, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8.6, leading=10.8, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=8.6, leading=10.8, textColor=INK),
    "head": ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=MUTED),
    "art": ParagraphStyle("art", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=INK,
                          spaceBefore=9, spaceAfter=3),
    "kvk": ParagraphStyle("kvk", fontName="Helvetica", fontSize=8, leading=10, textColor=MUTED),
    "kvv": ParagraphStyle("kvv", fontName="Helvetica-Bold", fontSize=9.6, leading=12, textColor=INK),
}

MONTHS_LONG = contracts.MONTHS_LONG


def esc(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def p(text: Any, style: str = "body") -> Paragraph:
    return Paragraph(esc(text).replace("\n", "<br/>"), S[style])


def pct(value: Any) -> str:
    return contracts.fmt_pct(value)


def section(title: str) -> list:
    rule = Table([[""]], colWidths=[WIDTH], rowHeights=[0.6])
    rule.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, -1), 0.6, RULE)]))
    return [Paragraph(esc(title.upper()), S["section"]), rule, Spacer(1, 5)]


def kv_grid(items: list[tuple[str, str]], cols: int = 3) -> Table:
    cells = [[p(k, "kvk"), p(v or "—", "kvv")] for k, v in items]
    rows = []
    for i in range(0, len(cells), cols):
        chunk = cells[i:i + cols]
        while len(chunk) < cols:
            chunk.append(["", ""])
        rows.append([[c[0], c[1]] for c in chunk])
    table = Table(rows, colWidths=[WIDTH / cols] * cols)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    return table


def data_table(header: list[str], rows: list[list[Any]], widths: list[float], total_row: list[Any] | None = None,
               num_cols: tuple[int, ...] = (), bad_cells: list[tuple[int, int]] | None = None) -> Table:
    data = [[Paragraph(esc(h.upper()), S["head"]) for h in header]]
    for r in rows:
        data.append([c if isinstance(c, Paragraph) else p(c, "cell") for c in r])
    if total_row:
        data.append([c if isinstance(c, Paragraph) else p(c, "cellb") for c in total_row])
    table = Table(data, colWidths=[w * WIDTH for w in widths], repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), SOFT),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, RULE),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("BOX", (0, 0), (-1, -1), 0.6, RULE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    for c in num_cols:
        style.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    if total_row:
        style += [("LINEABOVE", (0, -1), (-1, -1), 0.9, INK), ("BACKGROUND", (0, -1), (-1, -1), colors.white)]
    for (col, row) in bad_cells or []:
        style += [("BACKGROUND", (col, row), (col, row), BAD_SOFT), ("TEXTCOLOR", (col, row), (col, row), BAD)]
    table.setStyle(TableStyle(style))
    return table


def callout(text: str, tone: str = "warn") -> Table:
    t = Table([[p(text, "body")]], colWidths=[WIDTH])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BAD_SOFT if tone == "bad" else WARN_SOFT),
        ("LINEBEFORE", (0, 0), (0, -1), 2.2, BAD if tone == "bad" else colors.HexColor("#A86E00")),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return t


def signature_grid(people: list[tuple[str, str]], cols: int = 2) -> Table:
    """people = [(nom, sous-titre)] ; chaque case : nom, mention, date, zone de signature."""
    boxes = []
    for name, subtitle in people:
        inner = Table([
            [p(name or "____________________", "cellb")],
            [p(subtitle, "small")],
            [p("Mention « Lu et approuvé » et date : ____ / ____ / ________", "small")],
            [Spacer(1, 22 * mm)],
            [p("Signature", "small")],
        ], colWidths=[WIDTH / cols - 8])
        inner.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.6, RULE),
            ("LINEABOVE", (0, 4), (-1, 4), 0.4, RULE),
            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        boxes.append(inner)
    rows = []
    for i in range(0, len(boxes), cols):
        chunk = boxes[i:i + cols]
        while len(chunk) < cols:
            chunk.append("")
        rows.append(chunk)
    grid = Table(rows, colWidths=[WIDTH / cols] * cols)
    grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return grid


def _canvas_class(header_left: str, footer_left: str):
    class NumberedCanvas(rl_canvas.Canvas):
        """Ajoute en-tête, pied de page et « page x / y » (deux passes)."""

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

        def _decorate(self, total: int) -> None:
            w, h = A4
            self.setFillColor(ACCENT)
            self.rect(MARGIN, h - 11 * mm, 14 * mm, 1.4 * mm, stroke=0, fill=1)
            self.setFillColor(MUTED)
            self.setFont("Helvetica-Bold", 7.2)
            self.drawString(MARGIN + 17 * mm, h - 11 * mm, header_left.upper())
            self.setFont("Helvetica", 7.2)
            self.setStrokeColor(RULE)
            self.setLineWidth(0.5)
            self.line(MARGIN, 12 * mm, w - MARGIN, 12 * mm)
            self.drawString(MARGIN, 8 * mm, footer_left)
            self.drawRightString(w - MARGIN, 8 * mm, f"Page {self._pageNumber} / {total}")

    return NumberedCanvas


def _build(story: list, title: str, header: str, footer: str) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=17 * mm,
                            bottomMargin=18 * mm, title=title, author="Jédusor OS", creator="Jédusor OS")
    doc.build(story, canvasmaker=_canvas_class(header, footer))
    return buf.getvalue()


def long_date(value: Any) -> str:
    return contracts.fmt_date(value)


# ---------- Split sheet ----------

def split_sheet_pdf(sheet: dict[str, Any], me: dict[str, str] | None = None) -> bytes:
    track = sheet["track"]
    people = sheet["contributors"]
    val = sheet["validation"]
    instrumental = bool(track.get("split_instrumental"))
    the_date = sheet.get("split_date") or date.today().isoformat()
    dur = track.get("duration_sec")
    story: list = [
        Paragraph("Feuille de répartition des droits", S["h1"]),
        Paragraph(f"Split sheet · « {esc(track['title'])} » · établie le {esc(long_date(the_date))}", S["sub"]),
        Spacer(1, 8),
    ]
    if not val["ok"]:
        story += [callout("Répartition incomplète — ne pas faire signer en l'état. " + " ".join(val["errors"]), "bad"),
                  Spacer(1, 4)]
    story += section("Œuvre")
    story.append(kv_grid([
        ("Titre", track["title"]),
        ("Artiste(s) principal(aux)", track.get("main_artists") or "—"),
        ("Featuring", track.get("feat_artists") or "—"),
        ("Producteur(s)", track.get("producers") or "—"),
        ("Durée", f"{dur // 60}:{dur % 60:02d}" if dur else "—"),
        ("ISRC", track.get("isrc_display") or "—"),
        ("BPM / tonalité", " · ".join(x for x in [f"{track['bpm']:g} BPM" if track.get("bpm") else "",
                                                 track.get("musical_key") or ""] if x) or "—"),
        ("Date de sortie", long_date(track["release_date"]) if track.get("release_date") else "—"),
        ("Type", "Instrumentale" if instrumental else "Œuvre avec paroles"),
    ]))

    story += section("Contributeurs")
    story.append(data_table(
        ["Nom légal", "Nom d'artiste", "Rôle(s)", "Société / IPI", "E-mail"],
        [[c["legal_name"] or "—", c["artist_name"] or "—", ", ".join(c["roles_list"]) or "—",
          " · ".join(x for x in [c["pro"], f"IPI {c['ipi']}" if c["ipi"] else ""] if x) or "—", c["email"] or "—"]
         for c in people] or [["—", "—", "—", "—", "—"]],
        [0.22, 0.18, 0.22, 0.17, 0.21]))

    cols = val["columns"]
    n = len(people)
    bad_author = []
    for ci, key in ((2, "lyrics_share"), (3, "music_share")):
        if not cols[key]["ok"]:
            bad_author.append((ci, n + 1))
    story += section("Droits d'auteur — édition et gestion collective (SACEM)")
    story.append(Paragraph("Part de chaque contributeur dans l'œuvre : paroles et musique sont réparties "
                           "séparément, chaque colonne totalise 100 %." + (
                               " Œuvre instrumentale : pas de part paroles." if instrumental else ""), S["small"]))
    story.append(Spacer(1, 4))
    story.append(data_table(
        ["Contributeur", "Rôle(s)", "Paroles", "Musique"],
        [[c["display"] or "—", ", ".join(c["roles_list"]) or "—",
          "—" if instrumental else pct(c["lyrics_share"]), pct(c["music_share"])] for c in people],
        [0.34, 0.34, 0.16, 0.16],
        total_row=["Total", "", "—" if instrumental else pct(cols["lyrics_share"]["total"]),
                   pct(cols["music_share"]["total"])],
        num_cols=(2, 3), bad_cells=bad_author))

    story += section("Master — droits sur l'enregistrement")
    story.append(data_table(
        ["Contributeur", "Rôle(s)", "Part master"],
        [[c["display"] or "—", ", ".join(c["roles_list"]) or "—", pct(c["master_share"])] for c in people],
        [0.42, 0.42, 0.16],
        total_row=["Total", "", pct(cols["master_share"]["total"])], num_cols=(2,),
        bad_cells=[(2, n + 1)] if not cols["master_share"]["ok"] else []))

    story += section("Engagements")
    for text in [
        "Les signataires reconnaissent avoir participé à la création de l'œuvre ci-dessus et acceptent la "
        "répartition indiquée. Elle s'applique à toutes les exploitations de l'œuvre et de son enregistrement, "
        "sur tous supports et dans le monde entier.",
        "Les parts « droits d'auteur » servent de base à la déclaration de l'œuvre auprès de la SACEM ou de "
        "toute société de gestion collective. Les parts « master » répartissent les revenus de l'enregistrement, "
        "sauf accord écrit contraire (contrat de distribution, de licence ou d'artiste).",
        "Toute modification de cette répartition nécessite un nouvel accord signé par tous les contributeurs.",
    ]:
        story += [p(text), Spacer(1, 4)]

    sign = section("Signatures")
    sign.append(signature_grid([(f"{c['legal_name'] or c['artist_name']}"
                                 + (f" ({c['artist_name']})" if c["legal_name"] and c["artist_name"] else ""),
                                 ", ".join(c["roles_list"]) or "Contributeur") for c in people]
                               or [("", "Contributeur")]))
    story.append(KeepTogether(sign))
    return _build(story, f"Split sheet — {track['title']}", f"Split sheet · {track['title']}",
                  f"« {track['title']} » — feuille de répartition des droits · Jédusor OS")


# ---------- Contrat de licence ----------

def license_pdf(lic: dict[str, Any]) -> bytes:
    kind = contracts.LICENSE_TYPES.get(lic.get("license_type"), contracts.LICENSE_TYPES["mp3"])
    parts = contracts.parties(lic)
    story: list = [
        Paragraph("Contrat de licence d'exploitation", S["h1"]),
        Paragraph(f"{esc(kind['label'])} · instrumental « {esc(lic['beat_title'])} »", S["sub"]),
        Spacer(1, 8),
        callout(contracts.DISCLAIMER, "bad" if kind["exclusive"] else "warn"),
    ]
    story += section("Entre les soussignés")
    story += [p(parts["producer"]), Spacer(1, 3), p("Et"), Spacer(1, 3), p(parts["licensee"]), Spacer(1, 2)]
    story += section("Conditions essentielles")
    story.append(kv_grid(contracts.summary_rows(lic), cols=3))
    story += section("Articles")
    for art in contracts.build_articles(lic):
        block = [Paragraph(f"Article {art['number']} — {esc(art['title'])}", S["art"])]
        for para in art["paragraphs"]:
            block += [p(para), Spacer(1, 3)]
        story.append(KeepTogether(block))
    sign = section("Signatures") + [
        p("Fait à ____________________, le ____ / ____ / ________, en deux exemplaires originaux."),
        Spacer(1, 8),
        signature_grid([
            (lic.get("producer_legal") or lic.get("producer_artist") or "", "Le Concédant (producteur)"),
            (lic.get("licensee_legal") or lic.get("licensee_artist") or "", "Le Licencié (artiste)"),
        ]),
    ]
    story.append(KeepTogether(sign))
    return _build(story, f"Licence — {lic['beat_title']}", f"Licence {kind['short']} · {lic['beat_title']}",
                  f"Contrat de licence — « {lic['beat_title']} » · modèle indicatif Jédusor OS")
