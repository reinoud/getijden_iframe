# Getijden iFrame pagina

Kleine Flask-app die een HTML-pagina toont met:
- tijdstippen van hoog- en laagwater
- een grafiek met waterstanden per dag
- een stroompagina (`/stroming`) met per uur van de gekozen dag een kaartje met stroomrichtingen
- datumkeuze via pull-down

Data komt uit:
- https://rijkswaterstaatdata.nl/waterdata/
- https://ddapi20-waterwebservices.rijkswaterstaat.nl/swagger-ui/index.html

## Configuratie

Environment variabelen:
- `RWS_LOCATION_CODE` (default: `dordrecht.oudemaas.benedenmerwede`)
- `PORT` (default: `8000`)
- `CACHEDIR` (default: de tijdelijke map) map voor de cache van de stroomplaatjes; de app gebruikt de submap `getijden-cache`

API endpoints:
- `GET /api/tides?date=YYYY-MM-DD&location=<locatiecode>`
- `GET /api/locations?q=<zoekterm>&limit=60`
- `GET /health`
- `GET /stroming/<YYYY-MM-DD>/<uur>.jpg` kaartje met stroomrichtingen voor één uur (`uur` 0 t/m 23); 503 als waterstanddata ontbreekt

Parametervalidatie (misbruikpreventie):
- `date` moet `YYYY-MM-DD` zijn en binnen `vandaag - 31 dagen` t/m `vandaag + 183 dagen` vallen.
- `location` accepteert alleen letters/cijfers en `.` `_` `-` (max 80 tekens).
- `limit` moet een geheel getal zijn tussen `1` en `200`.
- `q` is maximaal 80 tekens en control characters worden geweigerd.

HTML endpoints:
- `GET /` volledige pagina met datumkeuze + grafiek
- `GET /stroming?date=YYYY-MM-DD` datumkeuze + 24 uurplaatjes met stroomrichtingen
- `GET /stroomatlas` doorverwijzing (302) naar `/stroming`, met behoud van `date`, voor bestaande embeds
- `GET /vandaag` compacte pagina voor vandaag (zonder grafiek) met alleen hoog- en laagwatertijden

## Stroommodel

De stroomrichtingen komen uit een eenvoudig ketenmodel (`stroming.py`): water stroomt van hoog naar laag.
De kreken vormen een keten van Dordrecht (Wantij) naar het oosten, met een doorgang naar de Beneden Merwede
bij Sliedrecht. Elk knooppunt heeft berging, zodat het binnenwater achterloopt op de rivier. Invoer zijn de
waterstanden van Dordrecht, Werkendam, Moerdijk en Hank.
Bij de doorgang wordt niet gemeten; het model neemt daar de waterstand van Werkendam, een uur later.
Die benadering blijft zo (besluit 2026-12-11).
Blauw is opkomend water (vloed), rood aflopend water (eb), een grijze stip is kentering. De parameters zijn
geijkt op de pijlen uit een presentatie; het model is een benadering, geen navigatiehulp.
De dagberekening wordt per proces in het geheugen gecachet (30 minuten). De plaatjes staan als bestand in een cachemap die de workers delen: `<CACHEDIR>/getijden-cache`, zonder `CACHEDIR` in de tijdelijke map. Zonder volume overleeft de cache een herstart van de container niet. Wil je de cache bewaren, zet dan `CACHEDIR` op een gekoppeld volume, zoals in het voorbeeld met Docker Compose hieronder. Plaatjes van gisteren en later gaan na 30 minuten opnieuw door de tekencode, die van eerdere dagen blijven 7 dagen staan en krijgen 24 uur browsercache.

De lengte van een pijl geeft de stroomsnelheid aan: lengte = basislengte · (0,5 + 0,7 · f), met f tussen 0 en 1. Bij de kreken en de doorgang is f = min(1, √(|q| / 6)) met q de modelstroom. Bij de rivieren is f = min(1, |v| / 1 m/s). Zonder meting wordt v geschat als 0,16 · √|Δh| m/s, met Δh het hoogteverschil in cm. Voor de Dordtse Kil haalt de app de gemeten stroomsnelheid op (RWS, locatie `dordrecht.dordtschekil`, elke 10 minuten, positief is eb). Richting en grootte komen dan uit die meting, met een kentering onder 0,05 m/s. Per uur geldt de meting die het dichtst bij het hele uur ligt, binnen 10 minuten. Voor uren zonder meting (bijvoorbeeld de rest van de lopende dag) valt de Kil terug op het hoogteverschil.

Bronvermelding: kaart &copy; OpenStreetMap-bijdragers, waterstanden en stroomsnelheid Dordtse Kil: Rijkswaterstaat.

## Lokaal draaien

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open daarna: `http://localhost:8000`

## Docker

Build en run:

```bash
docker build -t getijden-iframe .
docker run --rm -p 8000:8000 \
  -e RWS_LOCATION_CODE=dordrecht.oudemaas.benedenmerwede \
  getijden-iframe
```

De container start de app nu via **Gunicorn** als productie-WSGI server.
De bind-poort volgt daarbij de environment variabele `PORT` (default: `8000`).

Handmatig lokaal met Gunicorn starten kan ook:

```bash
gunicorn --bind 0.0.0.0:8000 --workers 2 --threads 4 --timeout 60 app:app
```

## GitHub Actions

- `tests.yml`: draait de testsuite en bouwt het image bij elke push en pull request.
- `images.yml`: bouwt bij een gepubliceerde GitHub-release het image (linux/amd64), scant het met Trivy en pusht het daarna naar `ghcr.io/reinoud/getijden-iframe`. Een kwetsbaarheid met ernst critical of high waarvoor een oplossing bestaat, stopt de release. Bij de release komt een SBOM in CycloneDX-formaat.

Tag `v1.2.3` levert de imagetags `1.2.3`, `1.2` en `latest`. Gebruik altijd een volledige semver-tag. Een prerelease krijgt alleen zijn eigen tag. Er zijn geen secrets nodig; de workflow gebruikt `GITHUB_TOKEN`.

Een release maken:
1. Zet bovenaan in `CHANGELOG.md` een paragraaf `## <versie> (<datum>)` en commit die.
2. Zet precies die paragraaf, zonder de kop, in een bestand (bijvoorbeeld `notes.md`) en draai `gh release create v<versie> --title v<versie> --notes-file notes.md`.

Releasenotes en changelog zijn gelijk. Wijzig je de notes na de release, werk dan ook de changelog bij.

Dependabot (`.github/dependabot.yml`) houdt de Python-pakketten, de actions en de images op een digest bij (`Dockerfile` en `Dockerfile.trivy`).

## iFrame embed

```html
<iframe
  src="https://jouw-host/"
  width="100%"
  height="520"
  style="border:0"
  loading="lazy"
></iframe>
```

Embed van de stroompagina:

```html
<iframe
  src="https://jouw-host/stroming"
  width="100%"
  height="900"
  style="border:0"
  loading="lazy"
></iframe>
```

Compacte embed voor alleen vandaag:

```html
<iframe
  src="https://jouw-host/vandaag"
  width="100%"
  height="240"
  style="border:0"
  loading="lazy"
></iframe>
```

## Example docker-compose

To run the app with Docker Compose, create a `docker-compose.yml` file with the following content:

```yaml
services:
  getijden-iframe:
    image: ghcr.io/reinoud/getijden-iframe:latest
    restart: unless-stopped
    ports:
      - 127.0.0.1:8000:8000
    environment:
      CACHEDIR: /cache
    volumes:
      - getijden-cache:/cache
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 30s
      timeout: 10s
      retries: 3

volumes:
  getijden-cache:
```

The volume `getijden-cache` keeps the cached flow images across container restarts. Without `CACHEDIR` and the volume the app works the same, but the cache starts empty after every restart.

