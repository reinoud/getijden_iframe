# Wijzigingen

Per versie de wijzigingen, gelijk aan de releasenotes op GitHub (https://github.com/reinoud/getijden_iframe/releases). De nieuwste versie staat bovenaan.

## 1.2.0 (2026-12-15)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.2.0`

Ook beschikbaar onder de tags `1.2` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.2.0.cdx.json`.

**Bijwerken vanaf 1.1.6.** Geen verplichte instelling. De plaatjescache krijgt vanzelf een nieuwe versiemap, dus oude plaatjes komen niet terug. De app haalt nu ook de gemeten stroomsnelheid van de Dordtse Kil op bij Rijkswaterstaat.

**Nieuw**
- De lengte van elke pijl op de stroomplaatjes geeft de stroomsnelheid aan: een lange pijl is snelle stroming, een korte pijl langzame stroming. Kleur en richting blijven gelijk.
- De Dordtse Kil gebruikt de gemeten stroomsnelheid (RWS, STROOMSHD, locatie `dordrecht.dordtschekil`) voor richting en pijllengte. Voor uren zonder meting, ook op een deels gemeten dag, schat de app de stroming uit het hoogteverschil, zoals bij de andere rivieren. Ontbrekende stroomdata geeft nooit een fout.
- De legenda noemt de pijllengte en de bronvermelding noemt de stroomsnelheid van de Kil.

## 1.1.6 (2026-12-14)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.1.6`

Ook beschikbaar onder de tags `1.1` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.1.6.cdx.json`.

**Bijwerken vanaf 1.1.5.** Geen verplichte instelling. Gebruikte je `TMPDIR` om de cache op een volume te zetten, gebruik dan `CACHEDIR`. Zonder `CACHEDIR` blijft `TMPDIR` werken. Zie het voorbeeld met Docker Compose in de README.

**Nieuw**
- De variabele `CACHEDIR` bepaalt waar de cache van de stroomplaatjes staat. De app gebruikt daarin de submap `getijden-cache`. Zonder `CACHEDIR` blijft de cache in de tijdelijke map staan.

## 1.1.5 (2026-12-14)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.1.5`

Ook beschikbaar onder de tags `1.1` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.1.5.cdx.json`.

**Bijwerken vanaf 1.1.4.** Geen verplichte instelling. De cache staat in `<TMPDIR>/getijden-cache`. Wil je dat de cache een herstart van de container overleeft, zet dan `TMPDIR` op een gekoppeld volume, bijvoorbeeld `TMPDIR=/cache` met een volume op `/cache`. Zie het voorbeeld met Docker Compose in de README.

**Gewijzigd**
- De uurplaatjes van `/stroming` worden als bestand in een schijfcache bewaard, die beide workers delen. Een plaatje wordt zo één keer getekend in plaats van per worker.
- Plaatjes van dagen vóór gisteren blijven 7 dagen in de cache en krijgen 24 uur browsercache. Gisteren, vandaag en later houden 30 minuten.

**Opgelost**
- Plaatjes van vandaag en later werden na de eerste keer niet meer ververst, ook niet als de waterstanden veranderden.

## 1.1.4 (2026-12-14)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.1.4`

Ook beschikbaar onder de tags `1.1` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.1.4.cdx.json`.

**Bijwerken vanaf 1.1.3.** Geen nieuwe instelling.

**Nieuw**
- Elk uurplaatje van `/stroming` heeft linksonder een grafiekje met de waterstanden van die dag bij Dordrecht, Werkendam, Moerdijk en Hank, in cm NAP. Een rode streep markeert het uur van het plaatje.

## 1.1.3 (2026-12-12)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.1.3`

Ook beschikbaar onder de tags `1.1` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.1.3.cdx.json`.

**Bijwerken vanaf 1.1.2.** Geen nieuwe instelling.

**Gewijzigd**
- Het overzicht op `/stroming` begint voor vandaag bij het huidige uur en toont de 24 uur daarna, dus tot in de volgende dag. Kies je een andere datum, dan begint het overzicht om 00:00 van die dag.

## 1.1.2 (2026-12-12)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.1.2`

Ook beschikbaar onder de tags `1.1` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.1.2.cdx.json`.

**Bijwerken vanaf 1.1.1.** Geen nieuwe instelling.

**Nieuw**
- Op de kijkpagina per uur (`/stroming/<datum>/<uur>`) gaat pijl links naar een uur eerder en pijl rechts naar een uur later, ook over de dag heen. Met Ctrl, Alt, Cmd of Shift erbij doet de pagina niets, zodat de sneltoetsen van de browser blijven werken.

## 1.1.1 (2026-12-11)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.1.1`

Ook beschikbaar onder de tags `1.1` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.1.1.cdx.json`.

**Bijwerken vanaf 1.1.0.** Geen nieuwe instelling. Het image is groter, ongeveer 480 MB in plaats van 270 MB, omdat PyMuPDF 2.2 extra pakketten meeneemt.

**Onderhoud**
- gunicorn 22.0.0 naar 27.0.1, Flask 3.0.3 naar 3.1.3, PyMuPDF 1.26.0 naar 2.2.
- De stroomkaart gebruikt `import pymupdf` in plaats van de verouderde naam `fitz`.

## 1.1.0 (2026-12-11)

**Image** (linux/amd64), gescand met trivy vóór de push:
- `ghcr.io/reinoud/getijden-iframe:1.1.0`

Ook beschikbaar onder de tags `1.1` en `latest`. Bij de release staat een SBOM in CycloneDX-formaat: `getijden-iframe-1.1.0.cdx.json`.

**Bijwerken vanaf 1.0.6.** Het image staat nu op ghcr.io en niet meer op Docker Hub. Vervang `reinoud/getijden-iframe` door `ghcr.io/reinoud/getijden-iframe`. De pagina's `/`, `/vandaag` en `/stroomatlas` blijven werken; er is geen nieuwe instelling. De afbeeldingen van de oude stroomatlas zijn vervallen (zie Gewijzigd).

**Nieuw**
- Stroomkaart per uur voor de Sliedrechtse Biesbosch op `/stroming`, berekend uit de waterstanden van Rijkswaterstaat bij Dordrecht, Werkendam, Moerdijk en Hank. Blauw is opkomend water, rood aflopend water, een grijze stip is kentering.
- Kijkpagina per uur op `/stroming/<datum>/<uur>`: klik op de rechterhelft van de kaart voor een uur later, op de linkerhelft voor een uur eerder.

**Gewijzigd**
- `/stroomatlas` stuurt door naar `/stroming`, met behoud van de gekozen datum. De oude stroomatlas met de PDF is verwijderd.
- De afbeeldingen `/stroomatlas/moment/<offset>.png` en `/stroomatlas/legend.png` zijn vervallen en geven 404. Gebruik in plaats daarvan `/stroming/<datum>/<uur>.jpg`.

**Onderhoud**
- Images op ghcr.io met een Trivy-scan en een SBOM per release, in plaats van Docker Hub.
- Basisimage `python:3.12-slim` op een digest, met de beveiligingsupdates van Debian bij het bouwen. Dependabot houdt pakketten, actions en images bij.
