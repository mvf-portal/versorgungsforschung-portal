#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Das Gedaechtnis des Zulassungsradars.

Peter am 18.12.2026: "Bau 1 und 2 und gleich das Archiv fuer das radar
dazu."

`zulassungen.json` fuehrt nur `FENSTER_TAGE`, derzeit 180. Das ist fuer
die Anzeige richtig, denn eine Rubrik, die meistens leer ist, liest
niemand. Fuer jede Messung ueber die Zeit ist es toedlich: Was aus dem
Fenster faellt, ist weg, und niemand kann spaeter nachrechnen, wie lange
es von der Empfehlung bis zur Nutzenbewertung dauerte.

Dieses Modul schreibt jeden gesehenen Eintrag fort. Es laeuft am Ende
von `zulassungen.py` mit, in einem eigenen try, damit ein Fehler hier
den Radar nicht mitnimmt. Es loescht nie.

Gegenstueck im AMNOG-Radar: `amnog-radar/am_vorschau.py` liest das
Archiv und rechnet daraus die Vorschau auf anstehende Nutzenbewertungen.

Aufruf von Hand:
    py scripts/zulassungen_archiv.py
    py scripts/zulassungen_archiv.py --bericht
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import pathlib

HIER = pathlib.Path(__file__).resolve().parent.parent
QUELLE = HIER / "zulassungen.json"
ZIEL = HIER / "zulassungen-archiv.json"


def schluessel(e: dict) -> str:
    """Was einen Eintrag ausmacht.

    Die EMA-Nummer ist stabil, der Name nicht: Ein Mittel wird umbenannt,
    und ein Generikum traegt den Wirkstoff plus Firma. Wo keine Nummer
    steht, etwa bei DiGA und FDA, muss der Name herhalten.
    """
    kennung = e.get("nummer") or e.get("name") or ""
    return f"{e.get('stufe', '')}|{kennung.strip().lower()}"


def laden() -> dict:
    if not ZIEL.exists():
        return {"eintraege": []}
    return json.loads(ZIEL.read_text(encoding="utf-8"))


def fortschreiben(radar: dict, archiv: dict, heute: str) -> tuple[dict, int, int]:
    """Traegt die Eintraege des Radars ins Archiv ein.

    Ein Eintrag, der schon da ist, bekommt nur ein neues
    `zuletzt_gesehen`. Seine uebrigen Felder werden aktualisiert, denn
    ein Mittel wandert von der Stufe Antrag ueber Gutachten zur
    Zulassung, und dabei kommen Daten hinzu. `zuerst_gesehen` bleibt.
    """
    alt = {schluessel(e): e for e in archiv.get("eintraege", [])}
    neu = 0
    geaendert = 0
    for e in radar.get("eintraege", []):
        s = schluessel(e)
        if s in alt:
            a = alt[s]
            zuerst = a.get("zuerst_gesehen", heute)
            vorher = {k: v for k, v in a.items()
                      if k not in ("zuerst_gesehen", "zuletzt_gesehen")}
            a.update(e)
            a["zuerst_gesehen"] = zuerst
            a["zuletzt_gesehen"] = heute
            nachher = {k: v for k, v in a.items()
                       if k not in ("zuerst_gesehen", "zuletzt_gesehen")}
            if vorher != nachher:
                geaendert += 1
        else:
            e = dict(e)
            e["zuerst_gesehen"] = heute
            e["zuletzt_gesehen"] = heute
            alt[s] = e
            neu += 1

    eintraege = sorted(
        alt.values(),
        key=lambda x: (x.get("datum") or "", x.get("name") or ""),
        reverse=True)

    nach_stufe = collections.Counter(e.get("stufe", "") for e in eintraege)
    jahre = collections.Counter((e.get("datum") or "")[:4] for e in eintraege)

    return {
        "stand": heute,
        "quelle": "Zulassungsradar des Versorgungsforschungs-Hubs, "
                  "fortgeschrieben seit dem 18.12.2026",
        "hinweis": "zulassungen.json fuehrt nur die letzten 180 Tage. "
                   "Diese Datei haelt jeden je gesehenen Eintrag fest. "
                   "Es wird nie geloescht.",
        "zahlen": {
            "eintraege": len(eintraege),
            "neu_in_diesem_lauf": neu,
            "geaendert_in_diesem_lauf": geaendert,
            "nach_stufe": dict(nach_stufe.most_common()),
            "nach_jahr": dict(sorted(jahre.items(), reverse=True)),
        },
        "eintraege": eintraege,
    }, neu, geaendert


def schreiben(radar: dict | None = None, heute: str | None = None) -> dict:
    """Wird aus zulassungen.py gerufen, nach dem Schreiben des Radars."""
    if radar is None:
        if not QUELLE.exists():
            raise SystemExit(f"{QUELLE.name} fehlt.")
        radar = json.loads(QUELLE.read_text(encoding="utf-8"))
    heute = heute or datetime.date.today().strftime("%d.%m.%Y")
    d, neu, geaendert = fortschreiben(radar, laden(), heute)
    ZIEL.write_text(json.dumps(d, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return d


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--bericht", action="store_true",
                   help="nur zeigen, was im Archiv steht")
    a = p.parse_args()

    if a.bericht:
        d = laden()
        if not d.get("eintraege"):
            print("Archiv ist leer.")
            return 0
        z = d.get("zahlen", {})
        print(f"Stand {d.get('stand')}, {z.get('eintraege')} Eintraege")
        for k, n in (z.get("nach_stufe") or {}).items():
            print(f"  {k:18} {n:5}")
        print("\nNach Jahr")
        for j, n in list((z.get("nach_jahr") or {}).items())[:12]:
            print(f"  {j or 'ohne':6} {n:5}")
        return 0

    d = schreiben()
    z = d["zahlen"]
    print(f"{ZIEL.name}: {z['eintraege']} Eintraege, "
          f"{z['neu_in_diesem_lauf']} neu, "
          f"{z['geaendert_in_diesem_lauf']} geaendert.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
