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
waterstanden van Dordrecht, Werkendam, Moerdijk en Hank (Geertruidenberg heeft geen waterstand in de RWS-API).
Blauw is opkomend water (vloed), rood aflopend water (eb), een grijze stip is kentering. De parameters zijn
geijkt op de pijlen uit een presentatie; het model is een benadering, geen navigatiehulp.
De dagberekening en de plaatjes worden per proces in het geheugen gecachet (30 minuten).

Bronvermelding: kaart &copy; OpenStreetMap-bijdragers.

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

Er zijn twee workflows toegevoegd:
- `tests.yml`: draait de testsuite bij elke push en pull request.
- `release-docker.yml`: bouwt en pusht het Docker image naar Docker Hub bij een gepubliceerde GitHub release.

Benodigde GitHub repository secrets:
- `DOCKERHUB_USERNAME`
- `DOCKERHUB_TOKEN` (Docker Hub access token)

Image tags bij release:
- `<dockerhub-user>/getijden-iframe:latest`
- `<dockerhub-user>/getijden-iframe:<release-tag>`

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
    image: reinoud/getijden-iframe
    restart: unless-stopped
    ports:
      - 127.0.0.1:8000:8000
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 30s
      timeout: 10s
      retries: 3
```

