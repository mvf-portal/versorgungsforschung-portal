# -*- coding: utf-8 -*-
"""Was ein Lauf des Ausschreibungsradars kostet. Gerechnet, nicht geschaetzt.

    py scripts/radar_kosten.py            messen und rechnen
    py scripts/radar_kosten.py --preise   nur die hinterlegten Preise zeigen

WARUM
-----
Peter am 22.12.2026, auf die Frage, ob der Radar mit zwei neuen Gebieten
laufen soll: "Erst Kosten nennen". Und die Hausregel dahinter: Wenn Kosten
entstehen, wird vorher gefragt, und die Zahl wird gerechnet, nicht
eingetippt.

WIE GEMESSEN WIRD
-----------------
Die Eingabe wird nicht geschaetzt, sondern mit `client.messages.count_tokens`
gezaehlt. Dieser Aufruf ist unentgeltlich: Er zaehlt nur, das Modell denkt
nicht. Gemessen wird genau der Prompt, den `waehlen()` baut, mit derselben
Kandidatenliste desselben Tages.

⚠ DIE AUSGABE LAESST SICH NICHT ZAEHLEN, SONDERN NUR SCHAETZEN. Was das
Modell schreibt, steht erst fest, wenn es geschrieben hat, und der
Denkschritt bei effort "medium" ist der teuerste Teil. Die Schaetzung unten
ist deshalb als Spanne angegeben und als Schaetzung gekennzeichnet.

⚠ DER CACHE IST DER GANZE WITZ DIESES LAUFS. Die Kandidatenliste steht vor
der kurzen Regel und traegt cache_control. Sie wird einmal geschrieben und
danach je Gebiet nur gelesen, und Lesen kostet einen Bruchteil. Ein Gebiet
mehr kostet deshalb NICHT eine volle Eingabe, sondern einen Cache-Treffer
plus den kurzen eigenen Teil. Wer das uebersieht, rechnet das Vielfache.
"""
from __future__ import annotations

import os
import pathlib
import sys

HIER = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))

# Preise in USD je Million Token. Stand 22.12.2026, aus der Preisseite von
# Anthropic. ⚠ Wer sie aendert, schreibt den Stand dazu.
# ⚠ NACHGESCHLAGEN, NICHT ERINNERT. Die erste Fassung dieser Datei trug
# 3,00 / 3,75 / 0,30 / 15,00 - die Preise der 4er-Reihe. Fuer Sonnet 5 sind
# sie niedriger, und die Rechnung lag damit um zwei Drittel zu hoch.
# Quelle: https://platform.claude.com/docs/en/about-claude/pricing,
# Zeile "Claude Sonnet 5", gelesen am 22.12.2026.
PREISE = {
    "claude-sonnet-5": {
        "eingabe": 2.00,
        "cache_schreiben": 2.50,     # 5-Minuten-Cache, 1h waere 4,00
        "cache_lesen": 0.20,         # bei 5.5 und 5.6 nur 0,10
        "ausgabe": 10.00,
    },
}

# Was ein Gebiet an Ausgabe braucht, geschaetzt: Denkschritt plus JSON mit
# bis zu acht Nummern und Belegen. Spanne, nicht Punkt.
AUSGABE_MIN = 600
AUSGABE_MAX = 2500

LAEUFE_JE_WOCHE = 2          # LAUFTAGE in ausschreibungen.py


def preise_zeigen() -> int:
    p = PREISE["claude-sonnet-5"]
    print("Preise claude-sonnet-5, USD je Million Token (Stand 22.12.2026)")
    for k, v in p.items():
        print("   %-16s %6.2f" % (k, v))
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--preise" in sys.argv:
        return preise_zeigen()

    import anthropic
    import ausschreibungen as A
    from radar_themen import THEMEN

    schluessel = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not schluessel:
        raise SystemExit("ANTHROPIC_API_KEY ist nicht gesetzt.")
    client = anthropic.Anthropic(api_key=schluessel)

    import datetime as dt
    heute = dt.date.today()
    stoerungen: list[str] = []
    geholt = {}
    for name, holen in (("Innovationsfonds", A.aus_innovationsfonds),
                        ("Bund", A.aus_bund),
                        ("grants.gov", A.aus_grants_gov),
                        ("DFG", A.aus_dfg)):
        geholt[name] = holen(heute, stoerungen)
    deutsch = A.entdoppeln(geholt["Innovationsfonds"] + geholt["Bund"]
                           + geholt["DFG"])
    rest = max(0, A.POOL_MAX - len(deutsch))
    usa = sorted(geholt["grants.gov"], key=lambda k: k["frist"])[:rest]
    kandidaten = A.entdoppeln(deutsch + usa)
    kandidaten.sort(key=lambda k: k["frist"])
    liste = A.liste_bauen(kandidaten)
    print("Pool: %d Kandidaten, Liste %d Zeichen"
          % (len(kandidaten), len(liste)))

    # Die Liste allein, also der Teil, der EINMAL geschrieben und danach je
    # Gebiet nur gelesen wird.
    n_liste = client.messages.count_tokens(
        model=A.MODELL,
        system=A.SYSTEM,
        messages=[{"role": "user",
                   "content": [{"type": "text", "text": liste}]}],
    ).input_tokens

    # Ein ganzes Gebiet: Liste plus der eigene Teil. Gemessen am laengsten
    # und am kuerzesten Auftrag, damit die Spanne stimmt.
    gemessen = []
    for thema in THEMEN:
        auftrag = thema["regel"]
        n = client.messages.count_tokens(
            model=A.MODELL,
            system=A.SYSTEM,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": liste},
                {"type": "text", "text": auftrag}]}],
        ).input_tokens
        gemessen.append((n - n_liste, thema["slug"]))
    gemessen.sort()
    eigen_min, eigen_max = gemessen[0], gemessen[-1]
    eigen_schnitt = sum(n for n, _ in gemessen) / len(gemessen)

    print("Liste (einmal geschrieben, dann gelesen): %s Token" % f"{n_liste:,}"
          .replace(",", "."))
    print("Eigener Teil je Gebiet: %d bis %d Token, Schnitt %.0f"
          % (eigen_min[0], eigen_max[0], eigen_schnitt))
    print("   kuerzester: %s   laengster: %s" % (eigen_min[1], eigen_max[1]))

    p = PREISE[A.MODELL]
    g = len(THEMEN)

    def lauf(gebiete: int) -> tuple[float, float]:
        """Kosten eines Laufs mit so vielen Gebieten, USD, min bis max."""
        # Einmal schreiben, danach je Gebiet einmal lesen.
        schreiben = n_liste * p["cache_schreiben"] / 1e6
        lesen = gebiete * n_liste * p["cache_lesen"] / 1e6
        eigen = gebiete * eigen_schnitt * p["eingabe"] / 1e6
        aus_min = gebiete * AUSGABE_MIN * p["ausgabe"] / 1e6
        aus_max = gebiete * AUSGABE_MAX * p["ausgabe"] / 1e6
        return (schreiben + lesen + eigen + aus_min,
                schreiben + lesen + eigen + aus_max)

    print()
    print("Ein Lauf, %d Gebiete:   %.3f bis %.3f USD" % ((g,) + lauf(g)))
    print("Ein Lauf, %d Gebiete:   %.3f bis %.3f USD   (vor dem 22.12.)"
          % ((g - 2,) + lauf(g - 2)))
    d_min = lauf(g)[0] - lauf(g - 2)[0]
    d_max = lauf(g)[1] - lauf(g - 2)[1]
    print("Unterschied durch die zwei neuen Gebiete: %.3f bis %.3f USD je Lauf"
          % (d_min, d_max))
    print()
    print("Hochgerechnet bei %d Laeufen je Woche:" % LAEUFE_JE_WOCHE)
    for was, (a, b) in (("bisher", lauf(g - 2)), ("kuenftig", lauf(g))):
        print("   %-9s %6.2f bis %6.2f USD im Monat, %6.2f bis %6.2f im Jahr"
              % (was, a * LAEUFE_JE_WOCHE * 52 / 12,
                 b * LAEUFE_JE_WOCHE * 52 / 12,
                 a * LAEUFE_JE_WOCHE * 52, b * LAEUFE_JE_WOCHE * 52))
    print()
    print("⚠ Die Eingabe ist gezaehlt, die Ausgabe geschaetzt (%d bis %d "
          "Token je Gebiet)." % (AUSGABE_MIN, AUSGABE_MAX))
    print("   Der Denkschritt steckt in der Ausgabe und ist der teuerste "
          "Teil.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
