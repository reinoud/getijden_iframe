import calendar
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, redirect, render_template, request, url_for

import stroming


RWS_BASE_URL = "https://ddapi20-waterwebservices.rijkswaterstaat.nl"
WATERDATA_INFO_URL = "https://rijkswaterstaatdata.nl/waterdata/"
DEFAULT_LOCATION_CODE = os.getenv("RWS_LOCATION_CODE", "dordrecht.oudemaas.benedenmerwede")
TIMEZONE = ZoneInfo("Europe/Amsterdam")
LOCATION_CACHE_TTL = timedelta(hours=6)
MAX_LOCATION_CODE_LENGTH = 80
MAX_SEARCH_QUERY_LENGTH = 80
MIN_API_DAY_OFFSET = -31
MAX_API_DAY_OFFSET = 183
STROMING_CACHE_TTL = 30 * 60
STROMING_MAX_DAGEN = 20
STROMING_VERLEDEN_TTL = 7 * 24 * 3600
# Altijd een eigen submap: het opruimen verwijdert alles naast de huidige versiemap.
STROMING_CACHE_MAP = os.path.join(os.getenv("CACHEDIR") or tempfile.gettempdir(), "getijden-cache")
STROMING_GEEN_DATA_TTL = 5 * 60
KIL_STROOM_CODE = "dordrecht.dordtschekil"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KAART_DETAIL = os.path.join(BASE_DIR, "static", "kaart_detail.jpg")
KAART_OVERZICHT = os.path.join(BASE_DIR, "static", "kaart_overzicht.jpg")
with open(os.path.join(BASE_DIR, "stroming.py"), "rb") as _f:
    STROMING_CODE_VERSIE = hashlib.sha256(_f.read()).hexdigest()[:12]
LOCATION_CODE_RE = re.compile(r"^[a-z0-9._-]+$", re.IGNORECASE)
DUTCH_WEEKDAYS = [
    "maandag",
    "dinsdag",
    "woensdag",
    "donderdag",
    "vrijdag",
    "zaterdag",
    "zondag",
]

DUTCH_MONTHS = [
    "januari",
    "februari",
    "maart",
    "april",
    "mei",
    "juni",
    "juli",
    "augustus",
    "september",
    "oktober",
    "november",
    "december",
]


@dataclass(frozen=True)
class TidePoint:
    timestamp: datetime
    value_cm: float
    source: str


_location_cache: List[Dict[str, str]] = []
_location_cache_expires_at: datetime | None = None
# (monotonic, toestanden, wandklok) per datum; de wandklok vergelijkt met de mtime van plaatjes op schijf
_dag_cache: "OrderedDict[date, Tuple[float, List[Dict] | None, float]]" = OrderedDict()
_dag_lock = threading.Lock()  # beschermt alleen de dicts, nooit een RWS-aanroep
_dag_locks: Dict[date, threading.Lock] = {}


def _parse_date(raw: str | None) -> date:
    if not raw:
        return datetime.now(TIMEZONE).date()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return datetime.now(TIMEZONE).date()


def _validate_api_date(raw: str | None) -> date:
    if raw:
        try:
            selected = date.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError("date moet het formaat YYYY-MM-DD hebben") from exc
    else:
        selected = datetime.now(TIMEZONE).date()
    today = datetime.now(TIMEZONE).date()
    min_day = today + timedelta(days=MIN_API_DAY_OFFSET)
    max_day = today + timedelta(days=MAX_API_DAY_OFFSET)
    if selected < min_day or selected > max_day:
        raise ValueError(
            f"date buiten toegestane range ({min_day.isoformat()} t/m {max_day.isoformat()})"
        )
    return selected


def _validate_location_code(raw: str | None) -> str:
    value = (raw or DEFAULT_LOCATION_CODE).strip()
    if not value:
        raise ValueError("location is verplicht")
    if len(value) > MAX_LOCATION_CODE_LENGTH:
        raise ValueError("location is te lang")
    if not LOCATION_CODE_RE.fullmatch(value):
        raise ValueError("location bevat ongeldige tekens")
    return value


def _validate_locations_query(raw: str | None) -> str:
    query = (raw or "").strip().lower()
    if len(query) > MAX_SEARCH_QUERY_LENGTH:
        raise ValueError("q is te lang")
    if any(ord(ch) < 32 for ch in query):
        raise ValueError("q bevat ongeldige tekens")
    return query


def _validate_limit(raw: str | None) -> int:
    if raw is None:
        return 50
    if not raw.isdigit():
        raise ValueError("limit moet een positief geheel getal zijn")
    limit = int(raw)
    if limit < 1 or limit > 200:
        raise ValueError("limit moet tussen 1 en 200 liggen")
    return limit


def _json_bad_request(message: str):
    return jsonify({"error": message}), 400


def _period_for_day(day: date) -> Tuple[str, str]:
    start_local = datetime.combine(day, datetime.min.time(), tzinfo=TIMEZONE)
    end_local = start_local + timedelta(days=1)
    return (
        start_local.isoformat(timespec="milliseconds"),
        end_local.isoformat(timespec="milliseconds"),
    )


def _post_json(path: str, payload: Dict) -> Dict:
    url = f"{RWS_BASE_URL}{path}"
    body = json.dumps(payload).encode("utf-8")
    req = Request(url, data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=30) as response:
        raw = response.read()
        if not raw or not raw.strip():
            return {}
        return json.loads(raw)


def _fetch_observations(
    location_code: str,
    day: date,
    process_type: str,
    grootheid: str = "WATHTE",
    eenheid: str = "cm",
    hoedanigheid: str = "NAP",
) -> List[TidePoint]:
    start, end = _period_for_day(day)
    payload = {
        "AquoPlusWaarnemingMetadata": {
            "AquoMetadata": {
                "Compartiment": {"Code": "OW"},
                "Grootheid": {"Code": grootheid},
                "Eenheid": {"Code": eenheid},
                "Hoedanigheid": {"Code": hoedanigheid},
                "ProcesType": process_type,
            }
        },
        "Locatie": {"Code": location_code},
        "Periode": {
            "Begindatumtijd": start,
            "Einddatumtijd": end,
        },
    }

    response = _post_json("/ONLINEWAARNEMINGENSERVICES/OphalenWaarnemingen", payload)
    rows: List[TidePoint] = []

    for observation in response.get("WaarnemingenLijst", []):
        for measurement in observation.get("MetingenLijst", []):
            measured = measurement.get("Meetwaarde", {})
            value = measured.get("Waarde_Numeriek")
            timestamp_str = measurement.get("Tijdstip")
            if value is None or not timestamp_str:
                continue
            ts = datetime.fromisoformat(timestamp_str).astimezone(TIMEZONE)
            if ts.date() == day:
                rows.append(TidePoint(timestamp=ts, value_cm=float(value), source=process_type))

    rows.sort(key=lambda p: p.timestamp)
    return rows


def _merge_points(day: date, location_code: str) -> List[TidePoint]:
    merged: Dict[datetime, TidePoint] = {}
    for process_type in ("verwachting", "meting", "astronomisch"):
        try:
            points = _fetch_observations(location_code, day, process_type)
        except (HTTPError, URLError, TimeoutError):
            continue

        for point in points:
            if point.timestamp not in merged:
                merged[point.timestamp] = point

    return sorted(merged.values(), key=lambda p: p.timestamp)


def _fetch_kil_stroom(day: date) -> List[TidePoint]:
    """Gemeten stroomsnelheid Dordtse Kil in m/s (positief = eb); lege lijst bij een storing."""
    try:
        return _fetch_observations(KIL_STROOM_CODE, day, "meting", "STROOMSHD", "m/s", "NVT")
    except Exception:  # de meting is optioneel; elke storing valt terug op de schatting
        return []


def _moving_average(values: List[float], window_size: int = 5) -> List[float]:
    if len(values) < window_size:
        return values[:]

    radius = window_size // 2
    smoothed: List[float] = []
    for idx in range(len(values)):
        lo = max(0, idx - radius)
        hi = min(len(values), idx + radius + 1)
        window = values[lo:hi]
        smoothed.append(sum(window) / len(window))
    return smoothed


def _find_high_low(points: List[TidePoint]) -> Tuple[List[TidePoint], List[TidePoint]]:
    if len(points) < 3:
        return ([], [])

    values = [p.value_cm for p in points]
    smooth = _moving_average(values)
    high_indices, low_indices = _local_extrema_indices(points, smooth)
    highs = _select_extrema(points, high_indices, kind="high", count=2)
    lows = _select_extrema(points, low_indices, kind="low", count=2)
    return (highs, lows)


def _serialize_points(points: List[TidePoint]) -> List[Dict]:
    return [
        {
            "timestamp": p.timestamp.isoformat(),
            "time": p.timestamp.strftime("%H:%M"),
            "value_cm": round(p.value_cm, 1),
            "source": p.source,
        }
        for p in points
    ]


def _date_options(anchor: date, span_days: int = 7) -> List[str]:
    return [(anchor + timedelta(days=delta)).isoformat() for delta in range(-span_days, span_days + 1)]


def _format_date_label_nl(day: date) -> str:
    weekday = DUTCH_WEEKDAYS[day.weekday()]
    month = DUTCH_MONTHS[day.month - 1]
    return f"{day.day} {month} {day.year} ({weekday})"


def _add_months(day: date, months: int) -> date:
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def _date_options_with_labels(anchor: date) -> List[Dict[str, str]]:
    start_day = _add_months(anchor, -1)
    end_day = _add_months(anchor, 6)
    options: List[Dict[str, str]] = []
    day_count = (end_day - start_day).days
    for delta in range(day_count + 1):
        current_day = start_day + timedelta(days=delta)
        label = _format_date_label_nl(current_day)
        if current_day == anchor:
            label = f"{label} - vandaag"
        options.append({"value": current_day.isoformat(), "label": label})
    return options


def _has_displayable_height_data(points: List[TidePoint]) -> bool:
    return any(point.source in {"verwachting", "meting"} for point in points)


def _dag_lock_voor(dag: date) -> threading.Lock:
    with _dag_lock:
        return _dag_locks.setdefault(dag, threading.Lock())


def _bereken_dag_gecached(dag: date) -> List[Dict] | None:
    """Dagberekening per datum. De lock per datum voorkomt dubbel ophalen; andere datums wachten niet."""
    def _uit_cache():
        hit = _dag_cache.get(dag)
        ttl = STROMING_CACHE_TTL if hit and hit[1] is not None else STROMING_GEEN_DATA_TTL
        if hit and time.monotonic() - hit[0] < ttl:
            return True, hit[1]
        return False, None

    with _dag_lock_voor(dag):
        with _dag_lock:
            gevonden, toestanden = _uit_cache()
        if gevonden:
            return toestanden
        reeksen = {}
        for sleutel, code in stroming.STATIONS.items():
            raster = stroming.naar_raster(_merge_points(dag, code), dag)
            if raster is None:
                reeksen = None
                break
            reeksen[sleutel] = raster
        # Uren zonder Kil-meting zijn None: bereken_dag schat die uit het verval.
        kil = stroming.per_uur(_fetch_kil_stroom(dag), dag) if reeksen else None
        toestanden = stroming.bereken_dag(reeksen, kil) if reeksen else None
        with _dag_lock:
            _dag_cache[dag] = (time.monotonic(), toestanden, time.time())
            while len(_dag_cache) > STROMING_MAX_DAGEN:
                oud, _ = _dag_cache.popitem(last=False)
                _dag_locks.pop(oud, None)
        return toestanden


def _is_verleden(dag: date, vandaag: date) -> bool:
    """Dagen voor gisteren veranderen niet meer; gisteren, vandaag en later wel."""
    return dag < vandaag - timedelta(days=1)


def _ruim_cache_op(versiemap: str) -> None:
    """Verwijdert submappen van andere versies en bestanden ouder dan 7 dagen in de huidige versiemap."""
    root = os.path.dirname(versiemap)
    for naam in os.listdir(root):
        pad = os.path.join(root, naam)
        if pad != versiemap:
            shutil.rmtree(pad, ignore_errors=True)
    grens = time.time() - STROMING_VERLEDEN_TTL
    for naam in os.listdir(versiemap):
        pad = os.path.join(versiemap, naam)
        try:
            if os.stat(pad).st_mtime < grens:
                os.remove(pad)
        except OSError:
            pass  # door de andere worker al opgeruimd


def _schrijf_plaatje(pad: str, data: bytes) -> None:
    """Atomair schrijven; een fout mag het verzoek niet laten falen."""
    versiemap = os.path.dirname(pad)
    try:
        os.makedirs(versiemap, exist_ok=True)
        fd, tijdelijk = tempfile.mkstemp(dir=versiemap, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tijdelijk, pad)
        except BaseException:
            try:
                os.remove(tijdelijk)
            except OSError:
                pass
            raise
        _ruim_cache_op(versiemap)
    except OSError:
        app.logger.exception("stroomplaatje niet naar schijf geschreven: %s", pad)


def _stroming_jpg(dag: date, uur: int, vandaag: date | None = None) -> bytes | None:
    vandaag = vandaag or datetime.now(TIMEZONE).date()
    pad = os.path.join(STROMING_CACHE_MAP, STROMING_CODE_VERSIE, f"{dag.isoformat()}-{uur:02d}.jpg")
    verleden = _is_verleden(dag, vandaag)
    try:
        mtime = os.stat(pad).st_mtime
        if time.time() - mtime < (STROMING_VERLEDEN_TTL if verleden else STROMING_CACHE_TTL):
            with _dag_lock:
                berekend = _dag_cache[dag][2] if dag in _dag_cache else 0.0
            # een nieuwere dagberekening in deze worker betekent verse data: opnieuw tekenen
            vers = berekend <= mtime
            if verleden:
                # alleen een plaatje dat getekend is nadat de dag verleden werd, ligt vast
                vers = mtime >= datetime.combine(dag + timedelta(days=2), datetime.min.time(), tzinfo=TIMEZONE).timestamp()
            if vers:
                with open(pad, "rb") as f:
                    return f.read()
    except OSError:
        pass
    toestanden = _bereken_dag_gecached(dag)
    if toestanden is None:
        return None
    titel = f"{_format_date_label_nl(dag)}, {uur:02d}:00"
    data = stroming.render_uur_jpg(toestanden[uur], titel, KAART_DETAIL, KAART_OVERZICHT)
    _schrijf_plaatje(pad, data)
    return data


def _fetch_locations() -> List[Dict[str, str]]:
    payload = {"CatalogusFilter": {}}
    response = _post_json("/METADATASERVICES/OphalenCatalogus", payload)

    seen: set[str] = set()
    locations: List[Dict[str, str]] = []
    for item in response.get("LocatieLijst", []):
        code = (item.get("Code") or "").strip()
        name = (item.get("Naam") or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        locations.append({"code": code, "name": name})

    locations.sort(key=lambda loc: (loc["name"].lower() or loc["code"].lower(), loc["code"].lower()))
    return locations


def _get_locations_cached() -> List[Dict[str, str]]:
    global _location_cache, _location_cache_expires_at

    now = datetime.now(TIMEZONE)
    if _location_cache and _location_cache_expires_at and now < _location_cache_expires_at:
        return _location_cache

    try:
        _location_cache = _fetch_locations()
        _location_cache_expires_at = now + LOCATION_CACHE_TTL
    except Exception:
        if not _location_cache:
            _location_cache = [{"code": DEFAULT_LOCATION_CODE, "name": DEFAULT_LOCATION_CODE}]
            _location_cache_expires_at = now + timedelta(minutes=10)

    return _location_cache


def _local_extrema_indices(points: List[TidePoint], smooth: List[float]) -> Tuple[List[int], List[int]]:
    high_indices: List[int] = []
    low_indices: List[int] = []

    for idx in range(1, len(points) - 1):
        prev_v = smooth[idx - 1]
        cur_v = smooth[idx]
        next_v = smooth[idx + 1]
        if cur_v >= prev_v and cur_v > next_v:
            high_indices.append(idx)
        if cur_v <= prev_v and cur_v < next_v:
            low_indices.append(idx)

    return (high_indices, low_indices)


def _select_extrema(points: List[TidePoint], candidate_indices: List[int], *, kind: str, count: int) -> List[TidePoint]:
    selected: List[TidePoint] = []
    selected_indices: set[int] = set()
    min_gap_seconds = timedelta(hours=4).total_seconds()

    def _can_add(candidate: TidePoint) -> bool:
        return all(abs((candidate.timestamp - item.timestamp).total_seconds()) >= min_gap_seconds for item in selected)

    def _pick(indices: List[int]) -> None:
        for idx in indices:
            candidate = points[idx]
            if not _can_add(candidate):
                continue
            selected.append(candidate)
            selected_indices.add(idx)
            if len(selected) >= count:
                return

    if kind == "high":
        ranked_candidates = sorted(candidate_indices, key=lambda idx: points[idx].value_cm, reverse=True)
        fallback_pool = sorted(range(1, len(points) - 1), key=lambda idx: points[idx].value_cm, reverse=True)
    else:
        ranked_candidates = sorted(candidate_indices, key=lambda idx: points[idx].value_cm)
        fallback_pool = sorted(range(1, len(points) - 1), key=lambda idx: points[idx].value_cm)

    _pick(ranked_candidates)
    if len(selected) < count:
        _pick([idx for idx in fallback_pool if idx not in selected_indices])

    selected.sort(key=lambda point: point.timestamp)
    return selected[:count]


app = Flask(__name__)


@app.route("/")
def index():
    selected_day = _parse_date(request.args.get("date"))
    selected_location = DEFAULT_LOCATION_CODE
    return render_template(
        "index.html",
        selected_date=selected_day.isoformat(),
        date_options=_date_options_with_labels(datetime.now(TIMEZONE).date()),
        default_location=DEFAULT_LOCATION_CODE,
        selected_location=selected_location,
        waterdata_info_url=WATERDATA_INFO_URL,
        swagger_url="https://ddapi20-waterwebservices.rijkswaterstaat.nl/swagger-ui/index.html",
    )


@app.route("/vandaag")
def vandaag():
    today = datetime.now(TIMEZONE).date()
    return render_template(
        "vandaag.html",
        selected_date=today.isoformat(),
        selected_location=DEFAULT_LOCATION_CODE,
    )


@app.route("/stroomatlas")
def stroomatlas_redirect():
    date_arg = request.args.get("date")
    return redirect(url_for("stroming_page", date=date_arg) if date_arg else url_for("stroming_page"), code=302)


@app.route("/stroming")
def stroming_page():
    nu = datetime.now(TIMEZONE)
    try:
        selected_day = _validate_api_date(request.args.get("date") or nu.date().isoformat())
    except ValueError:
        selected_day = nu.date()
    # Vandaag begint bij het huidige uur, een andere dag om middernacht.
    start = datetime.combine(selected_day, datetime.min.time()) + timedelta(
        hours=nu.hour if selected_day == nu.date() else 0
    )
    momenten = [start + timedelta(hours=h) for h in range(24)]
    return render_template(
        "stroming.html",
        selected_date=selected_day.isoformat(),
        date_options=_date_options_with_labels(nu.date()),
        hours=[(m.date().isoformat(), m.hour, f"{m.hour:02d}:00") for m in momenten],
    )


@app.route("/stroming/<datum>/<int:uur>")
def stroming_uur(datum: str, uur: int):
    try:
        dag = _validate_api_date(datum)
    except ValueError as exc:
        return _json_bad_request(str(exc))
    if not 0 <= uur <= 23:
        return jsonify({"error": "uur moet tussen 0 en 23 liggen"}), 404
    moment = datetime.combine(dag, datetime.min.time())
    buren = []
    for stap in (-1, 1):
        ander = moment + timedelta(hours=uur + stap)
        try:
            _validate_api_date(ander.date().isoformat())
            buren.append(f"/stroming/{ander.date().isoformat()}/{ander.hour}")
        except ValueError:
            buren.append(None)
    return render_template(
        "stroming_uur.html",
        datum=dag.isoformat(),
        uur=uur,
        vorige=buren[0],
        volgende=buren[1],
    )


@app.route("/stroming/<datum>/<int:uur>.jpg")
def stroming_image(datum: str, uur: int):
    try:
        dag = _validate_api_date(datum)
    except ValueError as exc:
        return _json_bad_request(str(exc))
    if not 0 <= uur <= 23:
        return jsonify({"error": "uur moet tussen 0 en 23 liggen"}), 404
    vandaag = datetime.now(TIMEZONE).date()
    try:
        data = _stroming_jpg(dag, uur, vandaag)
    except Exception:  # pragma: no cover
        app.logger.exception("stroomkaart mislukt voor %s %s", dag, uur)
        return jsonify({"error": "stroomkaart kon niet worden gemaakt"}), 502
    if data is None:
        return jsonify({"error": "waterstanddata niet beschikbaar voor deze datum"}), 503
    response = app.response_class(data, mimetype="image/jpeg")
    max_age = 86400 if _is_verleden(dag, vandaag) else 1800
    response.headers["Cache-Control"] = f"public, max-age={max_age}"
    return response


@app.route("/api/locations")
def api_locations():
    try:
        query = _validate_locations_query(request.args.get("q"))
        limit = _validate_limit(request.args.get("limit"))
    except ValueError as exc:
        return _json_bad_request(str(exc))

    locations = _get_locations_cached()
    if query:
        filtered = [
            loc
            for loc in locations
            if query in loc["code"].lower() or query in loc["name"].lower()
        ]
    else:
        filtered = locations

    return jsonify({"count": len(filtered), "items": filtered[:limit]})


@app.route("/api/tides")
def api_tides():
    try:
        selected_day = _validate_api_date(request.args.get("date"))
        location = _validate_location_code(request.args.get("location"))
    except ValueError as exc:
        return _json_bad_request(str(exc))

    try:
        points = _merge_points(selected_day, location)
        highs, lows = _find_high_low(points)
    except Exception as exc:  # pragma: no cover
        return jsonify({"error": str(exc)}), 502

    is_future = selected_day > datetime.now(TIMEZONE).date()
    graph_points = points
    message = None
    if is_future and not _has_displayable_height_data(points):
        graph_points = []
        message = "geen toekomstige hoogteinformatie beschikbaar"

    return jsonify(
        {
            "date": selected_day.isoformat(),
            "location": location,
            "point_count": len(graph_points),
            "points": _serialize_points(graph_points),
            "high_waters": _serialize_points(highs),
            "low_waters": _serialize_points(lows),
            "sources_checked": ["verwachting", "meting", "astronomisch"],
            "message": message,
            "is_future": is_future,
        }
    )


@app.route("/health")
def health():
    return jsonify(
        {
            "status": "ok",
            "time": datetime.now(TIMEZONE).isoformat(timespec="seconds"),
            "default_location": DEFAULT_LOCATION_CODE,
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")))


