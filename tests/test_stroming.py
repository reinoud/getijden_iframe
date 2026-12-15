import json
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import stroming

FIXTURE = Path(__file__).parent / "fixtures" / "slides_ijking.json"


class IjkingTests(unittest.TestCase):
    def test_richting_kreken_klopt_met_presentatie(self):
        """IJking: het model moet de pijlrichtingen uit slides 31-43 grotendeels volgen."""
        data = json.loads(FIXTURE.read_text())
        d, w = data["dordrecht"][:-1], data["werkendam"][:-1]
        goed = totaal = 0
        for slide in data["slides"].values():
            uur = slide["tijd_uur"]
            verschuiving = round((uur - int(uur)) * 6)  # slidetijd op een heel uur leggen
            dd = d[verschuiving:] + d[:verschuiving]
            ww = w[verschuiving:] + w[:verschuiving]
            reeksen = {k: dd + [dd[0]] for k in ("dordrecht", "moerdijk", "hank")}
            reeksen["werkendam"] = ww + [ww[0]]
            toestand = stroming.bereken_dag(reeksen)[int(uur)]
            for pijl, verwacht in zip(toestand["kreken"], slide["richting"]):
                goed += pijl[4] == verwacht
                totaal += 1
        self.assertEqual(totaal, 13 * 29)
        self.assertGreaterEqual(goed / totaal, 0.85)


class GrafiekTests(unittest.TestCase):
    def test_vlakke_dag_rendert(self):
        """Gelijke waterstanden overal mogen de grafiek niet laten crashen (deling door nul)."""
        reeksen = {k: [50.0] * (stroming.STAPPEN_PER_DAG + 1) for k in stroming.STATIONS}
        toestand = stroming.bereken_dag(reeksen)[23]
        root = Path(__file__).parent.parent / "static"
        data = stroming.render_uur_jpg(toestand, "test", str(root / "kaart_detail.jpg"), str(root / "kaart_overzicht.jpg"))
        self.assertTrue(data.startswith(b"\xff\xd8"))


class P:
    def __init__(self, timestamp, value_cm):
        self.timestamp, self.value_cm = timestamp, value_cm


def _vlak(waarde=50.0):
    return {k: [waarde] * (stroming.STAPPEN_PER_DAG + 1) for k in stroming.STATIONS}


class SnelheidTests(unittest.TestCase):
    def test_factor_kreek_grenzen(self):
        self.assertEqual(stroming.factor_kreek(0), 0.0)
        self.assertAlmostEqual(stroming.factor_kreek(1.5), 0.5)  # sqrt(1,5 / 6)
        self.assertEqual(stroming.factor_kreek(-6.0), 1.0)
        self.assertEqual(stroming.factor_kreek(60.0), 1.0)  # verzadiging

    def test_factor_rivier_grenzen(self):
        self.assertEqual(stroming.factor_rivier(0), 0.0)
        self.assertAlmostEqual(stroming.factor_rivier(-0.4), 0.4)
        self.assertEqual(stroming.factor_rivier(3.0), 1.0)

    def test_kil_zonder_meting_schat_uit_verval(self):
        reeksen = _vlak()
        reeksen["dordrecht"] = [50.0 + 25.0] * (stroming.STAPPEN_PER_DAG + 1)  # 25 cm boven Moerdijk
        uur = stroming.bereken_dag(reeksen)[0]
        self.assertEqual(uur["rivieren"]["Dordtse Kil"], 1)  # vloed, zoals nu
        self.assertAlmostEqual(uur["rivier_f"]["Dordtse Kil"], 0.16 * 5.0)  # v = 0,16 * sqrt(25)

    def test_kil_met_meting_bepaalt_richting_en_grootte(self):
        for v, richting, f in ((0.5, -1, 0.5), (-0.8, 1, 0.8), (0.04, 0, 0.04), (-1.5, 1, 1.0)):
            uur = stroming.bereken_dag(_vlak(), [v] * 24)[0]
            self.assertEqual(uur["rivieren"]["Dordtse Kil"], richting, v)
            self.assertAlmostEqual(uur["rivier_f"]["Dordtse Kil"], f, msg=str(v))

    def test_per_uur_dichtst_bij_hele_uur_binnen_10_minuten(self):
        dag = date(2026, 12, 14)
        tz = timezone(timedelta(hours=1))
        t0 = datetime(2026, 12, 14, 0, 0, tzinfo=tz)
        # meting tot 12:00 elke 10 minuten, behalve een gat rond 05:00
        punten = [
            P(t0 + timedelta(minutes=10 * i), 0.3)
            for i in range(0, 73)
            if not 28 <= i <= 32
        ]
        punten.append(P(t0 + timedelta(hours=7, minutes=7), 0.9))  # dichtst bij 07:00 is 07:00 zelf
        uren = stroming.per_uur(punten, dag)
        self.assertEqual(uren[0], 0.3)
        self.assertIsNone(uren[5])  # dichtstbijzijnde punten (04:30, 05:30) liggen te ver weg
        self.assertEqual(uren[12], 0.3)
        self.assertTrue(all(u is None for u in uren[13:]))
        self.assertEqual(stroming.per_uur([], dag), [None] * 24)

    def test_per_uur_slaat_foutwaarden_over(self):
        dag = date(2026, 12, 14)
        t0 = datetime(2026, 12, 14, 0, 0, tzinfo=timezone(timedelta(hours=1)))
        punten = [P(t0, 999999999.0), P(t0 + timedelta(hours=1), float('nan')), P(t0 + timedelta(hours=2), -0.4)]
        uren = stroming.per_uur(punten, dag)
        self.assertEqual(uren[:3], [None, None, -0.4])

    def test_meting_geldt_alleen_voor_de_kil(self):
        uur = stroming.bereken_dag(_vlak(), [0.9] * 24)[0]
        self.assertEqual(uur["rivieren"]["Amer"], 0)
        self.assertEqual(uur["rivier_f"]["Amer"], 0.0)

    def test_kreek_pijl_heeft_factor_en_pijl_schaalt(self):
        toestand = stroming.bereken_dag(_vlak())[0]
        self.assertTrue(all(len(k) == 6 and 0.0 <= k[5] <= 1.0 for k in toestand["kreken"]))

    def test_pijllengte_schaalt_met_factor(self):
        class Pagina:
            def __init__(self):
                self.lijnen = []

            def draw_line(self, a, b, **kw):
                self.lijnen.append(abs(b - a))

            def draw_polyline(self, *a, **kw):
                pass

            def draw_circle(self, *a, **kw):
                self.lijnen.append("bolletje")

        def lengte(f, richting=-1):
            p = Pagina()
            stroming._pijl(p, 100, 100, -1, 0, richting, lengte=20, punt=6, f=f)
            return p.lijnen[0]

        # de lijn loopt van staart tot pijlbasis: lengte * schaal - punt * schaal
        self.assertAlmostEqual(lengte(0.0), (20 - 6) * 0.5)
        self.assertAlmostEqual(lengte(1.0), (20 - 6) * 1.2)
        self.assertEqual(lengte(1.0, richting=0), "bolletje")

    def test_deels_gemeten_dag_meet_tot_12_en_schat_daarna(self):
        reeksen = _vlak()
        reeksen["dordrecht"] = [75.0] * (stroming.STAPPEN_PER_DAG + 1)  # geschat: vloed, f = 0,8
        kil = [-0.2 if u <= 12 else None for u in range(24)]  # gemeten vloed, f = 0,2
        toestand = stroming.bereken_dag(reeksen, kil)
        for u in (0, 12):
            self.assertAlmostEqual(toestand[u]["rivier_f"]["Dordtse Kil"], 0.2)
        for u in (13, 23):
            self.assertAlmostEqual(toestand[u]["rivier_f"]["Dordtse Kil"], 0.8)
