# osm-portale

Punti di interesse e località da OpenStreetMap, assegnati al comune Istat, aggiornati ogni mese.

## File

| File | Contenuto |
|---|---|
| `dati/poi/<codice_regione>.csv` | Punti di interesse per regione: `osm_id, categoria, gruppo, nome, lat, lon, codice_istat, comune`, indirizzo, orari, sito, telefono, gestore, marchio, wikidata |
| `dati/localita.csv` | Città, paesi, frazioni, quartieri, rioni, località con comune e popolazione (quando indicata in OSM) |
| `dati/riepilogo_comuni.csv` | Numero di punti per comune e categoria |
| `categorie.csv` | Categorie estratte (tag OSM → categoria e gruppo). Per aggiungerne una basta una riga. |

Gruppi: istruzione, salute, spesa, ristorazione, servizi, tempo libero, trasporti, cultura (musei, gallerie d'arte, aree archeologiche, castelli, monumenti). Le fermate degli autobus non sono qui: sono nel repo dei dati GTFS, con le frequenze.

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

## Luoghi della cultura (Ministero della Cultura)

| File | Contenuto |
|---|---|
| `dati/cultura/luoghi_cultura.csv` | Musei, gallerie e raccolte, aree e parchi archeologici, monumenti, ville e palazzi storici, architetture fortificate, chiese, parchi e giardini storici, archivi e biblioteche statali: `id_mic, nome, tipo, indirizzo, cap, comune_fonte, provincia_fonte, regione_fonte, codice_istat, comune, lat, lon, sito, telefono, email, nota, uri` |
| `dati/cultura/comuni.csv` | Numero di luoghi per comune e tipo |
| `dati/cultura/stato.json` | Numero di luoghi, come è stato assegnato il comune, data |

Sono le schede ufficiali dei luoghi della cultura statali e non statali (circa 6.700) della banca dati DBUnico 2.0 del Ministero, lette dall'endpoint SPARQL di dati.beniculturali.it. Completano i punti di interesse OpenStreetMap del gruppo cultura con dati verificati, contatti e tipo di luogo.

Il comune si prende dall'indirizzo della scheda; se quel comune non esiste più (fusioni) o non si riconosce, dalle coordinate con i confini Istat. Quando le coordinate della scheda cadono in un altro comune la colonna `nota` lo segnala: in quei casi le coordinate della fonte sono da verificare. Una ventina di schede, senza coordinate e con un comune soppresso, restano senza codice Istat.

Il workflow `cultura.yml` gira ogni lunedì e riscrive i file solo se qualcosa è cambiato. Fonte: Ministero della Cultura, DBUnico 2.0 - Luoghi della cultura, licenza CC BY 4.0.
