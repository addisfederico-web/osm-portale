# osm-portale-immobiliare

Punti di interesse e località da OpenStreetMap, assegnati al comune Istat, aggiornati ogni mese.

## File

| File | Contenuto |
|---|---|
| `dati/poi/<codice_regione>.csv` | Punti di interesse per regione: `osm_id, categoria, gruppo, nome, lat, lon, codice_istat, comune`, indirizzo, orari, sito, telefono, gestore, marchio, wikidata |
| `dati/localita.csv` | Città, paesi, frazioni, quartieri, rioni, località con comune e popolazione (quando indicata in OSM) |
| `dati/riepilogo_comuni.csv` | Numero di punti per comune e categoria |
| `categorie.csv` | Categorie estratte (tag OSM → categoria e gruppo). Per aggiungerne una basta una riga. |

Gruppi: istruzione, salute, spesa, ristorazione, servizi, tempo libero, trasporti. Le fermate degli autobus non sono qui: sono nel repo dei dati GTFS, con le frequenze.

## Aggiornamento

Ogni mese il giorno 2 il workflow scarica l'estratto italiano di Geofabrik, filtra gli oggetti con osmium, calcola un punto per ogni oggetto (il centro per aree ed edifici) e assegna il comune con i confini Istat.

Dati © OpenStreetMap contributors, licenza ODbL: chi li usa deve citare "© OpenStreetMap contributors".

## Aree protette

| File | Contenuto |
|---|---|
| `dati/aree_protette/aree.csv` | Parchi nazionali e regionali, riserve naturali, siti Natura 2000 e altre aree protette naturali (escluse le aree protette sociali e culturali, classi OSM 21-29): nome, tipo, classe di protezione, ente gestore, superficie, comuni interessati |
| `dati/aree_protette/comuni.csv` | Per ogni comune: superficie totale, superficie in area protetta e percentuale (aree sovrapposte contate una volta), di cui parchi e riserve, nomi delle aree |

Per chi compra terreni o ristruttura: in area protetta valgono vincoli edilizi e paesaggistici più stretti. Fonte: OpenStreetMap (ODbL), confini comunali Istat; superfici calcolate in proiezione equivalente (EPSG:3035). Aggiornamento insieme ai punti di interesse.

## Elettrodotti e antenne

| File | Contenuto |
|---|---|
| `dati/infrastrutture/elettrodotti.geojson.gz` | Linee elettriche di alta e altissima tensione (da 100 kV), aeree e interrate, con tensione e gestore |
| `dati/infrastrutture/antenne.csv` | Antenne, tralicci e ripetitori per telecomunicazioni con coordinate e comune |
| `dati/infrastrutture/comuni.csv` | Per ogni comune: km di linee ad alta tensione, tensione massima, numero di antenne |

Per chi compra: la distanza da elettrodotti e ripetitori è una delle domande più frequenti. Fonte: OpenStreetMap (ODbL); la mappatura delle antenne in OSM non è completa.
