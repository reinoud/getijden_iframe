import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

import app

_ECHTE_FETCH_KIL = app._fetch_kil_stroom  # setUp vervangt de functie door een mock


class TideAppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache_root = os.path.join(tmp.name, "getijden-cache")
        patcher = patch.object(app, "STROMING_CACHE_MAP", self.cache_root)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Geen netwerk: standaard geen Kil-meting.
        kil = patch("app._fetch_kil_stroom", return_value=[])
        self.kil_mock = kil.start()
        self.addCleanup(kil.stop)

    def test_find_high_low_detects_turning_points(self):
        day = date(2026, 5, 14)
        points = [
            app.TidePoint(datetime.fromisoformat(f"{day}T00:00:00+02:00"), 10.0, "meting"),
            app.TidePoint(datetime.fromisoformat(f"{day}T01:00:00+02:00"), 30.0, "meting"),
            app.TidePoint(datetime.fromisoformat(f"{day}T02:00:00+02:00"), 5.0, "meting"),
            app.TidePoint(datetime.fromisoformat(f"{day}T07:00:00+02:00"), 40.0, "meting"),
            app.TidePoint(datetime.fromisoformat(f"{day}T12:00:00+02:00"), 8.0, "meting"),
            app.TidePoint(datetime.fromisoformat(f"{day}T18:00:00+02:00"), 35.0, "meting"),
            app.TidePoint(datetime.fromisoformat(f"{day}T22:00:00+02:00"), 9.0, "meting"),
        ]

        highs, lows = app._find_high_low(points)

        self.assertEqual(len(highs), 2)
        self.assertEqual(len(lows), 2)

    def test_date_options_cover_one_month_back_and_six_months_forward(self):
        anchor = date(2026, 5, 14)
        options = app._date_options_with_labels(anchor)

        self.assertEqual(options[0]["value"], "2026-04-14")
        self.assertEqual(options[-1]["value"], "2026-11-14")
        self.assertEqual(len(options), (date(2026, 11, 14) - date(2026, 4, 14)).days + 1)

        today_rows = [row for row in options if row["value"] == "2026-05-14"]
        self.assertEqual(len(today_rows), 1)
        self.assertIn("vandaag", today_rows[0]["label"])

    @patch("app._find_high_low")
    @patch("app._merge_points")
    def test_api_tides_returns_json(self, merge_mock, highlow_mock):
        today = datetime.now(app.TIMEZONE).date().isoformat()
        point = app.TidePoint(datetime.fromisoformat(f"{today}T06:00:00+02:00"), 123.4, "verwachting")
        merge_mock.return_value = [point]
        highlow_mock.return_value = ([point], [point])

        response = self.client.get(f"/api/tides?date={today}")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["date"], today)
        self.assertEqual(payload["point_count"], 1)
        self.assertEqual(payload["high_waters"][0]["value_cm"], 123.4)

    @patch("app._find_high_low")
    @patch("app._merge_points")
    def test_api_tides_future_shows_message_and_keeps_high_low_times(self, merge_mock, highlow_mock):
        future_day = datetime.now(app.TIMEZONE).date() + timedelta(days=10)
        future_point = app.TidePoint(datetime.fromisoformat(f"{future_day.isoformat()}T06:00:00+02:00"), 88.0, "astronomisch")
        merge_mock.return_value = [future_point]
        highlow_mock.return_value = ([future_point], [future_point])

        response = self.client.get(f"/api/tides?date={future_day.isoformat()}")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["message"], "geen toekomstige hoogteinformatie beschikbaar")
        self.assertEqual(payload["points"], [])
        self.assertEqual(len(payload["high_waters"]), 1)
        self.assertEqual(len(payload["low_waters"]), 1)
        self.assertTrue(payload["is_future"])

    @patch("app._get_locations_cached")
    def test_api_locations_filters(self, locations_mock):
        locations_mock.return_value = [
            {"code": "dordrecht.oudemaas.benedenmerwede", "name": "Dordrecht Oude Maas, Beneden Merwede"},
            {"code": "hoekvanholland", "name": "Hoek van Holland"},
        ]

        response = self.client.get("/api/locations?q=dord")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["code"], "dordrecht.oudemaas.benedenmerwede")

    def test_health_returns_ok(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "ok")
        self.assertIn("time", payload)

    def test_api_tides_rejects_invalid_date_format(self):
        response = self.client.get("/api/tides?date=2026/05/14")

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertIn("YYYY-MM-DD", payload["error"])

    def test_api_tides_rejects_invalid_location_chars(self):
        response = self.client.get(f"/api/tides?date={datetime.now(app.TIMEZONE).date().isoformat()}&location=dordrecht;<script>")

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertIn("ongeldige tekens", payload["error"])

    def test_api_tides_rejects_date_outside_allowed_range(self):
        response = self.client.get("/api/tides?date=2100-01-01")

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertIn("buiten toegestane range", payload["error"])

    def test_api_locations_rejects_bad_limit(self):
        response = self.client.get("/api/locations?limit=abc")

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertIn("positief geheel getal", payload["error"])

    def test_api_locations_rejects_control_chars(self):
        response = self.client.get("/api/locations?q=line%0Abreak")

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertIn("ongeldige tekens", payload["error"])

    def test_vandaag_page_has_expected_heading_and_no_chart(self):
        response = self.client.get("/vandaag")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Hoog en Laagwater voor vandaag in de Biesbosch", html)
        self.assertIn("Hoogwater", html)
        self.assertIn("Laagwater", html)
        self.assertNotIn("id=\"tideChart\"", html)


    def _punten(self, dag, start=0.0):
        t0 = datetime.fromisoformat(f"{dag.isoformat()}T00:00:00+01:00") - timedelta(hours=1)
        return [app.TidePoint(t0 + timedelta(minutes=10 * i), 50.0 + 40 * math.sin(i / 12.0), "meting") for i in range(160)]

    def _versiemap(self):
        return os.path.join(self.cache_root, app.STROMING_CODE_VERSIE)

    def _plaatjespad(self, dag, uur):
        return os.path.join(self._versiemap(), f"{dag.isoformat()}-{uur:02d}.jpg")

    def _vraag_plaatje(self, dag, uur):
        return self.client.get(f"/stroming/{dag.isoformat()}/{uur}.jpg")

    def _reset_cache(self):
        app._dag_cache.clear()
        app._dag_locks.clear()

    def test_index_renders_without_atlas(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("stroomatlas", response.get_data(as_text=True).lower())

    def test_slow_fetch_does_not_block_cached_image_of_other_date(self):
        self._reset_cache()
        vandaag = datetime.now(app.TIMEZONE).date()
        morgen = vandaag + timedelta(days=1)
        os.makedirs(self._versiemap())
        with open(self._plaatjespad(morgen, 3), "wb") as f:
            f.write(b"\xff\xd8gecached")
        vrijgeven = threading.Event()

        def traag(dag, code):
            vrijgeven.wait(5)
            return self._punten(dag)

        with patch("app._merge_points", side_effect=traag):
            achtergrond = threading.Thread(target=app._bereken_dag_gecached, args=(vandaag,))
            achtergrond.start()
            time.sleep(0.1)
            start = time.monotonic()
            response = self.client.get(f"/stroming/{morgen.isoformat()}/3.jpg")
            duur = time.monotonic() - start
            vrijgeven.set()
            achtergrond.join()
        self.assertEqual(response.status_code, 200)
        self.assertLess(duur, 1.0)

    def test_concurrent_requests_fetch_each_station_once(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()

        def traag(d, code):
            time.sleep(0.05)
            return self._punten(dag)

        with patch("app._merge_points", side_effect=traag) as merge_mock:
            draden = [threading.Thread(target=app._bereken_dag_gecached, args=(dag,)) for _ in range(8)]
            for d in draden:
                d.start()
            for d in draden:
                d.join()
        self.assertEqual(merge_mock.call_count, len(app.stroming.STATIONS))

    def test_kil_meting_gaat_naar_de_berekening(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        t0 = datetime.fromisoformat(f"{dag.isoformat()}T00:00:00+01:00") - timedelta(hours=1)
        meting = [app.TidePoint(t0 + timedelta(minutes=10 * i), 0.6, "meting") for i in range(160)]
        self.kil_mock.return_value = meting
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            toestanden = app._bereken_dag_gecached(dag)
        self.assertEqual(toestanden[5]["rivieren"]["Dordtse Kil"], -1)  # positief = eb
        self.assertAlmostEqual(toestanden[5]["rivier_f"]["Dordtse Kil"], 0.6)

    def test_kil_zonder_bruikbare_meting_valt_terug_en_geeft_geen_503(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        self.kil_mock.return_value = self._punten(dag)[:3]  # drie punten rond middernacht, de rest van de dag ongemeten
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            self.assertEqual(self._vraag_plaatje(dag, 9).status_code, 200)

    def test_fetch_kil_stroom_vangt_storing_op(self):
        with patch("app._fetch_observations", side_effect=TimeoutError):
            self.assertEqual(_ECHTE_FETCH_KIL(date(2026, 12, 14)), [])
        for fout in (ConnectionResetError, AttributeError):
            with patch("app._fetch_observations", side_effect=fout):
                self.assertEqual(_ECHTE_FETCH_KIL(date(2026, 12, 14)), [])

    def test_missing_data_is_cached_briefly(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        with patch("app._merge_points", return_value=[]) as merge_mock:
            self.assertEqual(self.client.get(f"/stroming/{dag.isoformat()}/1.jpg").status_code, 503)
            self.assertEqual(self.client.get(f"/stroming/{dag.isoformat()}/2.jpg").status_code, 503)
        self.assertEqual(merge_mock.call_count, 1)

    def test_partial_day_gives_no_raster(self):
        dag = datetime.now(app.TIMEZONE).date()
        halve_dag = [p for p in self._punten(dag) if p.timestamp.hour < 12 and p.timestamp.date() == dag]
        self.assertIsNone(app.stroming.naar_raster(halve_dag, dag))
        self.assertIsNotNone(app.stroming.naar_raster(self._punten(dag), dag))

    def test_stroming_image_serves_jpeg_and_caches(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)) as merge_mock:
            response = self.client.get(f"/stroming/{dag.isoformat()}/9.jpg")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content_type, "image/jpeg")
            self.assertTrue(response.get_data().startswith(b"\xff\xd8"))
            self.assertIn("max-age=1800", response.headers["Cache-Control"])
            calls = merge_mock.call_count
            self.assertEqual(calls, len(app.stroming.STATIONS))
            self.assertEqual(self.client.get(f"/stroming/{dag.isoformat()}/10.jpg").status_code, 200)
            self.assertEqual(merge_mock.call_count, calls)

    def test_image_comes_from_disk_without_redrawing(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            eerste = self._vraag_plaatje(dag, 9).get_data()
        self._reset_cache()  # andere worker: geheugen leeg, bestand er nog
        with patch("app._merge_points") as merge_mock, patch("app.stroming.render_uur_jpg") as render_mock:
            tweede = self._vraag_plaatje(dag, 9)
        self.assertEqual(tweede.get_data(), eerste)
        merge_mock.assert_not_called()
        render_mock.assert_not_called()

    def test_image_of_today_expires_after_30_minutes(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            self._vraag_plaatje(dag, 9)
            self._reset_cache()
            pad = self._plaatjespad(dag, 9)
            oud = time.time() - 31 * 60
            os.utime(pad, (oud, oud))
            with patch("app.stroming.render_uur_jpg", wraps=app.stroming.render_uur_jpg) as render_mock:
                self._vraag_plaatje(dag, 9)
            self.assertEqual(render_mock.call_count, 1)
            self.assertGreater(os.stat(pad).st_mtime, oud + 60)

    def test_image_redrawn_when_day_recalculated_after_file(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            self._vraag_plaatje(dag, 9)
            pad = self._plaatjespad(dag, 9)
            oud = time.time() - 60  # bestand ouder dan de dagberekening in deze worker
            os.utime(pad, (oud, oud))
            with patch("app.stroming.render_uur_jpg", wraps=app.stroming.render_uur_jpg) as render_mock:
                self._vraag_plaatje(dag, 9)
        self.assertEqual(render_mock.call_count, 1)

    def test_past_day_stays_valid_and_gets_long_browser_cache(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date() - timedelta(days=3)
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            eerste = self._vraag_plaatje(dag, 9)
            self.assertIn("max-age=86400", eerste.headers["Cache-Control"])
            self._reset_cache()
            pad = self._plaatjespad(dag, 9)
            oud = time.time() - 2 * 3600
            os.utime(pad, (oud, oud))
            with patch("app._merge_points") as merge_mock:
                tweede = self._vraag_plaatje(dag, 9)
        merge_mock.assert_not_called()
        self.assertEqual(tweede.get_data(), eerste.get_data())
        self.assertIn("max-age=86400", tweede.headers["Cache-Control"])

    def test_yesterday_gets_short_browser_cache(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date() - timedelta(days=1)
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            response = self._vraag_plaatje(dag, 9)
        # rond middernacht kan gisteren tijdens het verzoek eergisteren worden
        verwacht = "max-age=1800" if datetime.now(app.TIMEZONE).date() - dag == timedelta(days=1) else "max-age=86400"
        self.assertIn(verwacht, response.headers["Cache-Control"])

    def test_past_day_drawn_while_recent_is_redrawn(self):
        """Een plaatje getekend toen de dag nog vandaag was, mag niet 7 dagen blijven staan."""
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date() - timedelta(days=3)
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            self._vraag_plaatje(dag, 9)
        self._reset_cache()
        toen = datetime.combine(dag, datetime.min.time(), tzinfo=app.TIMEZONE).timestamp() + 10 * 3600
        os.utime(self._plaatjespad(dag, 9), (toen, toen))
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)) as merge_mock:
            response = self._vraag_plaatje(dag, 9)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(merge_mock.call_count, len(app.stroming.STATIONS))
        self.assertGreater(os.stat(self._plaatjespad(dag, 9)).st_mtime, toen)

    def test_write_removes_other_versions_and_old_files(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        andere = os.path.join(self.cache_root, "000000000000")
        os.makedirs(andere)
        open(os.path.join(andere, "x.jpg"), "wb").close()
        os.makedirs(self._versiemap())
        oud_pad = self._plaatjespad(dag - timedelta(days=20), 1)
        recent_pad = self._plaatjespad(dag - timedelta(days=2), 1)
        for pad in (oud_pad, recent_pad):
            open(pad, "wb").close()
        acht_dagen = time.time() - 8 * 24 * 3600
        os.utime(oud_pad, (acht_dagen, acht_dagen))
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)):
            self._vraag_plaatje(dag, 9)
        self.assertFalse(os.path.exists(andere))
        self.assertFalse(os.path.exists(oud_pad))
        self.assertTrue(os.path.exists(recent_pad))
        self.assertTrue(os.path.exists(self._plaatjespad(dag, 9)))

    def test_write_failure_still_serves_image(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        with patch("app._merge_points", side_effect=lambda d, c: self._punten(dag)), \
                patch("app.os.replace", side_effect=OSError("schijf vol")):
            response = self._vraag_plaatje(dag, 9)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_data().startswith(b"\xff\xd8"))
        self.assertFalse(os.path.exists(self._plaatjespad(dag, 9)))
        self.assertEqual(os.listdir(self._versiemap()), [])  # geen tijdelijk bestand achtergebleven

    def test_stroming_image_rejects_bad_hour_and_date(self):
        dag = datetime.now(app.TIMEZONE).date().isoformat()
        self.assertEqual(self.client.get(f"/stroming/{dag}/24.jpg").status_code, 404)
        self.assertEqual(self.client.get("/stroming/2026-13-45/3.jpg").status_code, 400)
        self.assertEqual(self.client.get("/stroming/2100-01-01/3.jpg").status_code, 400)

    def test_stroming_image_missing_data_returns_503(self):
        self._reset_cache()
        dag = datetime.now(app.TIMEZONE).date()
        with patch("app._merge_points", return_value=[]):
            response = self.client.get(f"/stroming/{dag.isoformat()}/3.jpg")
        self.assertEqual(response.status_code, 503)
        self.assertIn("error", response.get_json())

    def test_stroomatlas_redirects_to_stroming_keeping_date(self):
        response = self.client.get("/stroomatlas?date=2026-05-14")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/stroming?date=2026-05-14"))

    def test_stroming_page_has_24_images(self):
        response = self.client.get("/stroming")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True).count("<img "), 24)

    def test_stroming_page_starts_today_at_current_hour(self):
        def verwacht(nu):
            start = app.datetime.combine(nu.date(), app.datetime.min.time()) + app.timedelta(hours=nu.hour)
            laatste = start + app.timedelta(hours=23)
            return (f"/stroming/{start.date()}/{start.hour}.jpg", f"/stroming/{laatste.date()}/{laatste.hour}.jpg")

        voor = verwacht(app.datetime.now(app.TIMEZONE))
        html = self.client.get("/stroming").get_data(as_text=True)
        na = verwacht(app.datetime.now(app.TIMEZONE))
        srcs = re.findall(r'src="(/stroming/[^"]+\.jpg)"', html)
        self.assertEqual(len(srcs), 24)
        # Het verzoek kan over een heel uur heen lopen.
        self.assertIn((srcs[0], srcs[-1]), {voor, na})
        nu = app.datetime.now(app.TIMEZONE)
        morgen = (nu.date() + app.timedelta(days=1)).isoformat()
        html = self.client.get(f"/stroming?date={morgen}").get_data(as_text=True)
        srcs = re.findall(r'src="(/stroming/[^"]+\.jpg)"', html)
        self.assertEqual(srcs[0], f"/stroming/{morgen}/0.jpg")
        self.assertEqual(srcs[-1], f"/stroming/{morgen}/23.jpg")

    def test_stroming_uur_links_to_neighbouring_hours(self):
        vandaag = app.datetime.now(app.TIMEZONE).date()
        morgen = (vandaag + app.timedelta(days=1)).isoformat()
        html = self.client.get(f"/stroming/{vandaag}/11").get_data(as_text=True)
        self.assertIn(f'"/stroming/{vandaag}/10"', html)
        self.assertIn(f'"/stroming/{vandaag}/12"', html)
        self.assertIn(f'src="/stroming/{vandaag}/11.jpg"', html)
        html = self.client.get(f"/stroming/{vandaag}/23").get_data(as_text=True)
        self.assertIn(f'"/stroming/{morgen}/0"', html)
        laatste = vandaag + app.timedelta(days=app.MAX_API_DAY_OFFSET)
        html = self.client.get(f"/stroming/{laatste}/23").get_data(as_text=True)
        self.assertIn("volgende = null", html)
        self.assertEqual(self.client.get(f"/stroming/{vandaag}/24").status_code, 404)
        self.assertEqual(self.client.get("/stroming/2100-01-01/3").status_code, 400)


class CacheDirTests(unittest.TestCase):
    def test_cachedir_sets_cache_root_with_subfolder(self):
        script = "import app; print(app.STROMING_CACHE_MAP)"
        cwd = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, CACHEDIR="/cache")
        uit = subprocess.run([sys.executable, "-c", script], cwd=cwd, env=env, capture_output=True, text=True, check=True)
        self.assertEqual(uit.stdout.strip(), os.path.join("/cache", "getijden-cache"))


if __name__ == "__main__":
    unittest.main()
