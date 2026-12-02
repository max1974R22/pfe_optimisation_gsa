# -*- coding: utf-8 -*-
r"""
Sensibilite de la descente a l'ORDRE des familles : les 5! = 120 ordres,
chacun avec exactement l'algorithme de `algorithmes.descente` (depart IPE200
partout, profondeur 10), toutes les evaluations passant par le meme cache GSA.

    venv\Scripts\python.exe "Etude poutre 10 sections\ordres_descente.py"

Sortie : resultats_q<charge>kN/ordres_descente.csv (un ordre par ligne, trie par
masse finale) et ordres_descente.png (masse finale de chaque ordre).
"""
from __future__ import annotations

import csv
import itertools
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import modele as mo  # noqa: E402
from algorithmes import descente  # noqa: E402
from evaluation import Evaluateur  # noqa: E402


def main() -> None:
    lignes = []
    with Evaluateur() as ev:
        for ordre in itertools.permutations(range(1, mo.N_FAMILLES + 1)):
            h = descente(ev, list(ordre), log=lambda *a, **k: None)
            fin = h[-1]
            lignes.append({"ordre": "".join(f"F{f}" for f in ordre),
                           "sections": fin["sections"], "masse_kg": round(fin["masse_kg"], 2),
                           "essais": fin["n"], "ok": fin["ok"]})
        print(f"{ev.n_gsa} nouvelles analyses GSA")
    lignes.sort(key=lambda l: l["masse_kg"])
    with open(mo.RESULTATS / "ordres_descente.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]), delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    opt = json.loads((mo.RESULTATS / "optimum.json").read_text(encoding="utf-8"))
    masses = [l["masse_kg"] for l in lignes]
    fig, ax = plt.subplots(figsize=(12, 5.5), dpi=120)
    coul = ["#d62728" if l["ordre"] == "F1F2F3F4F5" else "#1f77b4" for l in lignes]
    ax.bar(range(len(lignes)), masses, color=coul, width=0.85)
    ax.axhline(opt["optimum_masse_kg"], color="#00a0d0", ls="--",
               label=f"optimum global {opt['optimum_masse_kg']:.1f} kg")
    ax.axhline(mo.masse_kg(mo.ORIGINE), color="#888", ls=":", label="origine IPE200")
    i1 = next(i for i, l in enumerate(lignes) if l["ordre"] == "F1F2F3F4F5")
    ax.annotate(f"F1→F5 : {masses[i1]:.1f} kg", (i1, masses[i1]), xytext=(i1, masses[i1] + 12),
                arrowprops=dict(arrowstyle="->", color="#d62728"), color="#d62728", ha="center")
    ax.set_xticks(range(0, len(lignes), 5), [lignes[i]["ordre"] for i in range(0, len(lignes), 5)],
                  rotation=90, fontsize=7)
    ax.set_ylabel("masse finale de la descente (kg)")
    ax.set_title(f"Descente famille par famille : masse finale selon l'ordre des familles "
                 f"(120 ordres, q = {mo.CHARGE / 1e3:g} kN/m)")
    ax.set_ylim(0, mo.masse_kg(mo.ORIGINE) * 1.1)
    ax.legend()
    fig.tight_layout()
    fig.savefig(mo.RESULTATS / "ordres_descente.png")
    for l in lignes[:5] + lignes[-3:]:
        print(l)
    print(f"min {min(masses):.1f} kg, max {max(masses):.1f} kg, "
          f"{sum(1 for m in masses if abs(m - opt['optimum_masse_kg']) < 1e-6)} ordre(s) "
          "atteignent l'optimum")


if __name__ == "__main__":
    main()
