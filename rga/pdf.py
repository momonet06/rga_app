"""PDF des notes mensuelles (ReportLab). Polices PDF standard : seuls les caractères Latin (accents français compris) sont rendus."""
import datetime as dt
import io
import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER,TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import notes as N
from .config import BASE

GREEN = colors.HexColor("#1B7F4C")
SOFT = colors.HexColor("#E3F1E9")
GRID = colors.HexColor("#D5D9D3")
CAT_COLORS = {0: "#B83227", 1: "#D99A1E", 2: "#2F6F9F", 3: "#5FA77E", 4: "#1B7F4C"}


def _t(v):
    """Texte sûr pour ReportLab : échappé, et limité à ce que les polices standard savent afficher."""
    s = str(v if v is not None else "")
    return escape(s.encode("cp1252", "replace").decode("cp1252"))


def _n(v):
    return "—" if v is None else (f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)).replace(".", ",")


def build(mois, equipe, auteur, maintenant):
    """`equipe` : liste de personnes {role, nom, groupe, note|None}. Renvoie les octets du PDF (A4 portrait)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                            title=f"Notes {N.month_label(mois)} - RGA Nabeul", author="RGA Nabeul - CRDA Nabeul")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=17, leading=21, textColor=GREEN, alignment=0, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=ss["Normal"], fontSize=9, leading=12, textColor=colors.HexColor("#5A675C"))
    sub_centre = ParagraphStyle("sub_centre", parent=sub, alignment=TA_RIGHT)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, leading=15, textColor=GREEN, spaceBefore=12, spaceAfter=5)
    cell = ParagraphStyle("cell", parent=ss["Normal"], fontSize=9, leading=11)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold", alignment=TA_CENTER, fontSize=8)
    mid = ParagraphStyle("mid", parent=cell, alignment=TA_CENTER)

    story = []
    nom_auteur='Le Responsable Régional' if _t(auteur)=='Administrateur' else _t(auteur)
    logo = os.path.join(BASE, "static", "assets", "logo.png")
    titre = [Paragraph("RGA 2026/2027 – CRDA Nabeul", h1),
             Paragraph(f"<b>Notes mensuelles – {_t(N.month_label(mois))}</b>", ParagraphStyle("m", parent=sub, fontSize=12, leading=15, textColor=colors.black)),
             Paragraph(f"Établi le {maintenant:%d/%m/%Y à %H:%M} par: {nom_auteur}", sub)]
    try:
        entete = Table([[Image(logo, width=14 * mm, height=15 * mm), titre]], colWidths=[20 * mm, None])
        entete.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(entete)
    except Exception:   # logo absent ou illisible : le document reste valable sans lui
        story += titre
    story.append(Spacer(1, 6))

    notes = [p["note"] for p in equipe if p.get("note")]
    classes = [p["note"] for p in equipe if p.get("note") and p["role"] != "chauffeur"]   # les chauffeurs n'ont pas de catégorie
    comptes = {c: sum(1 for n in classes if n["categorie"] == c) for c, _, _ in N.CATEGORIES}
    resume = [[Paragraph("<b>Notés</b>", mid)] + [Paragraph(f"<b>Cat. {c}</b><br/>{lo}–{hi} pts", mid) for c, lo, hi in N.CATEGORIES],
              [Paragraph(f"<b>{len(notes)} / {len(equipe)}</b>", mid)] + [Paragraph(f"<b>{comptes[c]}</b>", mid) for c, _, _ in N.CATEGORIES]]
    rt = Table(resume, colWidths=[30 * mm] + [30 * mm] * 5, hAlign="LEFT")
    rt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, GRID), ("BACKGROUND", (0, 0), (-1, 0), SOFT),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(rt)

    for role in N.ROLES:
        membres = [p for p in equipe if p["role"] == role]
        if not membres:
            continue
        story.append(Paragraph(f"{_t(N.PLURALS[role])} ({len(membres)})", h2))
        chauffeur, enq = role == "chauffeur", role == "enqueteur"
        if chauffeur:
            cols = ["Nom", "Superviseur", f"Jours travaillés\n(sur {N.days_in_month(mois)} jours)", f"Note /{N.TOTAL_CHAUFFEUR}"]
            widths = [64 * mm, 44 * mm, 38 * mm, 34 * mm]
        else:
            cols = ["Nom"] + (["Superviseur"] if enq else []) + ["Présence\n/3", "Rentabilité\n/8", "Qualité\n/5", "Samedis\n(pts /4)", "Note\n/20", "Cat."]
            widths = ([46 * mm, 30 * mm] if enq else [76 * mm]) + [18 * mm, 20 * mm, 16 * mm, 18 * mm, 16 * mm, 12 * mm]
            widths = [w * (180 * mm) / sum(widths) for w in widths]
        rows = [[Paragraph(_t(c).replace("\n", "<br/>"), head) for c in cols]]
        style = [("BACKGROUND", (0, 0), (-1, 0), GREEN), ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        for i, p in enumerate(membres, 1):
            n = p.get("note")
            cat = Paragraph(f'<font color="{CAT_COLORS[n["categorie"]]}"><b>{n["categorie"]}</b></font>', mid) if n and not chauffeur else Paragraph("—", mid)
            tot = Paragraph(f"<b>{_n(n['total'])}</b>" if n else "Non noté", mid)
            if chauffeur:
                rows.append([Paragraph(_t(p["nom"]), cell), Paragraph(_t(p.get("groupe")), cell), Paragraph(_n(n["jours"]) if n else "—", mid), tot])
            else:
                vals = [Paragraph(_n(n[k]) if n else "—", mid) for k in ("presence", "rentabilite", "qualite")]
                sat = Paragraph(f"{n['samedis']} ({min(n['samedis'], N.BAREME['samedis'])})" if n else "—", mid)
                rows.append([Paragraph(_t(p["nom"]), cell)] + ([Paragraph(_t(p.get("groupe")), cell)] if enq else []) + vals + [sat, tot, cat])
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F6F8F5")))
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle(style))
        story.append(t)

    lg = [#Paragraph("<b>Catégories</b> : " + " · ".join(f"{c} = {lo} à {hi} pts" for c, lo, hi in N.CATEGORIES), sub),
          #Paragraph("Superviseurs et Enquêteurs : Présence /3 + Rentabilité /8 + Qualité /5 + 1 pt par samedi travaillé (4 max). "
          #          f"Chauffeurs : jours travaillés / {N.JOURS_REF} × {N.TOTAL_CHAUFFEUR}, plafonné à {N.TOTAL_CHAUFFEUR}.", sub)*/,
         Paragraph("<b style='text-align:center;'>Signature</b>",sub_centre)]
    story += [Spacer(1, 10), KeepTogether(lg)]

    def pied(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#5A675C"))
        canvas.drawString(15 * mm, 9 * mm, f"RGA Nabeul – Notes {N.month_label(mois)}")
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=pied, onLaterPages=pied)
    return buf.getvalue()
