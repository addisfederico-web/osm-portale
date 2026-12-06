"""Punti di interesse e località da OpenStreetMap, per comune.

Fonte: estratto italiano di OpenStreetMap pubblicato ogni giorno da Geofabrik
(© OpenStreetMap contributors, licenza ODbL: chi usa i dati deve citare
"© OpenStreetMap contributors").

Passi:
 1. scarica italy-latest.osm.pbf (circa 2 GB)
 2. osmium tieni solo gli oggetti delle categorie in categorie.csv e i luoghi abitati (place=*)
 3. per ogni oggetto calcola un punto (per aree ed edifici: il centro), assegna il comune con i
    confini Istat e scrive un CSV per regione

Uscita:
  dati/poi/<codice_regione>.csv   osm_id, categoria, gruppo, nome, lat, lon, codice_istat, comune, + indirizzo/orari/sito
  dati/localita.csv               città, paesi, frazioni, quartieri, località (place=*) con comune
  dati/riepilogo_comuni.csv       numero di punti per comune e categoria
  dati/stato.json                 data dell'estratto OSM elaborato
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import requests

AREE_VERSIONE = 2
PBF_URL = "https://download.geofabrik.de/europe/italy-latest.osm.pbf"
STATE_URL = "https://download.geofabrik.de/europe/italy-updates/state.txt"
CONFINI = "https://www.istat.it/storage/cartografia/confini_amministrativi/generalizzati/{a}/Limiti0101{a}_g.zip"
LUOGHI = {"city": "città", "town": "cittadina", "village": "paese", "hamlet": "frazione", "suburb": "quartiere",
          "quarter": "quartiere", "neighbourhood": "rione", "locality": "località", "isolated_dwelling": "case sparse",
          "island": "isola", "islet": "isolotto"}
EXTRA = ["addr:street", "addr:housenumber", "addr:postcode", "opening_hours", "website", "phone", "operator", "brand", "wikidata"]
CACHE = Path("cache")
DATI = Path("dati")
STATO_PATH = DATI / "stato.json"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) dati-osm/1.0"


def scarica(url: str, dest: Path) -> None:
    # curl: ripiega da IPv6 a IPv4 da solo (i runner GitHub non hanno IPv6) e riprende i download interrotti
    subprocess.run(["curl", "-sS", "-L", "-4", "--retry", "5", "--retry-delay", "20", "-C", "-",
                    "-A", S.headers["User-Agent"], "-o", str(dest), url], check=True)


def testo(url: str) -> str:
    return subprocess.run(["curl", "-sS", "-L", "-4", "--retry", "5", "-A", S.headers["User-Agent"], url],
                          check=True, capture_output=True, text=True).stdout


def carica_comuni():
    """Poligoni dei comuni (Istat, generalizzati) in WGS84 + indice spaziale."""
    import numpy as np
    import shapefile
    import shapely
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.strtree import STRtree
    anno = date.today().year + 1
    r = None
    while anno > date.today().year - 4:
        r = S.get(CONFINI.format(a=anno), timeout=300)
        if r.status_code == 200:
            break
        anno -= 1
    z = zipfile.ZipFile(io.BytesIO(r.content))
    shp = next(n for n in z.namelist() if re.search(r"/Com\d+_g_WGS84\.shp$", n))
    base = shp[:-4]
    tr = Transformer.from_crs(z.read(base + ".prj").decode(), "EPSG:4326", always_xy=True)
    sf = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")),
                          shx=io.BytesIO(z.read(base + ".shx")), encoding="utf-8")
    campi = [f[0] for f in sf.fields[1:]]
    geoms, info = [], []
    for sr in sf.iterShapeRecords():
        rec = dict(zip(campi, sr.record))
        g = shapely.transform(shape(sr.shape.__geo_interface__), lambda c: np.column_stack(tr.transform(c[:, 0], c[:, 1]))).buffer(0)
        geoms.append(g)
        info.append((str(rec.get("PRO_COM_T") or rec.get("PRO_COM")).zfill(6), rec.get("COMUNE", ""), str(rec.get("COD_REG")).zfill(2)))
    print(f"confini comuni {anno}: {len(geoms)}", flush=True)
    return STRtree(geoms), geoms, info


def punto(geom: dict):
    t, c = geom["type"], geom["coordinates"]
    if t == "Point":
        return c[0], c[1]
    if t == "LineString":
        pts = c
    elif t == "Polygon":
        pts = c[0]
    elif t == "MultiPolygon":
        pts = max((p[0] for p in c), key=len)
    elif t == "MultiLineString":
        pts = [p for linea in c for p in linea]
    else:
        return None
    if not pts:
        return None
    from shapely.geometry import Polygon
    if t in ("Polygon", "MultiPolygon") and len(pts) >= 4:
        poly = Polygon(pts)
        if poly.is_valid:
            p = poly.representative_point()
            return p.x, p.y
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def main() -> int:
    from shapely.geometry import Point
    CACHE.mkdir(exist_ok=True)
    DATI.mkdir(exist_ok=True)
    stato = json.loads(STATO_PATH.read_text(encoding="utf-8")) if STATO_PATH.exists() else {}
    seq = testo(STATE_URL)
    ts = re.search(r"timestamp=(\S+)", seq).group(1).replace("\\:", ":")
    print(f"estratto Geofabrik: {ts}", flush=True)
    aree_ok = (DATI / "aree_protette" / "comuni.csv").exists() and stato.get("aree_versione") == AREE_VERSIONE \
        and (DATI / "infrastrutture" / "comuni.csv").exists()
    if stato.get("estratto") == ts and aree_ok and not os.environ.get("FORZA"):
        print("estratto già elaborato")
        return 0
    cat = list(csv.DictReader(open("categorie.csv", encoding="utf-8")))
    mappa = {(c["chiave"], c["valore"]): (c["categoria"], c["gruppo"]) for c in cat}
    pbf = CACHE / "italia.osm.pbf"
    if not pbf.exists():
        scarica(PBF_URL, pbf)
    filtri = sorted({f"nwr/{c['chiave']}={c['valore']}" for c in cat}) + ["n/place=" + ",".join(LUOGHI)]
    filtrato = CACHE / "filtrato.osm.pbf"
    subprocess.run(["osmium", "tags-filter", "--overwrite", "-o", str(filtrato), str(pbf)] + filtri, check=True)
    seqf = CACHE / "oggetti.geojsonseq"
    subprocess.run(["osmium", "export", "--overwrite", "-f", "geojsonseq", "-a", "type,id",
                    "-o", str(seqf), str(filtrato)], check=True)
    albero, geoms, info = carica_comuni()

    def comune_di(lon, lat):
        p = Point(lon, lat)
        for i in albero.query(p):
            if geoms[i].covers(p):
                return info[i]
        return ("", "", "")

    per_regione: dict[str, list] = {}
    localita, conteggi = [], Counter()
    visti = set()
    with seqf.open(encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip().lstrip("\x1e")
            if not linea:
                continue
            o = json.loads(linea)
            pr = o.get("properties", {})
            oid = f"{pr.get('@type', '')[:1]}{pr.get('@id', '')}"
            if oid in visti:
                continue
            visti.add(oid)
            pt = punto(o.get("geometry") or {})
            if pt is None:
                continue
            lon, lat = round(pt[0], 6), round(pt[1], 6)
            if "place" in pr and pr["place"] in LUOGHI and pr.get("name"):
                cod, com, reg = comune_di(lon, lat)
                if not cod:
                    continue  # fuori dall'Italia (l'estratto Geofabrik ha dei margini)
                localita.append([oid, LUOGHI[pr["place"]], pr.get("name", ""), lat, lon, cod, com,
                                 pr.get("population", ""), pr.get("wikidata", "")])
                continue
            trovato = next(((k, v) for k, v in mappa if pr.get(k) == v), None)
            if trovato is None:
                continue
            categoria, gruppo = mappa[trovato]
            cod, com, reg = comune_di(lon, lat)
            if not cod:
                continue  # fuori dall'Italia (estratto con margini)
            per_regione.setdefault(reg, []).append([oid, categoria, gruppo, pr.get("name", ""), lat, lon, cod, com] +
                                                    [pr.get(k, "") for k in EXTRA])
            conteggi[(cod, com, categoria)] += 1
    head = ["osm_id", "categoria", "gruppo", "nome", "lat", "lon", "codice_istat", "comune"] + \
           [k.replace("addr:", "indirizzo_").replace(":", "_") for k in EXTRA]
    (DATI / "poi").mkdir(exist_ok=True)
    for vecchio in (DATI / "poi").glob("*.csv"):
        vecchio.unlink()
    for reg, righe in sorted(per_regione.items()):
        with (DATI / "poi" / f"{reg}.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(head)
            w.writerows(sorted(righe, key=lambda r: (r[6], r[1], r[3])))
    with (DATI / "localita.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["osm_id", "tipo", "nome", "lat", "lon", "codice_istat", "comune", "popolazione", "wikidata"])
        w.writerows(sorted(localita, key=lambda r: (r[5], r[2])))
    with (DATI / "riepilogo_comuni.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["codice_istat", "comune", "categoria", "numero"])
        w.writerows(sorted([*k, v] for k, v in conteggi.items()))
    tot = sum(len(v) for v in per_regione.values())
    aree_protette(pbf, geoms, info)
    elettrodotti_antenne(pbf, geoms, info)
    stato["aree_versione"] = AREE_VERSIONE
    stato.update({"estratto": ts, "punti": tot, "localita": len(localita), "elaborato": str(date.today())})
    STATO_PATH.write_text(json.dumps(stato, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"punti di interesse: {tot} | località: {len(localita)}")
    return 0



# ------------------------------------------------------------ aree protette
def aree_protette(pbf: Path, geoms: list, info: list) -> None:
    """Parchi nazionali e regionali, riserve, aree Natura 2000 e altre aree protette mappate in
    OpenStreetMap; per ogni comune la superficie protetta (aree sovrapposte contate una volta)."""
    import shapely
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.strtree import STRtree
    out = DATI / "aree_protette"
    out.mkdir(exist_ok=True)
    f_pbf, f_seq = CACHE / "aree.osm.pbf", CACHE / "aree.geojsonseq"
    subprocess.run(["osmium", "tags-filter", "--overwrite", "-o", str(f_pbf), str(pbf),
                    "wr/boundary=protected_area,national_park", "wr/leisure=nature_reserve"], check=True)
    subprocess.run(["osmium", "export", "--overwrite", "-f", "geojsonseq", "--geometry-types=polygon",
                    "-a", "type,id", "-o", str(f_seq), str(f_pbf)], check=True)
    tr = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)  # proiezione equivalente (aree in m²)

    def proietta(g):
        return shapely.transform(g, lambda c: np.column_stack(tr.transform(c[:, 0], c[:, 1])))

    import numpy as np
    aree, poligoni = [], []
    with f_seq.open(encoding="utf-8") as fh:
        for riga in fh:
            riga = riga.strip().lstrip("\x1e")
            if not riga:
                continue
            f = json.loads(riga)
            pr = f.get("properties", {})
            try:
                g = proietta(shape(f["geometry"])).buffer(0)
            except Exception:
                continue
            if g.is_empty or g.area < 1000:
                continue
            classe = str(pr.get("protect_class", "")).strip()
            if classe.isdigit() and 21 <= int(classe) <= 29:
                continue  # aree protette "sociali/culturali" (cimiteri, siti storici, aree residenziali): non naturali
            parco = pr.get("boundary") == "national_park" or pr.get("leisure") == "nature_reserve" or \
                classe in ("1", "1a", "1b", "2", "3", "4", "5", "6")
            aree.append({"osm_id": f"{pr.get('@type', '')[:1]}{pr.get('@id', '')}", "nome": pr.get("name", ""),
                         "tipo": pr.get("protection_title") or pr.get("designation") or pr.get("boundary") or pr.get("leisure"),
                         "protect_class": classe, "parco_o_riserva": "si" if parco else "no",
                         "ente": pr.get("operator", ""), "sito_web": pr.get("website", ""), "wikidata": pr.get("wikidata", ""),
                         "area_km2": round(g.area / 1e6, 3)})
            poligoni.append(g)
    print(f"aree protette: {len(aree)}", flush=True)
    albero = STRtree(poligoni)
    comuni_aree = defaultdict(list)
    with (out / "comuni.csv").open("w", newline="", encoding="utf-8") as fc:
        w = csv.writer(fc)
        w.writerow(["codice_istat", "comune", "area_comune_km2", "area_protetta_km2", "pct_protetta",
                    "area_parchi_riserve_km2", "pct_parchi_riserve", "aree", "nomi"])
        for gc, (cod, nome, _) in zip(geoms, info):
            gp = proietta(gc)
            idx = [i for i in albero.query(gp) if poligoni[i].intersects(gp)]
            tutte = [poligoni[i].intersection(gp) for i in idx]
            parchi = [poligoni[i].intersection(gp) for i in idx if aree[i]["parco_o_riserva"] == "si"]
            a_tot = shapely.union_all(tutte).area if tutte else 0.0
            a_par = shapely.union_all(parchi).area if parchi else 0.0
            for i in idx:
                comuni_aree[i].append(cod)
            nomi = sorted({aree[i]["nome"] for i in idx if aree[i]["nome"]})
            w.writerow([cod, nome, round(gp.area / 1e6, 3), round(a_tot / 1e6, 3),
                        round(100 * a_tot / gp.area, 2) if gp.area else 0, round(a_par / 1e6, 3),
                        round(100 * a_par / gp.area, 2) if gp.area else 0, len(idx), " | ".join(nomi)[:500]])
    with (out / "aree.csv").open("w", newline="", encoding="utf-8") as fa:
        w = csv.DictWriter(fa, fieldnames=list(aree[0].keys()) + ["comuni"])
        w.writeheader()
        for i, a in enumerate(aree):
            w.writerow({**a, "comuni": " ".join(sorted(comuni_aree.get(i, [])))})


# ------------------------------------------------------------ elettrodotti e antenne
def elettrodotti_antenne(pbf: Path, geoms: list, info: list) -> None:
    """Linee elettriche di alta tensione (da 100 kV in su) e antenne/ripetitori per telecomunicazioni,
    con il riepilogo per comune (km di linee, numero di antenne)."""
    import gzip
    import numpy as np
    import shapely
    from pyproj import Transformer
    from shapely.geometry import shape, Point
    from shapely.strtree import STRtree
    out = DATI / "infrastrutture"
    out.mkdir(exist_ok=True)
    f_pbf, f_seq = CACHE / "infra.osm.pbf", CACHE / "infra.geojsonseq"
    subprocess.run(["osmium", "tags-filter", "--overwrite", "-o", str(f_pbf), str(pbf),
                    "w/power=line,cable", "nw/tower:type=communication", "nw/man_made=mast,communications_tower",
                    "n/telecom=antenna"], check=True)
    subprocess.run(["osmium", "export", "--overwrite", "-f", "geojsonseq", "-a", "type,id", "-o", str(f_seq), str(f_pbf)],
                   check=True)
    tr = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)

    def proietta(g):
        return shapely.transform(g, lambda c: np.column_stack(tr.transform(c[:, 0], c[:, 1])))

    def kv(v: str) -> int:
        try:
            return max(int(float(x)) for x in str(v).replace(",", ";").split(";") if x.strip()) // 1000
        except ValueError:
            return 0

    linee, linee_geo, antenne = [], [], []
    with f_seq.open(encoding="utf-8") as fh:
        for riga in fh:
            riga = riga.strip().lstrip("\x1e")
            if not riga:
                continue
            f = json.loads(riga)
            pr, g = f.get("properties", {}), f.get("geometry", {})
            oid = f"{pr.get('@type', '')[:1]}{pr.get('@id', '')}"
            if pr.get("power") in ("line", "cable") and g.get("type") in ("LineString", "MultiLineString"):
                v = kv(pr.get("voltage", ""))
                if v < 100:
                    continue
                gg = shape(g)
                linee.append({"osm_id": oid, "tensione_kv": v, "gestore": pr.get("operator", ""),
                              "nome": pr.get("name", ""), "interrata": "si" if pr.get("power") == "cable" else "no"})
                linee_geo.append(gg)
            elif pr.get("power") not in ("line", "cable"):
                pt = punto(g)
                if pt:
                    antenne.append({"osm_id": oid, "lon": round(pt[0], 6), "lat": round(pt[1], 6),
                                    "tipo": pr.get("man_made") or pr.get("telecom") or "torre",
                                    "gestore": pr.get("operator", ""), "uso": pr.get("communication:mobile_phone") and "telefonia mobile" or pr.get("tower:type", "")})
    print(f"elettrodotti: {len(linee)} linee >=100 kV, antenne: {len(antenne)}", flush=True)
    # GeoJSON compresso delle linee (coordinate a 5 decimali)
    with open(out / "elettrodotti.geojson.gz", "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        fc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": a, "geometry": shapely.geometry.mapping(shapely.set_precision(g, 0.00001))}
            for a, g in zip(linee, linee_geo)]}
        gz.write(json.dumps(fc, ensure_ascii=False, separators=(",", ":")).encode())
    linee_p = [proietta(g) for g in linee_geo]
    albero_l = STRtree(linee_p) if linee_p else None
    albero_c = STRtree(geoms)
    conta_ant = defaultdict(int)
    for a in antenne:
        p = Point(a["lon"], a["lat"])
        a["codice_istat"] = ""
        for i in albero_c.query(p):
            if geoms[i].covers(p):
                a["codice_istat"] = info[i][0]
                conta_ant[info[i][0]] += 1
                break
    with (out / "antenne.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["osm_id", "lon", "lat", "tipo", "uso", "gestore", "codice_istat"])
        w.writeheader()
        w.writerows(antenne)
    with (out / "comuni.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["codice_istat", "comune", "km_linee_alta_tensione", "tensione_max_kv", "antenne"])
        for gc, (cod, nome, _) in zip(geoms, info):
            km, vmax = 0.0, 0
            if albero_l is not None:
                gp = proietta(gc)
                for i in albero_l.query(gp):
                    pezzo = linee_p[i].intersection(gp)
                    if not pezzo.is_empty:
                        km += pezzo.length / 1000
                        vmax = max(vmax, linee[i]["tensione_kv"])
            w.writerow([cod, nome, round(km, 2), vmax or "", conta_ant.get(cod, 0)])

if __name__ == "__main__":
    sys.exit(main())
