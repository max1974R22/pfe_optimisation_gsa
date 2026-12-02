# -*- coding: utf-8 -*-
"""
Optimum GLOBAL exact (configuration admissible la plus legere) et regard sur
l'espace COMPLET a 5 dimensions — reference pour juger les algorithmes.

24^5 = 7 962 624 configurations : trop pour GSA (~0,07 s l'une = 6 jours).
Methode en deux temps, sans jamais conclure sur autre chose que GSA :

  1. PRE-FILTRE : un solveur poutre Python (elements de Timoshenko, exactement
     le modele mecanique de GSA : flexion + deformation d'effort tranchant,
     aire de cisaillement = Kzz x A lue dans GSA pour chaque section ; von
     Mises = sqrt(sigma^2 + 3 tau^2), sigma = M / Zy, tau = V / (h tw)) evalue
     les 8 millions de configurations en quelques dizaines de secondes. Il
     est RECALE sur toutes les evaluations GSA du cache (erreur max affichee)
     et on garde, par securite, toute configuration dont les taux « Python »
     sont <= 1 + marge (marge = 3 x l'erreur max constatee, et au moins 1 %).
  2. CONFIRMATION GSA : ces candidats sont evalues dans GSA (via
     `evaluation.Evaluateur`, donc dans le MEME cache que tout le reste), par
     masse croissante ; le premier admissible selon GSA est l'optimum, a
     condition que toutes les configurations de meme masse aient aussi ete
     verifiees (elles le sont).

Le solveur Python sert aussi a regarder l'espace 5D entier (et non plus
seulement des coupes) : nombre d'admissibles, connexite 5D (voisinage = une
famille qui bouge d'un cran). Ces chiffres 5D sont ceux du solveur Python
(signale comme tel dans `optimum.txt`).

MINIMUM DE LA FONCTION COUT : il n'est PAS forcement admissible (la penalite
de cout.py est faible pres de la frontiere). Il est cherche rigoureusement :
borne inferieure du cout (taux Python diminues de la marge) sur les 8 millions
de configurations, puis verification GSA par borne croissante jusqu'a ce que la
borne depasse le meilleur cout GSA trouve.

    venv\\Scripts\\python.exe "Etude poutre 10 sections\\optimum.py"
"""
from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import modele as mo  # noqa: E402
from evaluation import PARAMS, Evaluateur  # noqa: E402

N = mo.N_SECTIONS
NU = 0.3
SORTIE_TXT = mo.RESULTATS / "optimum.txt"
SORTIE_JSON = mo.RESULTATS / "optimum.json"


def proprietes_gsa() -> dict[str, np.ndarray]:
    """Aire, Iyy, Zy, Kzz de chaque section telles que GSA les calcule, et E."""
    model = mo.construire(mo.ORIGINE)
    try:
        props = {k: np.empty(N) for k in ("A", "I", "Z", "K")}
        for i, s in enumerate(mo.SECTIONS):
            mo.poser(model, (i,) * 5)
            p = model.Sections()[1].Properties()
            props["A"][i], props["I"][i], props["Z"][i], props["K"][i] = \
                p.Area, p.Iyy, p.Zy, p.Kzz
        mat = model.SteelMaterials()[1]
        props["E"] = float(mat.AnalysisMaterial.ElasticModulus)
    finally:
        model.Close()
    return props


class Solveur:
    """Demi-poutre (symetrie) : 5 elements de Timoshenko, noeud 0 encastre,
    noeud 5 (centre) a rotation nulle. Degres de liberte libres :
    w1, t1, w2, t2, w3, t3, w4, t4, w5 (9)."""

    def __init__(self, props):
        self.E = props["E"]
        self.G = self.E / (2 * (1 + NU))
        self.EI = self.E * props["I"]
        self.GAs = self.G * props["K"] * props["A"]
        self.Z = props["Z"]
        # cisaillement du VM GSA : tau = V / (h tw) (aire d'AME, pas Kzz x A qui
        # ne sert qu'a la RAIDEUR a l'effort tranchant) — verifie sur les 5 400
        # evaluations GSA des projections : erreur max 1,7 % sur le taux ELU
        # (5,6 % avec Kzz x A, biais systematique sur les petits profils)
        self.As = np.array([s["h_m"] * s["tw_m"] for s in mo.SECTIONS])
        L = mo.LONGUEUR_ELEMENT
        q = -mo.CHARGE
        self.L = L
        self.feq = np.array([q * L / 2, q * L * L / 12, q * L / 2, -q * L * L / 12])
        # ddl globaux du demi-modele : noeud n -> (2n, 2n+1) ; libres = 2..10 sauf 11
        self.libres = [2, 3, 4, 5, 6, 7, 8, 9, 10]

    def _ke(self, idx: np.ndarray) -> np.ndarray:
        """(n, 4, 4) raideurs d'element pour les sections d'indices idx."""
        L = self.L
        EI, GAs = self.EI[idx], self.GAs[idx]
        phi = 12 * EI / (GAs * L * L)
        c = EI / (L ** 3 * (1 + phi))
        k = np.empty(idx.shape + (4, 4))
        k[..., 0, :] = np.stack([12 + 0 * phi, 6 * L + 0 * phi, -12 + 0 * phi, 6 * L + 0 * phi], -1)
        k[..., 1, :] = np.stack([6 * L + 0 * phi, (4 + phi) * L * L, -6 * L + 0 * phi, (2 - phi) * L * L], -1)
        k[..., 2, :] = np.stack([-12 + 0 * phi, -6 * L + 0 * phi, 12 + 0 * phi, -6 * L + 0 * phi], -1)
        k[..., 3, :] = np.stack([6 * L + 0 * phi, (2 - phi) * L * L, -6 * L + 0 * phi, (4 + phi) * L * L], -1)
        return k * c[..., None, None]

    def resoudre(self, cfg: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """cfg (n, 5) -> (vm MPa (n, 5 familles), uz centre mm (n,))."""
        n = cfg.shape[0]
        K = np.zeros((n, 12, 12))
        F = np.zeros((n, 12))
        kes = []
        for e in range(5):
            ke = self._ke(cfg[:, e])
            kes.append(ke)
            d = slice(2 * e, 2 * e + 4)
            K[:, d, d] += ke
            F[:, d] += self.feq
        lib = self.libres
        Kf = K[:, lib][:, :, lib]
        u = np.zeros((n, 12))
        u[:, lib] = np.linalg.solve(Kf, F[:, lib][..., None])[..., 0]
        vm = np.empty((n, 5))
        for e in range(5):
            ue = u[:, 2 * e:2 * e + 4]
            f = np.einsum("nij,nj->ni", kes[e], ue) - self.feq
            # VM GSA : sigma = M/Zy et tau = V/As aux extremites (ou M et V sont
            # maximaux ensemble) — cf. memoire gsa-von-mises-1d-formule
            s1 = np.abs(f[:, 1]) / self.Z[cfg[:, e]]
            t1 = np.abs(f[:, 0]) / self.As[cfg[:, e]]
            s2 = np.abs(f[:, 3]) / self.Z[cfg[:, e]]
            t2 = np.abs(f[:, 2]) / self.As[cfg[:, e]]
            vm[:, e] = np.maximum(np.sqrt(s1 ** 2 + 3 * t1 ** 2),
                                  np.sqrt(s2 ** 2 + 3 * t2 ** 2)) / 1e6
        return vm, u[:, 10] * 1e3


def cout_numpy(cfg, vm, uz, marge_elu=0.0, marge_els=0.0):
    """Masse, taux max et cout de `cout.py` a partir des resultats Python.
    Avec des marges > 0, les taux sont d'abord DIMINUES de la marge : on
    obtient alors une BORNE INFERIEURE du cout GSA (le vrai taux est au plus
    marge au-dessus du taux Python) — sert a chercher le minimum du cout."""
    masses = np.array([s["masse_kg_m"] for s in mo.SECTIONS])
    masse = (2 * mo.LONGUEUR_ELEMENT * masses[cfg]).sum(1)
    t_elu = vm / mo.FY
    # 10 elements = 2 par famille, symetriques : chaque terme compte double
    K = PARAMS.coef_elu * (2 * np.maximum(0, t_elu - marge_elu - 1)
                           ** PARAMS.exposant_elu).sum(1)
    t_els = np.abs(uz) / mo.FLECHE_LIM_MM
    K_els = PARAMS.coef_els * np.maximum(0, t_els - marge_els - 1) ** PARAMS.exposant_els
    cout = masse * (1 + PARAMS.a * K) ** PARAMS.b * (1 + PARAMS.a_els * K_els) ** PARAMS.b_els
    return masse, t_elu.max(1), t_els, cout


def main() -> None:
    t0 = time.perf_counter()
    props = proprietes_gsa()
    sol = Solveur(props)
    print(f"E = {props['E']:.4g} Pa ; solveur Python pret")

    # ---- 1. recalage sur le cache GSA
    ev0 = Evaluateur(gsa=False)
    cfgs = np.array(list(ev0.cache.keys()))
    vm_py, uz_py = sol.resoudre(cfgs)
    vm_gsa = np.array([[ev0.cache[tuple(c)]["vm_MPa"][f] for f in range(5)] for c in cfgs])
    uz_gsa = np.array([ev0.cache[tuple(c)]["uz_centre_mm"] for c in cfgs])
    ev0.fermer()
    err_elu = np.abs(vm_py - vm_gsa).max(1) / mo.FY        # pire des 5 familles
    err_els = np.abs(np.abs(uz_py) - np.abs(uz_gsa)) / mo.FLECHE_LIM_MM
    print(f"recalage sur {len(cfgs)} configurations GSA : erreur max taux ELU "
          f"{err_elu.max():.2e}, taux ELS {err_els.max():.2e}")
    # marges de securite : 3 x l'erreur max constatee, au moins 1 %
    marge_elu = max(0.01, 3 * err_elu.max())
    marge_els = max(0.01, 3 * err_els.max())

    # ---- 2. espace complet 5D (solveur Python)
    toutes = np.array(list(itertools.product(range(N), repeat=5)), dtype=np.int16)
    n = len(toutes)
    masse, telu, tels, cout, cout_lb = (np.empty(n) for _ in range(5))
    pas = 400_000
    for d in range(0, n, pas):
        c = toutes[d:d + pas].astype(np.intp)
        vm, uz = sol.resoudre(c)
        masse[d:d + pas], telu[d:d + pas], tels[d:d + pas], cout[d:d + pas] = \
            cout_numpy(c, vm, uz)
        cout_lb[d:d + pas] = cout_numpy(c, vm, uz, marge_elu, marge_els)[3]
    ok = (telu <= 1) & (tels <= 1)
    print(f"espace 5D : {n} configurations, {ok.sum()} admissibles (Python) "
          f"en {time.perf_counter() - t0:.0f} s")
    grille = ok.reshape((N,) * 5)
    lab, n_comp = ndimage.label(grille, structure=ndimage.generate_binary_structure(5, 1))
    tailles = np.sort(np.bincount(lab.ravel())[1:])[::-1]

    # ---- 3. optimum : confirmation GSA par masse croissante
    cand = np.nonzero((telu <= 1 + marge_elu) & (tels <= 1 + marge_els))[0]
    cand = cand[np.argsort(masse[cand], kind="stable")]
    print(f"{len(cand)} candidats (marges ELU {marge_elu:.3f}, ELS {marge_els:.3f}), "
          "confirmation GSA par masse croissante...", flush=True)
    optimum = None
    verifies = 0
    with Evaluateur() as ev:
        for k in cand:
            if optimum is not None and masse[k] > optimum["masse_kg"] + 1e-9:
                break
            r = ev.evaluer(tuple(int(i) for i in toutes[k]))
            verifies += 1
            if r["ok"] and (optimum is None or r["masse_kg"] < optimum["masse_kg"] - 1e-9):
                optimum = r
        print(f"  optimum apres {verifies} verifications GSA", flush=True)

        # ---- 4. minimum de la FONCTION COUT (peut etre NON admissible) : on
        # verifie dans GSA, par borne inferieure croissante, toute configuration
        # dont la borne inferieure du cout est sous le meilleur cout GSA connu
        ordre = np.argsort(cout_lb, kind="stable")
        meilleur = optimum
        verifies_cout = 0
        for k in ordre:
            if cout_lb[k] >= meilleur["cout_kg"] - 1e-9:
                break
            r = ev.evaluer(tuple(int(i) for i in toutes[k]))
            verifies_cout += 1
            if r["cout_kg"] < meilleur["cout_kg"] - 1e-9:
                meilleur = r
        print(f"  minimum du cout apres {verifies_cout} verifications GSA", flush=True)
        uniformes = [ev.evaluer((i,) * 5) for i in range(N)]
    uni_ok = min((u for u in uniformes if u["ok"]), key=lambda u: u["masse_kg"])
    i_opt = int(np.ravel_multi_index(optimum["config"], (N,) * 5))
    comp_origine = int(lab.ravel()[0])
    comp_optimum = int(lab.ravel()[i_opt])

    res = {
        "charge_kN_m": mo.CHARGE / 1e3,
        "optimum_config": list(optimum["config"]),
        "optimum_sections": mo.noms(optimum["config"]),
        "optimum_masse_kg": optimum["masse_kg"],
        "optimum_vm_max_MPa": optimum["vm_max_MPa"],
        "optimum_uz_mm": optimum["uz_centre_mm"],
        "candidats_verifies_gsa": verifies,
        "marge_elu": marge_elu, "marge_els": marge_els,
        "erreur_max_python_vs_gsa_taux_elu": float(err_elu.max()),
        "erreur_max_python_vs_gsa_taux_els": float(err_els.max()),
        "n_configurations_5d": n,
        "n_admissibles_5d_python": int(ok.sum()),
        "composantes_connexes_5d_python": int(n_comp),
        "tailles_composantes_5d": [int(t) for t in tailles[:10]],
        "optimum_dans_composante_origine": bool(comp_origine == comp_optimum and comp_origine > 0),
        "cout_min_config": list(meilleur["config"]),
        "cout_min_sections": mo.noms(meilleur["config"]),
        "cout_min_kg": meilleur["cout_kg"],
        "cout_min_masse_kg": meilleur["masse_kg"],
        "cout_min_admissible": bool(meilleur["ok"]),
        "cout_min_verifies_gsa": verifies_cout,
        "uniforme_min_sections": mo.noms(uni_ok["config"]),
        "uniforme_min_masse_kg": uni_ok["masse_kg"],
        "origine_masse_kg": mo.masse_kg(mo.ORIGINE),
    }
    SORTIE_JSON.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    lignes = [
        f"CHARGE {mo.CHARGE / 1e3:g} kN/m",
        "",
        "OPTIMUM GLOBAL (plus legere configuration admissible, confirmee dans GSA)",
        f"  sections F1..F5 : {res['optimum_sections']}",
        f"  masse           : {res['optimum_masse_kg']:.2f} kg "
        f"(origine IPE200 : {res['origine_masse_kg']:.1f} kg, meilleure uniforme "
        f"{res['uniforme_min_sections'].split(' / ')[0]} : {res['uniforme_min_masse_kg']:.2f} kg)",
        f"  VM max {res['optimum_vm_max_MPa']:.1f} MPa, Uz centre {res['optimum_uz_mm']:.2f} mm",
        f"  {verifies} candidats verifies dans GSA (pre-filtre Python, marges "
        f"ELU {marge_elu:.3f} / ELS {marge_els:.3f})",
        "",
        "MINIMUM DE LA FONCTION COUT (confirme dans GSA)",
        f"  {res['cout_min_sections']} -> cout {res['cout_min_kg']:.2f} kg-eq., "
        f"masse {res['cout_min_masse_kg']:.2f} kg, "
        f"{'ADMISSIBLE (= optimum)' if res['cout_min_admissible'] else 'NON ADMISSIBLE'}",
        f"  {verifies_cout} configurations verifiees dans GSA",
        "",
        "ESPACE 5D (solveur Python Timoshenko, recale sur GSA)",
        f"  erreur max vs GSA : taux ELU {err_elu.max():.2e}, taux ELS {err_els.max():.2e}",
        f"  {n} configurations, {ok.sum()} admissibles ({ok.mean():.1%})",
        f"  {n_comp} composante(s) connexe(s) (voisinage : une famille d'un cran de "
        f"catalogue) ; tailles : {', '.join(str(t) for t in tailles[:8])}...",
        f"  optimum dans la meme composante que l'origine : "
        f"{'OUI' if res['optimum_dans_composante_origine'] else 'NON'}",
    ]
    SORTIE_TXT.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print("\n".join(lignes))
    print(f"termine en {time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
