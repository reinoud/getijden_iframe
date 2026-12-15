"""Stroomrichtingen in de Sliedrechtse Biesbosch uit vier RWS-waterstanden.

Uitgangspunt: water stroomt van hoog naar laag. De kreken vormen een keten van
Dordrecht (Wantij) naar het oosten, met een doorgang naar de Beneden Merwede bij
Sliedrecht. Elk knooppunt heeft berging, zodat het binnenwater achterloopt op de rivier.
Parameters zijn geijkt op de pijlen in de presentatie (slides 31-43).
"""

from datetime import date, datetime, timedelta
from typing import Dict, List, Sequence

import math

import pymupdf

STATIONS = {
    "dordrecht": "dordrecht.oudemaas.benedenmerwede",
    "werkendam": "werkendam.nieuwemerwede",
    "moerdijk": "moerdijk",
    # Hank ligt bij de A27-brug, naast Geertruidenberg.
    "hank": "hank.bergschemaas",
}

STAP_MIN = 10
STAPPEN_PER_DAG = 24 * 60 // STAP_MIN
MAX_STROOM_MS = 5.0  # hoger is een foutcode, geen stroming
MAX_GAT_STAPPEN = 6  # maximaal een uur zonder meting

# Ketenmodel, geijkt op de slides: doorgang volgt Werkendam met een uur vertraging.
KETEN_X0, KETEN_X1, KETEN_KNOPEN = 50.0, 720.0, 18
DOORGANG_X = 505.0
DOORGANG_LAG_STAPPEN = 6
DOORGANG_GELEIDING = 1.0
BERGING_TAU = 0.25  # in stappen van 10 minuten
SUBSTAPPEN = 10
KENTERING_KREEK_CM = 0.15
KENTERING_RIVIER_CM = 2.0
KENTERING_STROOM_MS = 0.05  # gemeten stroomsnelheid Dordtse Kil
# Pijllengte: schaal = 0,5 + 0,7 * f, met f de snelheidsfactor 0..1.
SCHAAL_MIN, SCHAAL_BEREIK = 0.5, 0.7
SCHATTING_RIVIER_MS_PER_SQRT_CM = 0.16  # v = 0,16 * sqrt(|verval in cm|) m/s
VOL_RIVIER_MS = 1.0
VOL_KREEK_CM = 6.0  # modelstroom (cm per stap) waarbij de pijl op volle lengte staat
KIL = "Dordtse Kil"

# Pijlen in de kreken (paginacoördinaten van slide 29): x, y, ebrichting (ux, uy), doorgang.
KREEK_PIJLEN = [
    (64, 53, -0.89, -0.45, False),
    (96, 65, -0.96, -0.26, False),
    (132, 71, -0.96, -0.28, False),
    (177, 86, -0.86, -0.51, False),
    (218, 117, -0.89, -0.45, False),
    (254, 132, -0.96, -0.27, False),
    (292, 147, -0.82, -0.57, False),
    (295, 121, -0.67, 0.74, False),
    (320, 136, -0.94, 0.34, False),
    (324, 174, -0.80, -0.61, False),
    (328, 117, -0.87, -0.49, False),
    (341, 168, -0.98, -0.21, False),
    (354, 188, -0.91, 0.40, False),
    (361, 137, -0.89, -0.46, False),
    (374, 160, -0.39, 0.92, False),
    (390, 163, -0.64, 0.77, False),
    (403, 132, -0.99, 0.14, False),
    (407, 150, 0.86, -0.51, False),
    (421, 141, -0.86, -0.51, False),
    (454, 114, -1.00, -0.03, False),
    (455, 129, -0.96, 0.27, False),
    (495, 125, -0.99, 0.12, False),
    (503, 73, 0.07, -1.00, True),
    (512, 100, -0.85, -0.53, True),
    (536, 126, -1.00, -0.08, False),
    (543, 108, -0.90, -0.43, False),
    (566, 117, -0.88, 0.48, False),
    (600, 86, -0.91, 0.42, False),
    (607, 108, -0.98, 0.21, False),
]

# Rivieren: (herkomst, bestemming) van de vloedstroom. Staat de herkomst hoger, dan is het vloed (blauw).
RIVIEREN = {
    "Beneden Merwede": ("dordrecht", "werkendam"),
    "Nieuwe Merwede": ("moerdijk", "werkendam"),
    "Dordtse Kil": ("dordrecht", "moerdijk"),
    "Amer": ("moerdijk", "hank"),
}
# Ebrichting wijst van de stroomopwaartse kant naar zee.
DETAIL_RIVIERPIJLEN = [
    ("Beneden Merwede", 200, 56, -1.0, 0.0),
    ("Beneden Merwede", 400, 60, -1.0, 0.0),
    ("Beneden Merwede", 650, 57, -1.0, 0.05),
    ("Nieuwe Merwede", 640, 170, -0.99, 0.15),
    ("Nieuwe Merwede", 343, 235, -0.6, 0.8),
    ("Nieuwe Merwede", 312, 380, -0.45, 0.89),
]
OVERZICHT_RIVIERPIJLEN = [
    ("Beneden Merwede", 470, 102, -1.0, 0.0),
    ("Nieuwe Merwede", 530, 178, -0.8, 0.6),
    ("Dordtse Kil", 250, 250, 0.0, -1.0),
    ("Amer", 620, 372, -1.0, 0.05),
]
OVERZICHT_STATIONS = {
    "dordrecht": (313, 109, "Dordrecht", 1),
    "werkendam": (680, 123, "Werkendam", -1),
    "moerdijk": (214, 422, "Moerdijk", 1),
    "hank": (732, 381, "Hank", -1),
}

PAGINA = pymupdf.Rect(0, 0, 793.76, 446.51)
INZET = pymupdf.Rect(493, 272, 789, 438.5)
BLAUW = (0.1, 0.3, 0.85)
ROOD = (0.9, 0.05, 0.05)
GRIJS = (0.35, 0.35, 0.35)
GRAFIEK = pymupdf.Rect(4, 316, 258, 408)
GRAFIEK_KLEUREN = {
    "dordrecht": (0.0, 0.2, 0.45),
    "werkendam": (0.95, 0.75, 0.0),
    "moerdijk": (0.1, 0.6, 0.25),
    "hank": (0.6, 0.2, 0.6),
}


def naar_raster(punten: Sequence, dag: date) -> List[float] | None:
    """Lineair interpoleren naar 00:00..24:00 per 10 minuten; None als er te weinig data is."""
    if len(punten) < 2:
        return None
    start = datetime.combine(dag, datetime.min.time(), tzinfo=punten[0].timestamp.tzinfo)
    tijden = [(p.timestamp - start).total_seconds() / 60 / STAP_MIN for p in punten]
    # Een halve dag doortrekken geeft foute pijlen; dan liever geen plaatje.
    if tijden[0] > MAX_GAT_STAPPEN or tijden[-1] < STAPPEN_PER_DAG - MAX_GAT_STAPPEN:
        return None
    if any(b - a > MAX_GAT_STAPPEN for a, b in zip(tijden, tijden[1:])):
        return None
    waarden = [p.value_cm for p in punten]
    raster, j = [], 0
    for i in range(STAPPEN_PER_DAG + 1):
        while j < len(tijden) - 2 and tijden[j + 1] < i:
            j += 1
        t0, t1 = tijden[j], tijden[j + 1]
        r = min(1.0, max(0.0, (i - t0) / (t1 - t0) if t1 != t0 else 0.0))
        raster.append(waarden[j] + r * (waarden[j + 1] - waarden[j]))
    return raster


def per_uur(punten: Sequence, dag: date) -> List[float | None]:
    """Per heel uur de waarde van de meting die er het dichtst bij ligt, binnen 10 minuten; anders None."""
    # Foutcodes zoals 999999999 en NaN zijn geen meting.
    punten = [p for p in punten if math.isfinite(p.value_cm) and abs(p.value_cm) <= MAX_STROOM_MS]
    if not punten:
        return [None] * 24
    tz = punten[0].timestamp.tzinfo
    resultaat = []
    for uur in range(24):
        hele_uur = datetime.combine(dag, datetime.min.time(), tzinfo=tz) + timedelta(hours=uur)
        dichtst = min(punten, key=lambda p: abs(p.timestamp - hele_uur))
        binnen = abs(dichtst.timestamp - hele_uur) <= timedelta(minutes=STAP_MIN)
        resultaat.append(dichtst.value_cm if binnen else None)
    return resultaat


def _keten(dordrecht: List[float], werkendam: List[float]) -> List[tuple]:
    """Simuleert de kreken; geeft per uur (stromen per segment, stroom door doorgang)."""
    n = KETEN_KNOPEN
    xs = [KETEN_X0 + i * (KETEN_X1 - KETEN_X0) / (n - 1) for i in range(n)]
    ip = min(range(n), key=lambda i: abs(xs[i] - DOORGANG_X))
    T = STAPPEN_PER_DAG

    def op(reeks, t):
        t %= T
        i = int(t)
        r = t - i
        return reeks[i] * (1 - r) + reeks[(i + 1) % T] * r

    h = [dordrecht[0]] * n
    dt = 1.0 / SUBSTAPPEN
    uren = []
    # shortcut: de dag wordt twee keer doorgerekend (inloop) alsof het getij periodiek is; voor meer precisie de vorige dag ophalen.
    for ronde in range(2):
        for k in range(T * SUBSTAPPEN):
            t = k * dt
            h[0] = op(dordrecht, t)
            s = op(werkendam, t - DOORGANG_LAG_STAPPEN)
            q = [h[i] - h[i + 1] for i in range(n - 1)]  # positief = oostwaarts
            qp = DOORGANG_GELEIDING * (s - h[ip])  # positief = de Biesbosch in
            if ronde == 1 and k % (SUBSTAPPEN * 60 // STAP_MIN) == 0:
                uren.append((q, qp))
            for i in range(1, n):
                netto = q[i - 1] - (q[i] if i < n - 1 else 0.0) + (qp if i == ip else 0.0)
                h[i] += netto / BERGING_TAU * dt
    return xs, uren


def _richting(waarde: float, drempel: float) -> int:
    """+1 = vloed (blauw), -1 = eb (rood), 0 = kentering."""
    if abs(waarde) < drempel:
        return 0
    return 1 if waarde > 0 else -1


def factor_kreek(q: float) -> float:
    """Snelheidsfactor 0..1 van een modelstroom (kreek of doorgang)."""
    return min(1.0, (abs(q) / VOL_KREEK_CM) ** 0.5)


def factor_rivier(v: float) -> float:
    """Snelheidsfactor 0..1 van een rivierstroom in m/s."""
    return min(1.0, abs(v) / VOL_RIVIER_MS)


def _rivier_stroom(verval_cm: float, gemeten_ms: float | None) -> tuple:
    """(richting, factor): uit de meting (positief = eb) als die er is, anders geschat uit het verval."""
    if gemeten_ms is not None:
        return _richting(-gemeten_ms, KENTERING_STROOM_MS), factor_rivier(gemeten_ms)
    v = SCHATTING_RIVIER_MS_PER_SQRT_CM * abs(verval_cm) ** 0.5
    return _richting(verval_cm, KENTERING_RIVIER_CM), factor_rivier(v)


def bereken_dag(reeksen: Dict[str, List[float]], kil_stroom: List[float | None] | None = None) -> List[Dict]:
    """Per uur richting en snelheidsfactor van elke kreek- en rivierpijl.

    kil_stroom: per uur (24 waarden) de gemeten stroomsnelheid Dordtse Kil in m/s (positief = eb);
    None, ook per uur, betekent schatten uit het verval.
    """
    xs, uren = _keten(reeksen["dordrecht"], reeksen["werkendam"])
    stap = xs[1] - xs[0]
    resultaat = []
    for uur, (q, qp) in enumerate(uren):
        kreken = []
        for x, y, ux, uy, doorgang in KREEK_PIJLEN:
            if doorgang:
                r = _richting(qp, KENTERING_KREEK_CM)
            else:
                seg = max(0, min(len(q) - 1, int((x - xs[0]) / stap)))
                r = _richting(q[seg], KENTERING_KREEK_CM)  # oostwaarts = het gebied in
            f = factor_kreek(qp if doorgang else q[seg])
            kreken.append((x, y, ux, uy, r, f))
        i = uur * 60 // STAP_MIN
        stroom = {
            naam: _rivier_stroom(reeksen[vloed][i] - reeksen[eb][i], kil_stroom[uur] if naam == KIL and kil_stroom else None)
            for naam, (vloed, eb) in RIVIEREN.items()
        }
        rivieren = {naam: r for naam, (r, _) in stroom.items()}
        rivier_f = {naam: f for naam, (_, f) in stroom.items()}
        standen = {k: round(v[i]) for k, v in reeksen.items()}
        resultaat.append({"uur": uur, "kreken": kreken, "rivieren": rivieren, "rivier_f": rivier_f, "standen": standen, "reeksen": reeksen})
    return resultaat


def _pijl(pagina, x, y, ux, uy, richting, lengte=20.0, punt=6.0, f=1.0):
    """Pijl met lengte en punt geschaald naar snelheidsfactor f (0..1); kentering blijft een bolletje."""
    if richting == 0:
        pagina.draw_circle((x, y), 2.2, color=GRIJS, fill=GRIJS)
        return
    # Ebrichting is de referentie; vloed tekent de pijl andersom.
    dx, dy = (ux, uy) if richting < 0 else (-ux, -uy)
    kleur = BLAUW if richting > 0 else ROOD
    schaal = SCHAAL_MIN + SCHAAL_BEREIK * f
    lengte, punt = lengte * schaal, punt * schaal
    staart = pymupdf.Point(x - dx * lengte / 2, y - dy * lengte / 2)
    top = pymupdf.Point(x + dx * lengte / 2, y + dy * lengte / 2)
    basis = top - pymupdf.Point(dx, dy) * punt
    loodrecht = pymupdf.Point(-dy, dx) * (punt / 2)
    pagina.draw_line(staart, basis, color=kleur, width=1.2)
    pagina.draw_polyline([top, basis + loodrecht, basis - loodrecht, top], color=kleur, fill=kleur, width=0.5)


def _grafiek(pagina, reeksen: Dict[str, List[float]], uur: int):
    """Waterstanden van de vier meetpunten over de dag, met een streep op het uur."""
    vak = pymupdf.Rect(GRAFIEK.x0 + 22, GRAFIEK.y0 + 6, GRAFIEK.x1 - 62, GRAFIEK.y1 - 12)
    laag = min(min(r) for r in reeksen.values())
    hoog = max(max(r) for r in reeksen.values())
    stap = 50 if hoog - laag > 120 else 25
    y0 = stap * int(laag // stap)
    y1 = max(y0 + stap, stap * -int(-hoog // stap))  # vlakke reeks: geen deling door nul

    def punt(i, cm):
        return (vak.x0 + i / STAPPEN_PER_DAG * vak.width, vak.y1 - (cm - y0) / (y1 - y0) * vak.height)

    pagina.draw_rect(GRAFIEK, color=None, fill=(1, 1, 1), fill_opacity=0.85)
    for cm in range(y0, y1 + 1, stap):
        y = punt(0, cm)[1]
        pagina.draw_line((vak.x0, y), (vak.x1, y), color=(0.8, 0.8, 0.8), width=0.4)
        tekst = str(cm)
        pagina.insert_text((vak.x0 - 3 - pymupdf.get_text_length(tekst, fontsize=6), y + 2), tekst, fontsize=6)
    for u in range(0, 25, 3):
        x = punt(u * 60 // STAP_MIN, y0)[0]
        tekst = f"{u:02d}:00"
        pagina.insert_text((x - pymupdf.get_text_length(tekst, fontsize=5.5) / 2, vak.y1 + 8), tekst, fontsize=5.5)
    pagina.draw_rect(vak, color=(0.5, 0.5, 0.5), width=0.5)
    for i, (code, kleur) in enumerate(GRAFIEK_KLEUREN.items()):
        pagina.draw_polyline([punt(j, cm) for j, cm in enumerate(reeksen[code])], color=kleur, width=1.1)
        ly = vak.y0 + 18 + i * 11
        pagina.draw_line((vak.x1 + 6, ly), (vak.x1 + 18, ly), color=kleur, width=1.5)
        pagina.insert_text((vak.x1 + 21, ly + 2), OVERZICHT_STATIONS[code][2], fontsize=6.5)
    pagina.insert_text((vak.x1 + 6, vak.y0 + 6), "cm NAP", fontsize=6, color=GRIJS)
    x = punt(uur * 60 // STAP_MIN, y0)[0]
    pagina.draw_line((x, vak.y0), (x, vak.y1), color=ROOD, width=0.9)


def render_uur_jpg(toestand: Dict, titel: str, detail_kaart: str, overzicht_kaart: str, schaal: float = 1.5) -> bytes:
    doc = pymupdf.open()
    pagina = doc.new_page(width=PAGINA.width, height=PAGINA.height)
    pagina.insert_image(PAGINA, filename=detail_kaart)
    for x, y, ux, uy, r, f in toestand["kreken"]:
        _pijl(pagina, x, y, ux, uy, r, lengte=18, punt=6, f=f)
    for naam, x, y, ux, uy in DETAIL_RIVIERPIJLEN:
        _pijl(pagina, x, y, ux, uy, toestand["rivieren"][naam], lengte=34, punt=10, f=toestand["rivier_f"][naam])

    # Overzichtskaart met de vier meetpunten rechtsonder.
    pagina.insert_image(INZET, filename=overzicht_kaart)
    sx, sy = INZET.width / PAGINA.width, INZET.height / PAGINA.height

    def inzet(x, y):
        return INZET.x0 + x * sx, INZET.y0 + y * sy

    for naam, x, y, ux, uy in OVERZICHT_RIVIERPIJLEN:
        _pijl(pagina, *inzet(x, y), ux, uy, toestand["rivieren"][naam], lengte=22, punt=7, f=toestand["rivier_f"][naam])
    for code, (x, y, label, kant) in OVERZICHT_STATIONS.items():
        px, py = inzet(x, y)
        pagina.draw_circle((px, py), 3, color=(1, 1, 1), fill=(0, 0, 0), width=0.8)
        tekst = f"{label} {toestand['standen'][code]}"
        breedte = pymupdf.get_text_length(tekst, fontsize=6.5) if kant < 0 else 0
        pagina.insert_text((px + 4 * kant - breedte, py - 3), tekst, fontsize=6.5, color=(0, 0, 0))
    pagina.draw_rect(INZET, color=(0, 0, 0), width=0.8)

    _grafiek(pagina, toestand["reeksen"], toestand["uur"])

    # Titel, legenda en bronvermelding.
    pagina.draw_rect(pymupdf.Rect(4, 408, 330, 444), color=None, fill=(1, 1, 1), fill_opacity=0.85)
    pagina.insert_text((8, 422), titel, fontsize=10, color=(0, 0, 0))
    _pijl(pagina, 16, 435, -1, 0, 1, lengte=14, punt=5)
    pagina.insert_text((26, 438), "opkomend (vloed)", fontsize=7, color=BLAUW)
    _pijl(pagina, 106, 435, -1, 0, -1, lengte=14, punt=5)
    pagina.insert_text((116, 438), "aflopend (eb)", fontsize=7, color=ROOD)
    _pijl(pagina, 178, 435, -1, 0, 0)
    pagina.insert_text((184, 438), "kentering", fontsize=7, color=GRIJS)
    pagina.insert_text((222, 438), "langere pijl = snellere stroming", fontsize=7, color=(0.2, 0.2, 0.2))
    pagina.insert_text((INZET.x0 + 2, INZET.y1 + 6),
                       "kaart © OpenStreetMap-bijdragers · waterstanden en stroomsnelheid Dordtse Kil: Rijkswaterstaat",
                       fontsize=5, color=(0.2, 0.2, 0.2))
    return pagina.get_pixmap(matrix=pymupdf.Matrix(schaal, schaal), alpha=False).tobytes("jpg", jpg_quality=80)
