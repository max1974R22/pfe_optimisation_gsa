# -*- coding: utf-8 -*-
"""Recalcule un classeur avec EXCEL (COM, via xlwings) et le sauvegarde en place,
pour que les valeurs calculees soient en cache (apercus, pandas, relecteurs).
Rend aussi un contrôle : nombre de formules et cellules en erreur.

    python recalculer.py verification_IPE600.xlsx
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import xlwings as xw
from openpyxl import load_workbook


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    chemin = Path(sys.argv[1]).resolve()
    app = xw.App(visible=False, add_book=False)
    app.display_alerts = False
    try:
        wb = app.books.open(str(chemin))
        app.api.CalculateFull()
        # SaveCopyAs : fonctionne meme si Excel ouvre le fichier en lecture
        # seule (dossier synchronise par OneDrive) ; on recopie ensuite.
        tmp = Path(tempfile.mkdtemp()) / chemin.name
        wb.api.SaveCopyAs(str(tmp))
        wb.close()
        shutil.copyfile(tmp, chemin)
    finally:
        app.quit()
    # controle : formules / erreurs
    f = load_workbook(chemin)
    v = load_workbook(chemin, data_only=True)
    nb_f, erreurs, vides = 0, [], 0
    for ws in f.worksheets:
        wv = v[ws.title]
        for ligne in ws.iter_rows():
            for c in ligne:
                if isinstance(c.value, str) and c.value.startswith("="):
                    nb_f += 1
                    val = wv[c.coordinate].value
                    if val is None:
                        vides += 1
                    elif isinstance(val, str) and val.startswith("#"):
                        erreurs.append((ws.title, c.coordinate, val, c.value[:80]))
    print(f"{nb_f} formules, {len(erreurs)} erreurs, {vides} vides")
    for e in erreurs[:25]:
        print("  ", e)


if __name__ == "__main__":
    main()
