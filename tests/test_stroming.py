import json
import unittest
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
