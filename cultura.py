"""Luoghi della cultura del Ministero della Cultura (MiC): musei, gallerie e raccolte, aree e parchi
archeologici, monumenti, ville e palazzi storici, castelli e architetture fortificate, chiese, parchi
e giardini storici, archivi e biblioteche statali, con indirizzo, coordinate e contatti.

Fonte: MiC, banca dati DBUnico 2.0 "Luoghi della cultura" (statali e non statali), pubblicata come
Linked Open Data sull'endpoint SPARQL di dati.beniculturali.it (grafo mibact/luoghi), licenza CC BY 4.0.

Il comune (codice Istat) si assegna dal comune e dalla provincia dell'indirizzo; quando il comune
dell'indirizzo non esiste più (fusioni) o non si riconosce, dalle coordinate con i confini Istat.
Se le coordinate cadono in un altro comune lo dice la colonna `nota` (coordinate della fonte da verificare).

Uscite:
  dati/cultura/luoghi_cultura.csv   un luogo per riga
  dati/cultura/comuni.csv           numero di luoghi per comune e tipo
  dati/cultura/stato.json           data, numero di luoghi, impronta
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
import time
import unicodedata
from collections import Counter
import os
from datetime import date
from pathlib import Path

from aggiorna_osm import S, carica_comuni

SPARQL = "https://dati.beniculturali.it/sparql"
GRAFO = "http://dati.beniculturali.it/mibact/luoghi"
OUT = Path("dati") / "cultura"
STATO = OUT / "stato.json"
COMUNI_ISTAT = "https://raw.githubusercontent.com/addisfederico-web/istat-portale/main/dati/comuni/comuni_italiani.csv"
BLOCCO = 1000
GIORNI_TRA_AGGIORNAMENTI = 7  # si controlla ogni giorno, ma si scarica al massimo una volta a settimana
GIORNI_MASSIMI_SENZA_FONTE = 21  # oltre, una fonte che non risponde diventa un errore da guardare

QUERY = """
PREFIX cis: <http://dati.beniculturali.it/cis/>
PREFIX clv: <https://w3id.org/italia/onto/CLV/>
PREFIX sm: <https://w3id.org/italia/onto/SM/>
PREFIX l0: <https://w3id.org/italia/onto/l0/>
PREFIX dc: <http://purl.org/dc/elements/1.1/>
PREFIX geo: <http://www.w3.org/2003/01/geo/wgs84_pos#>
SELECT ?s (SAMPLE(?id_) AS ?id) (SAMPLE(?nome_) AS ?nome) (SAMPLE(?tipo_) AS ?tipo)
       (SAMPLE(?ind_) AS ?indirizzo) (SAMPLE(?cap_) AS ?cap) (SAMPLE(?citta_) AS ?citta)
       (SAMPLE(?prov_) AS ?provincia) (SAMPLE(?reg_) AS ?regione) (SAMPLE(?lat_) AS ?lat) (SAMPLE(?lon_) AS ?lon)
       (SAMPLE(?web_) AS ?sito) (SAMPLE(?tel_) AS ?telefono) (SAMPLE(?mail_) AS ?email)
FROM <%s>
WHERE {
  ?s a cis:CulturalInstituteOrSite ; cis:institutionalCISName ?nome_ .
  OPTIONAL { ?s l0:identifier ?id_ }
  OPTIONAL { ?s dc:type ?tipo_ }
  OPTIONAL { ?s geo:lat ?lat_ ; geo:long ?lon_ }
  OPTIONAL { ?s cis:hasSite/cis:siteAddress ?a .
             OPTIONAL { ?a clv:fullAddress ?ind_ } OPTIONAL { ?a clv:postCode ?cap_ }
             OPTIONAL { ?a clv:hasCity ?citta_ } OPTIONAL { ?a clv:hasProvince ?prov_ }
             OPTIONAL { ?a clv:hasRegion ?reg_ } }
  OPTIONAL { ?s sm:hasOnlineContactPoint/sm:hasWebSite ?w . ?w ?pw ?web_ FILTER(isLiteral(?web_) && REGEX(STR(?web_), "^(https?://|www\\\\.)", "i")) }
  OPTIONAL { ?s sm:hasOnlineContactPoint/sm:hasTelephone ?t . ?t ?pt ?tel_ FILTER(isLiteral(?tel_) && REGEX(STR(?tel_), "[0-9]{5}")) }
  OPTIONAL { ?s sm:hasOnlineContactPoint/sm:hasEmail ?e . ?e ?pe ?mail_ FILTER(isLiteral(?mail_) && CONTAINS(STR(?mail_), "@")) }
}
GROUP BY ?s ORDER BY ?s LIMIT %d OFFSET %d
"""


def interroga(q: str) -> list[dict]:
    for i in range(6):  # l'endpoint risponde a volte 502 per qualche minuto
        try:
            r = S.get(SPARQL, params={"query": q}, headers={"Accept": "text/csv"}, timeout=600)
            if r.status_code == 200:
                r.encoding = "utf-8"
                return list(csv.DictReader(io.StringIO(r.text)))
            print(f"  HTTP {r.status_code}: {r.text[:200]}")
        except Exception as e:  # rete instabile: riprova
            print(f"  errore {str(e)[:150]}")
        time.sleep(60 * (i + 1))
    raise RuntimeError("endpoint SPARQL non raggiungibile")


def coda_uri(u: str) -> str:
    """http://.../City/Reggio_nell%27Emilia -> Reggio nell'Emilia"""
    from urllib.parse import unquote
    return unquote(u.rsplit("/", 1)[-1]).replace("_", " ").strip() if u.startswith("http") else u.strip()


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", t)


def numero(v: str) -> float | None:
    try:
        x = float(v.replace(",", "."))
    except (ValueError, AttributeError):
        return None
    return x


def comuni_per_nome() -> dict:
    """nome normalizzato -> lista di (codice_istat, comune, provincia normalizzata, codice regione, regione normalizzata).
    Elenco dei comuni Istat già normalizzato in istat-portale."""
    r = S.get(COMUNI_ISTAT, timeout=300)
    r.raise_for_status()
    idx: dict[str, list] = {}
    for x in csv.DictReader(io.StringIO(r.content.decode("utf-8"))):
        voce = (x["codice_istat"], x["comune"], norm(x["provincia"]), x["codice_regione"], norm(x["regione"]))
        for n in {x["comune_completo"], x["comune"], x["comune_altra_lingua"]}:
            for parte in n.split("/") + [n]:
                if parte.strip():
                    idx.setdefault(norm(parte), [])
                    if voce not in idx[norm(parte)]:
                        idx[norm(parte)].append(voce)
    return idx


def giorni_da(stato: dict, chiave: str) -> int | None:
    try:
        return (date.today() - date.fromisoformat(stato[chiave])).days
    except (KeyError, ValueError, TypeError):
        return None


def main() -> int:
    stato = json.loads(STATO.read_text(encoding="utf-8")) if STATO.exists() else {}
    # "controllato": ultima lettura riuscita della fonte (anche senza cambiamenti); prima esisteva solo "aggiornato"
    ultimo = giorni_da(stato, "controllato")
    if ultimo is None:
        ultimo = giorni_da(stato, "aggiornato")
    if ultimo is not None and ultimo < GIORNI_TRA_AGGIORNAMENTI and os.environ.get("FORZA") != "1":
        print(f"luoghi della cultura: controllati {ultimo} giorni fa, prossimo controllo tra "
              f"{GIORNI_TRA_AGGIORNAMENTI - ultimo} giorni")
        return 0
    righe: list[dict] = []
    offset = 0
    try:
        while True:
            blocco = interroga(QUERY % (GRAFO, BLOCCO, offset))
            righe += blocco
            print(f"  {len(righe)} luoghi letti", flush=True)
            if len(blocco) < BLOCCO:
                break
            offset += BLOCCO
    except RuntimeError as e:
        # server del MiC giù (502): i dati restano quelli attuali e si riprova al run di domani
        if ultimo is not None and ultimo <= GIORNI_MASSIMI_SENZA_FONTE:
            print(f"::warning::{e}: dati invariati, si riprova domani (ultima lettura riuscita {ultimo} giorni fa)")
            return 0
        print(f"::error::{e} da oltre {GIORNI_MASSIMI_SENZA_FONTE} giorni")
        return 1
    if len(righe) < 1000:
        print(f"solo {len(righe)} luoghi: risposta incompleta, non sovrascrivo")
        return 1
    albero, geoms, info = carica_comuni()
    from shapely.geometry import Point
    per_nome = comuni_per_nome()

    def comune_da_punto(lon, lat):
        """Comune che contiene il punto, con il codice dell'elenco Istat dei comuni (i confini possono
        usare codici diversi, es. le nuove province sarde)."""
        p = Point(lon, lat)
        for i in albero.query(p):
            if geoms[i].covers(p):
                cod, nome = info[i][:2]
                cand = {c[0] for c in per_nome.get(norm(nome), []) if c[3] == info[i][2]}
                return (cand.pop(), nome) if len(cand) == 1 else (cod, nome)
        return None

    def comune_da_nome(citta, prov, reg):
        cand = per_nome.get(norm(citta), [])
        if len(cand) > 1 and reg:
            cand = [c for c in cand if norm(reg).startswith(c[4][:6])] or cand
        if len(cand) > 1 and prov:
            cand = [c for c in cand if c[2] == norm(prov) or norm(prov).startswith(c[2]) or c[2].startswith(norm(prov))] or cand
        return cand[0][:2] if len(cand) == 1 else None

    out, conteggi = [], Counter()
    metodo = Counter()
    for r in righe:
        citta, prov, reg = coda_uri(r["citta"]), coda_uri(r["provincia"]), coda_uri(r["regione"])
        lat, lon = numero(r["lat"]), numero(r["lon"])
        if lat is not None and lon is not None and not (35 <= lat <= 48 and 6 <= lon <= 19) and (35 <= lon <= 48 and 6 <= lat <= 19):
            lat, lon = lon, lat  # coordinate invertite nella fonte
        if lat is None or lon is None or not (35 <= lat <= 48 and 6 <= lon <= 19):
            lat = lon = None
        # il comune dell'indirizzo è più affidabile delle coordinate (spesso approssimate):
        # le coordinate servono per i comuni non più esistenti (fusioni) o non riconosciuti
        com_nome = comune_da_nome(citta, prov, reg)
        com_punto = comune_da_punto(lon, lat) if lat is not None else None
        nota = ""
        if com_nome:
            com = com_nome
            metodo["indirizzo"] += 1
            if com_punto and norm(com_punto[1]) != norm(com_nome[1]):  # i codici dei confini possono differire (es. nuove province sarde)
                nota = f"coordinate nel comune di {com_punto[1]}"
        elif com_punto:
            com = com_punto
            metodo["coordinate"] += 1
            nota = "comune dell'indirizzo non trovato tra quelli attuali, assegnato dalle coordinate"
        else:
            com = None
            metodo["non assegnato"] += 1
        cod, nome_com = com if com else ("", "")
        tipo = r["tipo"].strip()
        out.append([r["id"].strip(), r["nome"].strip(), tipo, r["indirizzo"].strip(), r["cap"].strip(),
                    citta, prov, reg, cod, nome_com,
                    f"{lat:.6f}" if lat is not None else "", f"{lon:.6f}" if lon is not None else "",
                    r["sito"].strip(), r["telefono"].strip(), re.sub(r"^mailto:", "", r["email"].strip(), flags=re.I),
                    nota, r["s"]])
        if cod:
            conteggi[(cod, nome_com, tipo)] += 1
    out.sort(key=lambda x: (x[8], x[1]))
    impronta = hashlib.sha256(repr(out).encode()).hexdigest()
    print(f"comune assegnato: {dict(metodo)}")
    if stato.get("sha256") == impronta:
        stato["controllato"] = str(date.today())
        STATO.write_text(json.dumps(stato, indent=1, ensure_ascii=False), encoding="utf-8")
        print("luoghi della cultura: invariati")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "luoghi_cultura.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id_mic", "nome", "tipo", "indirizzo", "cap", "comune_fonte", "provincia_fonte", "regione_fonte",
                    "codice_istat", "comune", "lat", "lon", "sito", "telefono", "email", "nota", "uri"])
        w.writerows(out)
    with (OUT / "comuni.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["codice_istat", "comune", "tipo", "numero"])
        w.writerows(sorted([*k, v] for k, v in conteggi.items()))
    STATO.write_text(json.dumps({"luoghi": len(out), "comune_assegnato": dict(metodo), "sha256": impronta,
                                 "fonte": f"{SPARQL} grafo {GRAFO}", "aggiornato": str(date.today()),
                                 "controllato": str(date.today())},
                                indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"luoghi della cultura: {len(out)}, tipi: {Counter(x[2] for x in out).most_common()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
