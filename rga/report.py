"""Rapport PDF d'avancement du travail par délégation (administrateur) : par jour, par semaine et par mois, avec graphiques.

- `analyse()` : calculs purs (sans Flask ni MongoDB), testables seuls.
- `build()` : mise en page ReportLab (A4 paysage). Les graphiques (courbes, histogrammes) sont dessinés avec `reportlab.graphics` :
  aucune dépendance supplémentaire. Polices PDF standard : seuls les caractères Latin (accents français compris) sont rendus.

Définitions (les mêmes que le tableau de bord) :
  réalisé    = somme de `nbre_Entretien` du suivi ;
  prévu      = somme de `expl` des ZDA de la délégation ;
  avancement = réalisé / prévu, plafonné à 100 % ;
  semaine    = semaine ISO (du lundi au dimanche) ; mois = mois civil.
"""
import datetime as dt
import io
import math
import os
from collections import Counter
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.linecharts import HorizontalLineChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .config import BASE

GREEN = colors.HexColor("#1B7F4C")
SOFT = colors.HexColor("#E3F1E9")
GRID = colors.HexColor("#D5D9D3")
BLUE = colors.HexColor("#2F6F9F")
AMBER = colors.HexColor("#D99A1E")
GREY = colors.HexColor("#5A675C")
HEAT = colors.HexColor("#5FA77E")   # couleur des cases les plus chargées des matrices

DAYS_CHART = 30      # jours affichés dans les courbes
DAYS_MATRIX = 14     # jours affichés dans le tableau délégation x jour
WEEKS = 12           # semaines affichées (graphiques et tableau)
MONTHS = 12          # mois affichés (graphiques et tableau)
MAX_SPAN_DAYS = 3660  # période maximale demandée (10 ans)

MOIS_COURTS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
MOIS = ("Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre")


# --------------------------------------------------------------------------- calculs purs

def week_start(d):
    return d - dt.timedelta(days=d.weekday())


def month_start(d):
    return d.replace(day=1)


def _add_months(d, k):
    n = d.year * 12 + d.month - 1 + k
    return dt.date(n // 12, n % 12 + 1, 1)


def last_days(start, end, n):
    """Les `n` derniers jours jusqu'à `end`, sans remonter avant `start`."""
    first = max(start, end - dt.timedelta(days=n - 1))
    return [first + dt.timedelta(days=i) for i in range((end - first).days + 1)]


def last_weeks(start, end, n):
    """Lundis des `n` dernières semaines jusqu'à celle de `end`, sans remonter avant la semaine de `start`."""
    last, first = week_start(end), week_start(start)
    k = min(n, (last - first).days // 7 + 1)
    return [last - dt.timedelta(days=7 * i) for i in range(k - 1, -1, -1)]


def last_months(start, end, n):
    last, first = month_start(end), month_start(start)
    k = min(n, (last.year - first.year) * 12 + last.month - first.month + 1)
    return [_add_months(last, -i) for i in range(k - 1, -1, -1)]


class Serie:
    """Entretiens d'une délégation (ou de l'ensemble) comptés par jour, par semaine et par mois."""

    def __init__(self):
        self.day, self.week, self.month = Counter(), Counter(), Counter()
        self.total = 0

    def add(self, d, n):
        self.day[d] += n
        self.week[week_start(d)] += n
        self.month[month_start(d)] += n
        self.total += n

    @property
    def jours(self):
        """Nombre de jours où au moins un entretien a été saisi."""
        return sum(1 for v in self.day.values() if v)

    @property
    def derniere(self):
        vus = [d for d, v in self.day.items() if v]
        return max(vus) if vus else None

    @property
    def moyenne(self):
        return self.total / self.jours if self.jours else 0.0


def analyse(rows, noms, prevus, du=None, au=None, today=None):
    """`rows` : (date, délégation, nombre d'entretiens) ; `noms` : délégations du référentiel (dans l'ordre) ;
    `prevus` : {délégation: entretiens prévus}. `du`/`au` bornent la période (inclus). Renvoie un dict prêt pour `build()`."""
    today = today or dt.date.today()
    rows = [(d, g, int(n)) for d, g, n in rows if d and (du is None or d >= du) and (au is None or d <= au)]
    par, tout = {}, Serie()
    for d, g, n in rows:
        par.setdefault(g, Serie()).add(d, n)
        tout.add(d, n)
    dates = [d for d, _, _ in rows]
    start = du or (min(dates) if dates else today)
    end = au or max([today] + dates)
    if end < start:
        end = start
    ordre = list(dict.fromkeys(list(noms) + sorted(g for g in par if g not in noms)))   # référentiel d'abord, puis noms inconnus
    for g in ordre:
        par.setdefault(g, Serie())
    return dict(start=start, end=end, du=du, au=au, noms=ordre, par=par, tout=tout,
                prevus={g: int(prevus.get(g, 0)) for g in ordre},
                days=last_days(start, end, DAYS_CHART), mdays=last_days(start, end, DAYS_MATRIX),
                weeks=last_weeks(start, end, WEEKS), months=last_months(start, end, MONTHS))


def avancement(realise, prevu):
    return min(100.0, realise / prevu * 100) if prevu else 0.0


def moyenne_mobile(serie, days, k=7):
    """Moyenne des `k` derniers jours (jour courant compris) pour chaque jour de `days`."""
    out = []
    for d in days:
        win = [serie.day.get(d - dt.timedelta(days=i), 0) for i in range(k)]
        out.append(round(sum(win) / k, 2))
    return out


# --------------------------------------------------------------------------- texte

def _t(v):
    """Texte sûr pour ReportLab : échappé, et limité à ce que les polices standard savent afficher."""
    s = str(v if v is not None else "")
    return escape(s.encode("cp1252", "replace").decode("cp1252"))


def _plain(v):
    """Texte brut (graphiques) : limité aux caractères des polices standard, sans échappement XML."""
    return str(v if v is not None else "").encode("cp1252", "replace").decode("cp1252")


def _n(v):
    return f"{int(v):,}".replace(",", " ")


def _f(v, dec=1):
    return f"{v:.{dec}f}".replace(".", ",")


def _dm(d):
    return f"{d:%d/%m}"


def _dmy(d):
    return f"{d:%d/%m/%Y}"


def _semaine(d):
    return f"S{d.isocalendar()[1]:02d}"


def _mois(d, court=True):
    return f"{(MOIS_COURTS if court else MOIS)[d.month - 1]} {d.year}"


def periode_label(a):
    if a["du"] or a["au"]:
        return f"Période : du {_dmy(a['start'])} au {_dmy(a['end'])}"
    return f"Toute la période de saisie : du {_dmy(a['start'])} au {_dmy(a['end'])}"


# --------------------------------------------------------------------------- graphiques

def _nice(mx):
    """(pas, maximum) entiers « ronds » pour l'axe des valeurs."""
    mx = max(1, mx)
    raw = mx / 5
    mag = 10 ** math.floor(math.log10(raw))
    step = next((m * mag for m in (1, 2, 5, 10) if m * mag >= raw), 10 * mag)
    step = max(1, int(step))
    return step, int(math.ceil(mx / step) * step)


def _skip(names, max_labels):
    """Garde au plus `max_labels` étiquettes (la dernière est toujours conservée) pour que l'axe reste lisible."""
    step = max(1, math.ceil(len(names) / max_labels))
    return [_plain(n) if (len(names) - 1 - i) % step == 0 else "" for i, n in enumerate(names)]


def _rot(ch, rot):
    """Libellés de l'axe inclinés (noms longs) : on laisse plus de place en bas du graphique."""
    ax = ch.categoryAxis.labels
    if rot:
        ax.angle, ax.boxAnchor, ax.dx, ax.dy = 40, "ne", 3, -2
        ch.y, ch.height = ch.y + 26, ch.height - 26


def _legend(d, items, x, y):
    for name, col in items:
        d.add(Rect(x, y, 7, 7, fillColor=col, strokeColor=None))
        d.add(String(x + 10, y + 1, _plain(name), fontSize=7, fontName="Helvetica", fillColor=GREY))
        x += 16 + 4.2 * len(name)


def _frame(w, h, title, legend):
    d = Drawing(w, h)
    d.add(String(2, h - 9, _plain(title), fontSize=9, fontName="Helvetica-Bold", fillColor=colors.HexColor("#1A261C")))
    if legend:
        _legend(d, legend, max(150, w - sum(16 + 4.2 * len(n) for n, _ in legend) - 4), h - 10)
    return d


def line_chart(w, h, title, labels, series, max_labels=15, rot=False):
    """Courbes. `series` : [(nom, valeurs, couleur)]. Valeurs entières, axe partant de zéro."""
    d = _frame(w, h, title, [(n, c) for n, _, c in series] if len(series) > 1 else None)
    if not labels:
        d.add(String(w / 2, h / 2 - 10, "Aucune donnée", fontSize=9, fontName="Helvetica", textAnchor="middle", fillColor=GREY))
        return d
    ch = HorizontalLineChart()
    ch.x, ch.y, ch.width, ch.height = 34, 20, w - 44, h - 42
    ch.data = [tuple(v) for _, v, _ in series]
    ch.categoryAxis.categoryNames = _skip(labels, max_labels)
    ch.categoryAxis.labels.fontSize = 6.5
    ch.categoryAxis.labels.fontName = "Helvetica"
    _rot(ch, rot)
    ch.categoryAxis.labels.boxAnchor = "n"
    ch.categoryAxis.labels.dy = -3
    ch.categoryAxis.strokeColor = GRID
    step, top = _nice(max(max(v) for _, v, _ in series))
    ch.valueAxis.valueMin, ch.valueAxis.valueMax, ch.valueAxis.valueStep = 0, top, step
    ch.valueAxis.labelTextFormat = "%d"
    ch.valueAxis.labels.fontSize = 7
    ch.valueAxis.labels.fontName = "Helvetica"
    ch.valueAxis.strokeColor = GRID
    ch.valueAxis.gridStrokeColor = GRID
    ch.valueAxis.visibleGrid = True
    for i, (_, _, col) in enumerate(series):
        ch.lines[i].strokeColor = col
        ch.lines[i].strokeWidth = 1.8 if i == 0 else 1.2
        if i > 0:
            ch.lines[i].strokeDashArray = (3, 2)
    d.add(ch)
    return d


def bar_chart(w, h, title, labels, series, fmt="%d", max_labels=18, nice=True, rot=False):
    """Histogramme (barres groupées si plusieurs séries). `series` : [(nom, valeurs, couleur)]."""
    d = _frame(w, h, title, [(n, c) for n, _, c in series] if len(series) > 1 else None)
    if not labels:
        d.add(String(w / 2, h / 2 - 10, "Aucune donnée", fontSize=9, fontName="Helvetica", textAnchor="middle", fillColor=GREY))
        return d
    ch = VerticalBarChart()
    ch.x, ch.y, ch.width, ch.height = 34, 20, w - 44, h - 42
    ch.data = [tuple(v) for _, v, _ in series]
    ch.categoryAxis.categoryNames = _skip(labels, max_labels)
    ch.categoryAxis.labels.fontSize = 6.5
    ch.categoryAxis.labels.fontName = "Helvetica"
    _rot(ch, rot)
    ch.categoryAxis.labels.boxAnchor = "n"
    ch.categoryAxis.labels.dy = -3
    ch.categoryAxis.strokeColor = GRID
    mx = max(max(v) for _, v, _ in series)
    if nice:
        step, top = _nice(mx)
        ch.valueAxis.valueMin, ch.valueAxis.valueMax, ch.valueAxis.valueStep = 0, top, step
    else:
        ch.valueAxis.valueMin, ch.valueAxis.valueMax = 0, max(mx, 1) * 1.08
    ch.valueAxis.labelTextFormat = "%d" if nice else "%d %%"
    ch.valueAxis.labels.fontSize = 7
    ch.valueAxis.labels.fontName = "Helvetica"
    ch.valueAxis.strokeColor = GRID
    ch.valueAxis.gridStrokeColor = GRID
    ch.valueAxis.visibleGrid = True
    ch.groupSpacing = 4
    ch.barSpacing = 1
    ch.barLabelFormat = lambda v: (fmt % v) if v else ""
    ch.barLabels.fontSize = 6.5
    ch.barLabels.fontName = "Helvetica"
    ch.barLabels.nudge = 5
    ch.barLabels.fillColor = colors.HexColor("#1A261C")
    for i, (_, _, col) in enumerate(series):
        ch.bars[i].fillColor = col
        ch.bars[i].strokeColor = None
    d.add(ch)
    return d


# --------------------------------------------------------------------------- tableaux

def _heat(v, mx):
    if not v or not mx:
        return colors.white
    k = min(1.0, v / mx)
    return colors.Color(1 - k * (1 - HEAT.red), 1 - k * (1 - HEAT.green), 1 - k * (1 - HEAT.blue))


def matrice(a, cols, getter, head_label, styles, width):
    """Tableau délégation x période, cases colorées selon le volume, avec totaux. `cols` : clés de période ; `getter(serie, clé)`."""
    cell, head, mid = styles["cell"], styles["head"], styles["mid"]
    rows = [[Paragraph("Délégation", head)] + [Paragraph(head_label(c), head) for c in cols] + [Paragraph("Total", head)]]
    vals = {g: [getter(a["par"][g], c) for c in cols] for g in a["noms"]}
    mx = max((v for r in vals.values() for v in r), default=0)
    tot_cols = [sum(vals[g][i] for g in a["noms"]) for i in range(len(cols))]
    style = [("BACKGROUND", (0, 0), (-1, 0), GREEN), ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("FONTSIZE", (1, 1), (-1, -1), 7.5),
             ("ALIGN", (1, 1), (-1, -1), "CENTER"), ("BACKGROUND", (0, -1), (-1, -1), SOFT), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
             ("FONTNAME", (-1, 1), (-1, -1), "Helvetica-Bold")]
    for i, g in enumerate(a["noms"], 1):
        rows.append([Paragraph(_t(g), cell)] + [_n(v) if v else "-" for v in vals[g]] + [_n(sum(vals[g]))])
        for j, v in enumerate(vals[g], 1):
            style.append(("BACKGROUND", (j, i), (j, i), _heat(v, mx)))
            if not v:
                style.append(("TEXTCOLOR", (j, i), (j, i), colors.HexColor("#9AA59B")))
    rows.append([Paragraph("<b>Total</b>", cell)] + [_n(v) for v in tot_cols] + [_n(sum(tot_cols))])
    first = 46 * mm
    rest = (width - first) / (len(cols) + 1)
    t = Table(rows, colWidths=[first] + [rest] * (len(cols) + 1), repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


# --------------------------------------------------------------------------- document

def build(a, auteur, maintenant):
    """`a` : résultat de `analyse()`. Renvoie les octets du PDF (A4 paysage)."""
    W = landscape(A4)
    marge = 12 * mm
    largeur = W[0] - 2 * marge
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=W, leftMargin=marge, rightMargin=marge, topMargin=12 * mm, bottomMargin=14 * mm,
                            title="Rapport d'avancement par délégation - RGA Nabeul", author="RGA Nabeul - CRDA Nabeul")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=17, leading=21, textColor=GREEN, alignment=0, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=ss["Normal"], fontSize=9, leading=12, textColor=GREY)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12.5, leading=15, textColor=GREEN, spaceBefore=10, spaceAfter=5)
    h3 = ParagraphStyle("h3", parent=ss["Heading3"], fontSize=10.5, leading=13, textColor=GREEN, spaceBefore=6, spaceAfter=3)
    cell = ParagraphStyle("cell", parent=ss["Normal"], fontSize=8, leading=10)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold", alignment=TA_CENTER, fontSize=7.5, leading=9)
    mid = ParagraphStyle("mid", parent=cell, alignment=TA_CENTER)
    styles = dict(cell=cell, head=head, mid=mid)

    tout, par, noms, prevus = a["tout"], a["par"], a["noms"], a["prevus"]
    prevu_total = sum(prevus.values())
    nom_auteur = "Le Responsable Régional" if auteur == "Administrateur" else auteur
    story = []

    # --- en-tête
    titre = [Paragraph("RGA 2026/2027 – CRDA Nabeul", h1),
             Paragraph("<b>Rapport d’avancement du travail par délégation</b>", ParagraphStyle("m", parent=sub, fontSize=12, leading=15, textColor=colors.black)),
             Paragraph(_t(periode_label(a)), sub),
             Paragraph(f"Établi le {maintenant:%d/%m/%Y à %H:%M} par : {_t(nom_auteur)}", sub)]
    try:
        entete = Table([[Image(os.path.join(BASE, "static", "assets", "logo.png"), width=14 * mm, height=15 * mm), titre]], colWidths=[20 * mm, None])
        entete.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(entete)
    except Exception:   # logo absent ou illisible : le document reste valable sans lui
        story += titre
    story.append(Spacer(1, 6))

    # --- indicateurs
    actives = sum(1 for g in noms if par[g].total)
    kpi = [("Entretiens réalisés", _n(tout.total)), ("Entretiens prévus", _n(prevu_total)),
           ("Avancement", _f(avancement(tout.total, prevu_total)) + " %"), ("Délégations actives", f"{actives} / {len(noms)}"),
           ("Jours de saisie", _n(tout.jours)), ("Moyenne / jour de saisie", _f(tout.moyenne)),
           ("Dernière saisie", _dmy(tout.derniere) if tout.derniere else "-")]
    kt = Table([[Paragraph(f"<b>{_t(k)}</b>", mid) for k, _ in kpi], [Paragraph(f'<font size="11"><b>{_t(v)}</b></font>', mid) for _, v in kpi]],
               colWidths=[largeur / len(kpi)] * len(kpi))
    kt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, GRID), ("BACKGROUND", (0, 0), (-1, 0), SOFT), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(kt)

    # --- 1. synthèse par délégation
    story.append(Paragraph("1. Synthèse par délégation", h2))
    cols = ["Délégation", "Prévu", "Réalisé", "Avancement", "Jours de saisie", "Moy. / jour", "Dernière saisie"]
    rows = [[Paragraph(c, head) for c in cols]]
    style = [("BACKGROUND", (0, 0), (-1, 0), GREEN), ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("FONTSIZE", (1, 1), (-1, -1), 8),
             ("ALIGN", (1, 1), (-1, -1), "CENTER"), ("BACKGROUND", (0, -1), (-1, -1), SOFT), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")]
    for i, g in enumerate(noms, 1):
        s = par[g]
        rows.append([Paragraph(_t(g), cell), _n(prevus[g]), _n(s.total), _f(avancement(s.total, prevus[g])) + " %", _n(s.jours), _f(s.moyenne),
                     _dmy(s.derniere) if s.derniere else "-"])
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F6F8F5")))
    rows.append([Paragraph("<b>Ensemble du gouvernorat</b>", cell), _n(prevu_total), _n(tout.total), _f(avancement(tout.total, prevu_total)) + " %",
                 _n(tout.jours), _f(tout.moyenne), _dmy(tout.derniere) if tout.derniere else "-"])
    t = Table(rows, colWidths=[largeur * k for k in (.26, .11, .11, .13, .13, .12, .14)], repeatRows=1)
    t.setStyle(TableStyle(style))
    story.append(t)
    story.append(Paragraph("Avancement = réalisé / prévu, plafonné à 100 % (même calcul que le tableau de bord).", sub))
    story.append(Spacer(1, 6))
    short = [_plain(g)[:18] for g in noms]
    ch1 = bar_chart(largeur / 2 - 4, 170, "Prévu et réalisé par délégation", short, [("Prévu", [prevus[g] for g in noms], colors.HexColor("#B9C4BA")),
                                                                                  ("Réalisé", [par[g].total for g in noms], GREEN)], fmt="%d", max_labels=40, rot=True)
    ch2 = bar_chart(largeur / 2 - 4, 170, "Avancement par délégation (%)", short, [("Avancement", [round(avancement(par[g].total, prevus[g]), 1) for g in noms], BLUE)],
                    fmt="%.0f", max_labels=40, nice=False, rot=True)
    story.append(KeepTogether(Table([[ch1, ch2]], colWidths=[largeur / 2] * 2, style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")])))

    # --- 2. par jour
    story.append(Paragraph("2. Évolution quotidienne", h2))
    days = a["days"]
    story.append(line_chart(largeur, 175, f"Entretiens par jour – ensemble du gouvernorat ({len(days)} derniers jours)", [_dm(d) for d in days],
                            [("Entretiens / jour", [tout.day.get(d, 0) for d in days], GREEN), ("Moyenne mobile 7 jours", moyenne_mobile(tout, days), AMBER)]))
    story.append(Paragraph(f"Par délégation – {len(a['mdays'])} derniers jours", h3))
    story.append(matrice(a, a["mdays"], lambda s, d: s.day.get(d, 0), _dm, styles, largeur))

    # --- 3. par semaine
    story.append(Paragraph("3. Évolution hebdomadaire", h2))
    wk = a["weeks"]
    story.append(bar_chart(largeur, 175, f"Entretiens par semaine – ensemble du gouvernorat ({len(wk)} dernières semaines)",
                           [f"{_semaine(w)} {_dm(w)}" for w in wk], [("Entretiens / semaine", [tout.week.get(w, 0) for w in wk], GREEN)]))
    story.append(Paragraph("Par délégation (semaines du lundi au dimanche ; la date indiquée est celle du lundi)", h3))
    story.append(matrice(a, wk, lambda s, w: s.week.get(w, 0), lambda w: f"{_semaine(w)}<br/>{_dm(w)}", styles, largeur))

    # --- 4. par mois
    story.append(Paragraph("4. Évolution mensuelle", h2))
    mo = a["months"]
    story.append(bar_chart(largeur, 175, f"Entretiens par mois – ensemble du gouvernorat ({len(mo)} derniers mois)", [_mois(m) for m in mo],
                           [("Entretiens / mois", [tout.month.get(m, 0) for m in mo], GREEN)]))
    story.append(Paragraph("Par délégation", h3))
    story.append(matrice(a, mo, lambda s, m: s.month.get(m, 0), lambda m: _t(_mois(m)), styles, largeur))

    # --- 5. détail par délégation
    story.append(Paragraph("5. Détail par délégation", h2))
    for g in noms:
        s = par[g]
        entete = Paragraph(f"<b>{_t(g)}</b> – réalisé {_n(s.total)} / prévu {_n(prevus[g])} ({_f(avancement(s.total, prevus[g]))} %) · "
                           f"{_n(s.jours)} jour(s) de saisie · moyenne {_f(s.moyenne)} / jour", h3)
        if not s.total:
            story.append(KeepTogether([entete, Paragraph("Aucune saisie sur la période.", sub)]))
            continue
        bas = Table([[bar_chart(largeur / 2 - 4, 108, f"Par semaine ({len(wk)} dernières)", [_semaine(w) for w in wk],
                                [("Semaine", [s.week.get(w, 0) for w in wk], BLUE)], max_labels=14),
                      bar_chart(largeur / 2 - 4, 108, f"Par mois ({len(mo)} derniers)", [_mois(m) for m in mo],
                                [("Mois", [s.month.get(m, 0) for m in mo], AMBER)], max_labels=12)]],
                    colWidths=[largeur / 2] * 2, style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)])
        story.append(KeepTogether([entete,
                                   line_chart(largeur, 112, f"Par jour ({len(days)} derniers jours)", [_dm(d) for d in days], [("Entretiens / jour", [s.day.get(d, 0) for d in days], GREEN)]),
                                   bas, Spacer(1, 6)]))

    def pied(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(marge, 8 * mm, "RGA Nabeul – Rapport d'avancement par délégation")
        canvas.drawRightString(W[0] - marge, 8 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=pied, onLaterPages=pied)
    return buf.getvalue()
