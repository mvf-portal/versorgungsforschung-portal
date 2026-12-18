# -*- coding: utf-8 -*-
"""Der Verfahrensstand aus dem AMNOG-Radar, fuer das Zulassungsradar.

Peter am 18.12.2026: "waere wenn hat sinnvoll das zulassungs und das
amnogradar zusammenzufuehren. Im Endeffekt ist zulassung die Vorstufe
zu amnog". Und: "Dann verknuepfung der beiden radare vorbereiten.
Einschalten sobald amnog radar online ist".

Warum das zusammengehoert, gemessen am 18.12.2026 mit
amnog-radar/messungen/kette_zulassung_verfahren.py:

  98 Prozent der 1.413 G-BA-Verfahren haben eine EU-Zulassung in der
  EMA-Tabelle. Zwischen Zulassung und Verfahrensbeginn liegen im
  Median 54 Tage, 77 Prozent beginnen binnen 180 Tagen. Das Fenster
  der Zulassungsrubrik deckt also genau den Zeitraum ab, in dem das
  Verfahren anlaeuft. Die beiden Radare folgen nicht nacheinander,
  sie ueberlappen.

**Das Modul schaltet sich selbst ein.** Es holt die Datei von
amnog.m-vf.de. Solange die Subdomain nicht steht, scheitert der Abruf
und `holen()` gibt None zurueck, ohne den Lauf zu gefaehrden. Nach dem
Livegang traegt die Datei zusaetzlich ein Feld `aktiv`; erst wenn das
true ist, zeigt die Seite etwas an. Zwei Schalter also, und der
zweite liegt beim AMNOG-Radar: Wer dort eine Fassung ohne --aktiv
schreibt, haelt die Verknuepfung zurueck, auch wenn die Seite steht.

**Dieses Modul rechnet nicht und wertet nicht.** Das Ergebnis eines
Verfahrens steht so im Beschluss des G-BA, mit dessen Worten. Die
Rangfolge, nach der das staerkste Ergebnis eines Verfahrens gewaehlt
wird, ist die des G-BA, nicht unsere.
"""
import json
import re
import urllib.error
import urllib.request

QUELLE = "https://amnog.m-vf.de/verfahrensstand.json"
ZEITGRENZE = 20
# Unter vier Zeichen trifft ein Handelsname zu viel: "Alli" fiele mit
# "Allinor" zusammen. Dieselbe Grenze wie im Export.
MINDESTENS = 4


def holen(warnungen: list[str]) -> dict | None:
    """Die Datei holen. Gibt None zurueck, wenn sie fehlt oder ruht.

    Ein Fehlschlag ist der Normalfall, solange amnog.m-vf.de nicht
    steht, und **keine Warnung wert**: Eine Warnung, die jeden Tag
    erscheint und nichts bedeutet, bringt die Redaktion dazu, auch die
    echten wegzuwischen.
    """
    try:
        with urllib.request.urlopen(QUELLE, timeout=ZEITGRENZE) as a:
            daten = json.loads(a.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None

    if not isinstance(daten, dict) or not daten.get("aktiv"):
        return None
    if not isinstance(daten.get("index"), dict):
        warnungen.append(
            "verfahrensstand.json ohne Index - Verknuepfung ausgelassen")
        return None
    return daten


def schluessel(name: str) -> str:
    """'Alli (previously Orlistat GSK)' wird zu 'alli'."""
    n = (name or "").split("(")[0].strip().lower().replace("®", "")
    return re.sub(r"\s+", " ", n)


def zu(name: str, daten: dict | None) -> dict | None:
    """Der Stand zu einem Handelsnamen, oder None.

    Mehrere Verfahren zu einem Namen sind der Normalfall: Erstbewertung,
    dann neue Anwendungsgebiete. Geliefert wird das neueste, denn das
    ist der Stand, und dazu die Zahl der uebrigen.
    """
    if not daten:
        return None
    n = schluessel(name)
    if len(n) < MINDESTENS:
        return None

    index = daten["index"]
    ids = index.get(n)
    if not ids:
        # Teiltreffer: Der G-BA fuehrt manchmal "Mounjaro 2,5 mg", die
        # EMA nur "Mounjaro". Erst nach dem genauen Treffer pruefen,
        # sonst gewinnt ein zufaelliger Teilstring.
        for k, v in index.items():
            if n in k or k in n:
                ids = v
                break
    if not ids:
        return None

    alle = daten.get("verfahren") or {}
    v = alle.get(str(ids[0]))
    if not v:
        return None

    return {
        "verfahren_id": v.get("verfahren_id"),
        "beginn": v.get("beginn") or "",
        "anlass": v.get("anlass") or "",
        "ergebnis": v.get("ergebnis") or "",
        "weitere": max(0, len(ids) - 1),
        "url": f"{daten.get('basis', '').rstrip('/')}"
               f"/verfahren/{v.get('verfahren_id')}.html",
    }


def anreichern(eintraege: list[dict], warnungen: list[str]) -> dict:
    """Jedem Eintrag seinen Verfahrensstand geben, wenn es einen gibt.

    Aendert die Eintraege an Ort und Stelle und gibt Zahlen zurueck.
    Ohne Datei bleibt jeder Eintrag unveraendert und ohne das Feld.
    """
    daten = holen(warnungen)
    if not daten:
        return {"verfahren_quelle": "ruht", "verfahren_zugeordnet": 0}

    treffer = 0
    for e in eintraege:
        stand = zu(e.get("name") or "", daten)
        if stand:
            e["verfahren"] = stand
            treffer += 1

    return {
        "verfahren_quelle": daten.get("stand") or "unbekannt",
        "verfahren_zugeordnet": treffer,
        "verfahren_bestand": (daten.get("zahlen") or {}).get("verfahren", 0),
    }
