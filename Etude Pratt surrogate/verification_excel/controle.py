# -*- coding: utf-8 -*-
"""Relit le classeur RECALCULE par Excel et compare Excel <-> pipeline."""
import sys
from openpyxl import load_workbook
sys.stdout.reconfigure(encoding="utf-8")
chemin = sys.argv[1]
v = load_workbook(chemin, data_only=True)

def colonne(ws, titre_debut, ligne=5):
    for c in range(1, ws.max_column + 1):
        h = ws.cell(row=ligne, column=c).value
        if h and str(h).startswith(titre_debut):
            return c
    raise KeyError(titre_debut)

# ---- ELU synthèse
ws = v["ELU synthèse"]
ce, cs = colonne(ws, "Écart"), colonne(ws, "Statut")
ecarts = [ws.cell(row=r, column=ce).value for r in range(7, 38)]
print("ELU élément : max écart Excel-pipeline =", max(ecarts), "| statuts rejetés :", sum(1 for r in range(7, 38) if "REJET" in str(ws.cell(row=r, column=cs).value)))
print("ELU famille :")
for r in range(42, 52):
    print("  ", [ws.cell(row=r, column=c).value for c in range(1, 8)])
# ---- Stabilité
ws = v["Stabilité"]
ct, cp, ce_, cc, cpc = (colonne(ws, t) for t in ("Taux de stabilité", "Taux — pipeline", "Écart", "Cas gouvernant", "Cas — pipeline"))
pairs = [(ws.cell(row=r, column=ct).value, ws.cell(row=r, column=cp).value, ws.cell(row=r, column=ce_).value,
          ws.cell(row=r, column=cc).value, ws.cell(row=r, column=cpc).value) for r in range(7, 122)]
num = [p for p in pairs if isinstance(p[2], (int, float))]
print("Stabilité : cas numériques", len(num), "max écart", max(p[2] for p in num), "| cas ≠ pipeline :", sum(1 for p in num if p[3] != p[4]), "| refusés :", len(pairs) - len(num))
print("   cas Excel/pipeline exemples :", [(p[3], p[4]) for p in num[:3]])
print("Stabilité famille :")
for r in range(126, 132):
    print("  ", [ws.cell(row=r, column=c).value for c in range(1, 8)])
# ---- ELS
ws = v["ELS"]
for r in range(1, ws.max_row + 1):
    a, e = ws.cell(row=r, column=1).value, ws.cell(row=r, column=5).value
    if a and e is not None and r > 20:
        print("ELS", r, a, "->", e)
# ---- Sections
ws = v["Sections"]
cA = colonne(ws, "A GSA / A cat.")
print("Sections rapports GSA/catalogue :", [round(ws.cell(row=7, column=c).value, 4) for c in range(cA, cA + 4)])
# ---- Coût
ws = v["Coût"]
for r in range(4, ws.max_row + 1):
    row = [ws.cell(row=r, column=c).value for c in range(1, 14)]
    if any(x is not None for x in row):
        print("COUT", r, [x if not isinstance(x, float) else round(x, 5) for x in row])
