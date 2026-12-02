# -*- coding: utf-8 -*-
"""
Construit le classeur Excel de VERIFICATION a partir de donnees_<profil>.json
(ecrit par extraire.py). Aucun appel GSA ici.

Principe : tout ce qui se recalcule simplement est une FORMULE Excel vivante ;
les valeurs lues dans GSA sont des constantes (police bleue) ; les quelques
quantites que le pipeline calcule par des tables de la norme ou des formules
longues (classe de section, C1/C2 du moment critique, Cm, kyy/kyz/kzy/kzz) sont
affichees comme valeurs du pipeline (police orange, fond jaune) — non
reformulees, mais toutes les etapes qui les UTILISENT sont des formules. Chaque
resultat Excel est comparé a la valeur du pipeline (colonnes « pipeline » et
« ecart »).

    python construire.py                 # donnees_IPE600.json -> verification_IPE600.xlsx
    python construire.py --profil IPE300
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L

ICI = Path(__file__).resolve().parent
ARIAL = "Arial"
BLEU, NOIR, VERT, ORANGE, ROUGE, GRIS = "0000FF", "000000", "007A33", "C55A11", "C00000", "7F7F7F"
FOND = {"gsa": "DDEBF7", "conv": "EDEDED", "sect": "E2EFDA", "etape": "FFF2CC",
        "pipe": "FCE4D6", "res": "D9E1F2", "id": "F2F2F2", "param": "FFFFCC", "rejet": "D9D9D9"}
FIN = Side(style="thin", color="BFBFBF")
BORD = Border(left=FIN, right=FIN, top=FIN, bottom=FIN)
REJET = "REJETÉ (classe 4)"
LIGNE0 = 7                         # premiere ligne de donnees des tableaux (en-tetes lignes 4-6)


def f_(couleur=NOIR, gras=False, italique=False, taille=10):
    return Font(name=ARIAL, size=taille, bold=gras, italic=italique, color=couleur)


def fond(code):
    return PatternFill("solid", start_color=code, end_color=code)


class Colonnes:
    """specs : [(cle, en-tete, description/formule, groupe, format, largeur)]"""

    def __init__(self, specs):
        self.specs = specs
        self.idx = {s[0]: i + 1 for i, s in enumerate(specs)}

    def __getitem__(self, cle):
        return L(self.idx[cle])


def entetes(ws, cols, titre, sous_titre):
    ws["A1"] = titre
    ws["A1"].font = f_(gras=True, taille=13)
    ws["A2"] = sous_titre
    ws["A2"].font = f_(GRIS, italique=True)
    groupes: dict[str, list[int]] = {}
    for i, (cle, h, desc, grp, fmt, larg) in enumerate(cols.specs, start=1):
        c = ws.cell(row=5, column=i, value=h)
        c.font = f_(gras=True)
        c.fill = fond(FOND.get(grp.split("|")[0], "FFFFFF"))
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
        c.border = BORD
        d = ws.cell(row=6, column=i, value=("→ " + desc[1:].strip()) if desc.startswith("=") else desc)
        d.font = f_(GRIS, italique=True, taille=8)
        d.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[L(i)].width = larg
        groupes.setdefault(grp.split("|")[1] if "|" in grp else "", []).append(i)
    for nom, idxs in groupes.items():            # bandeaux de groupe (cellule du 1er indice)
        if not nom:
            continue
        c = ws.cell(row=4, column=idxs[0], value=nom)
        c.font = f_(gras=True, taille=9)
        c.alignment = Alignment(horizontal="left")
    ws.row_dimensions[5].height = 68
    ws.row_dimensions[6].height = 78
    ws.freeze_panes = ws.cell(row=LIGNE0, column=4)


def ecrire(ws, r, cle, cols, valeur, kind="calc", fmt=None, bordure=True):
    """kind : gsa (bleu) | calc (noir, formule) | lien (vert) | pipe (orange sur jaune) | txt"""
    c = ws[f"{cols[cle]}{r}"]
    c.value = valeur
    c.font = {"gsa": f_(BLEU), "calc": f_(NOIR), "lien": f_(VERT), "txt": f_(NOIR),
              "pipe": f_(ORANGE), "rejet": f_(ROUGE, gras=True)}[kind]
    if kind == "pipe":
        c.fill = fond("FFF2CC")
    if fmt:
        c.number_format = fmt
    if bordure:
        c.border = BORD
    return c


def fmt_de(cols, cle):
    return next(s[4] for s in cols.specs if s[0] == cle)


def nombre(v):
    """valeurs JSON ('inf') -> float."""
    if v in ("inf", "-inf"):
        return math.inf if v == "inf" else -math.inf
    return v


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--profil", default="IPE600")
    a = ap.parse_args()
    D = json.loads((ICI / f"donnees_{a.profil}.json").read_text(encoding="utf-8"))
    meta = D["meta"]
    LIBELLE = meta.get("libelle", f"{meta['profil']} sur les 10 familles")
    elements = sorted(D["elements"], key=lambda e: e["element"])
    NE = len(elements)
    famille_de = {e["element"]: e["famille"] for e in elements}
    sections = {s["section"]: s for s in D["sections"]}
    wb = Workbook()
    ws_el = wb.active
    ws_el.title = "Éléments"
    ws_cout = wb.create_sheet("Coût")
    ws_syn = wb.create_sheet("ELU synthèse")
    ws_stab = wb.create_sheet("Stabilité")
    ws_els = wb.create_sheet("ELS")
    ws_sec = wb.create_sheet("Sections")
    ws_par = wb.create_sheet("Paramètres")
    ws_chaine = wb.create_sheet("Stab chaîne (info)")
    ws_lisez = wb.create_sheet("Lisez-moi")

    # ================================================================== Paramètres
    ws = ws_par
    ws["A1"] = "Paramètres et constantes (cellules bleues = saisies ; toutes les formules du classeur y renvoient)"
    ws["A1"].font = f_(gras=True, taille=13)
    PAR = {}                                       # cle -> reference absolue

    def param(r, cle, libelle, valeur, unite, source):
        ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"], ws[f"E{r}"] = libelle, cle, valeur, unite, source
        ws[f"A{r}"].font = f_()
        ws[f"B{r}"].font = f_(GRIS, italique=True)
        ws[f"C{r}"].font = f_(BLEU)
        ws[f"C{r}"].fill = fond(FOND["param"])
        ws[f"D{r}"].font = f_(GRIS)
        ws[f"E{r}"].font = f_(GRIS, italique=True)
        PAR[cle] = f"'Paramètres'!$C${r}"

    for i, h in enumerate(["Paramètre", "Clé", "Valeur", "Unité", "Source / justification"], start=1):
        c = ws.cell(row=3, column=i, value=h)
        c.font = f_(gras=True)
        c.fill = fond(FOND["res"])
    rs = meta["reglages_stab"]
    param(4, "E", "Module d'Young du moteur EC3 (stabilité)", 210000, "MPa",
          "commun/stabilite_ec3/_commun.py:131 (valeur EC3). GSA, lui, porte E = 200 GPa.")
    param(5, "G", "Module de cisaillement du moteur EC3", 80769, "MPa", "commun/stabilite_ec3/_commun.py:132")
    param(6, "gM0", "γM0", 1.0, "–", "ParametresBarre.gamma_M0 (seuils = 1, pas de marge 0,9)")
    param(7, "gM1", "γM1", 1.0, "–", "ParametresBarre.gamma_M1")
    param(8, "k", "k (longueur effective de déversement)", 1.0, "–", "K_DEVERSEMENT (commun/stabilite_ec3/session.py)")
    param(9, "kw", "kw (gauchissement)", 1.0, "–", "KW_DEVERSEMENT")
    param(10, "Lcr_y", "Longueur de flambement Lfy", rs["longueur_flambement_y_m"], "m", "Réglage validé : 6 m (distance entre nœuds)")
    param(11, "Lcr_z", "Longueur de flambement Lfz", rs["longueur_flambement_z_m"], "m", "Réglage validé : 6 m")
    param(12, "Ldev", "Longueur de déversement Ldév", rs["longueur_deversement_m"], "m", "Réglage validé : 6 m")
    param(13, "fy", "Limite élastique fy (S235)", 235.0, "MPa", "Nuance du modèle : S235 (GSA : 235e6 Pa)")
    param(14, "portee", "Portée du treillis", 48000.0, "mm", "Nœuds 1 à 9 : 0 à 48 m")
    param(15, "denom_els", "Dénominateur de la flèche L/…", 300, "–", "Réglage validé : L/300")
    p = meta["params_cout"]
    for r, (cle, lib) in enumerate([
            ("a", "a (enveloppe de K)"), ("b", "b (exposant de l'enveloppe de K)"),
            ("coef_elu", "coef_ELU"), ("exposant_elu", "exposant_ELU"),
            ("coef_stab", "coef_stab (stabilité par barre)"), ("exposant_stab", "exposant_stab"),
            ("a_els", "a_ELS"), ("b_els", "b_ELS"), ("coef_els", "coef_ELS"), ("exposant_els", "exposant_ELS"),
            ("coef_stab_glob", "coef_stab_glob (non utilisé)"), ("exposant_stab_glob", "exposant_stab_glob (non utilisé)")],
            start=18):
        param(r, cle, lib, p[cle], "–", "commun/opti/cout.py::ParametresCout — demande de l'utilisateur : tous = 1")
    ws["A17"] = "Paramètres de la fonction coût (cout.py)"
    ws["A17"].font = f_(gras=True)
    ws["A32"] = "Facteurs d'imperfection α (EN 1993-1-1, Tableau 6.1)"
    ws["A32"].font = f_(gras=True)
    for i, (courbe, alpha) in enumerate([("a0", 0.13), ("a", 0.21), ("b", 0.34), ("c", 0.49), ("d", 0.76)]):
        ws[f"A{33 + i}"], ws[f"C{33 + i}"] = courbe, alpha
        ws[f"A{33 + i}"].font = f_()
        ws[f"C{33 + i}"].font = f_(BLEU)
        ws[f"C{33 + i}"].fill = fond(FOND["param"])
    ALPHA_NOMS, ALPHA_VALS = "'Paramètres'!$A$33:$A$37", "'Paramètres'!$C$33:$C$37"
    ws["A39"] = "Seuil de tous les taux : 1,0 (EC3 pur). Convention de signe : N > 0 = traction."
    ws["A39"].font = f_(GRIS, italique=True)
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 8
    ws.column_dimensions["E"].width = 80

    # ================================================================== Sections
    cols_s = Colonnes([
        ("id", "Section GSA (= famille)", "", "id|Identification", "0", 9),
        ("nom", "Famille", "", "id", "@", 20),
        ("pg", "Profil GSA", "Section.Profile", "gsa", "@", 30),
        ("pc", "Profil catalogue", "", "id", "@", 10),
        ("ml", "Masse linéique (kg/m)", "catalogues/IPE.csv", "gsa|GSA / catalogue (SI)", "0.0", 10),
        ("A", "A (m²)", "GSA", "gsa", "0.00000", 11),
        ("Iy", "Iyy (m⁴)", "GSA", "gsa", "0.000E+00", 11),
        ("Iz", "Izz (m⁴)", "GSA", "gsa", "0.000E+00", 11),
        ("J", "J (m⁴)", "GSA", "gsa", "0.000E+00", 11),
        ("Wely", "Wel,y (m³)", "GSA Zy", "gsa", "0.000E+00", 11),
        ("Welz", "Wel,z (m³)", "GSA Zz", "gsa", "0.000E+00", 11),
        ("Wply", "Wpl,y (m³)", "GSA Zpy", "gsa", "0.000E+00", 11),
        ("Wplz", "Wpl,z (m³)", "GSA Zpz", "gsa", "0.000E+00", 11),
        ("Wt", "Wt (m³)", "GSA C_m3", "gsa", "0.000E+00", 11),
        ("Avy", "Avy (m²)", "GSA Kyy·A", "gsa", "0.000E+00", 11),
        ("Avz", "Avz (m²)", "GSA Kzz·A", "gsa", "0.000E+00", 11),
        ("fyPa", "fy (Pa)", "GSA", "gsa", "0.0E+00", 11),
        ("fy", "fy (MPa)", "= fy(Pa)/1e6", "conv", "0.0", 9),
        ("ty", "fy/√3 (MPa)", "limite de cisaillement", "conv", "0.00", 10),
        ("h", "h (mm)", "catalogue", "sect|Catalogue stabilité (mm, N)", "0.0", 8),
        ("b", "b (mm)", "", "sect", "0.0", 8),
        ("tw", "tw (mm)", "", "sect", "0.0", 8),
        ("tf", "tf (mm)", "", "sect", "0.0", 8),
        ("r", "r (mm)", "", "sect", "0.0", 8),
        ("Ac", "A (mm²)", "", "sect", "#,##0", 10),
        ("Iyc", "Iy (mm⁴)", "", "sect", "0.000E+00", 11),
        ("Izc", "Iz (mm⁴)", "", "sect", "0.000E+00", 11),
        ("Wyelc", "Wel,y (mm³)", "", "sect", "0.000E+00", 11),
        ("Wyplc", "Wpl,y (mm³)", "", "sect", "0.000E+00", 11),
        ("Wzelc", "Wel,z (mm³)", "", "sect", "0.000E+00", 11),
        ("Wzplc", "Wpl,z (mm³)", "", "sect", "0.000E+00", 11),
        ("iy", "iy (mm)", "", "sect", "0.0", 8),
        ("iz", "iz (mm)", "", "sect", "0.0", 8),
        ("It", "It (mm⁴)", "", "sect", "0.000E+00", 11),
        ("Iw", "Iw (mm⁶)", "", "sect", "0.000E+00", 12),
        ("cy", "Courbe y-y", "Tableau 6.2", "sect", "@", 8),
        ("cz", "Courbe z-z", "Tableau 6.2", "sect", "@", 8),
        ("clt", "Courbe LT", "h/b ≤ 2 → a, sinon b (Tableau 6.4)", "etape", "@", 8),
        ("ay", "α y-y", "lu dans Paramètres", "etape", "0.00", 7),
        ("az", "α z-z", "", "etape", "0.00", 7),
        ("alt", "α LT", "", "etape", "0.00", 7),
        ("rA", "A GSA / A cat.", "doit valoir 1", "conv|Contrôle GSA ↔ catalogue", "0.0000", 9),
        ("rIy", "Iyy GSA / Iy cat.", "", "conv", "0.0000", 9),
        ("rWe", "Wel,y GSA / cat.", "", "conv", "0.0000", 9),
        ("rWp", "Wpl,y GSA / cat.", "", "conv", "0.0000", 9),
    ])
    ws = ws_sec
    entetes(ws, cols_s, "Sections : caractéristiques lues dans GSA et dans le catalogue du moteur de stabilité",
            "Une section GSA par famille (section n° = famille n°). Bleu = lu dans GSA / catalogue ; noir = formule.")
    SEC0 = LIGNE0
    SEC1 = SEC0 + 9
    for f in range(1, 11):
        r = SEC0 + f - 1
        s = sections[f]
        g, c = s["gsa"], s["cat"]
        ecrire(ws, r, "id", cols_s, f, "txt", "0")
        ecrire(ws, r, "nom", cols_s, f"F{f} {s['famille']}", "txt")
        ecrire(ws, r, "pg", cols_s, s["profil_gsa"], "gsa")
        ecrire(ws, r, "pc", cols_s, s["profil"], "gsa")
        ecrire(ws, r, "ml", cols_s, s["masse_kg_m"], "gsa", "0.0")
        for cle, k in [("A", "aire_m2"), ("Iy", "Iyy_m4"), ("Iz", "Izz_m4"), ("J", "J_m4"), ("Wely", "Zy_m3"),
                       ("Welz", "Zz_m3"), ("Wply", "Zpy_m3"), ("Wplz", "Zpz_m3"), ("Wt", "Wt"), ("Avy", "Avy"),
                       ("Avz", "Avz"), ("fyPa", "fy_Pa")]:
            ecrire(ws, r, cle, cols_s, g[k], "gsa", fmt_de(cols_s, cle))
        ecrire(ws, r, "fy", cols_s, f"={cols_s['fyPa']}{r}/1000000", "calc", "0.0")
        ecrire(ws, r, "ty", cols_s, f"={cols_s['fy']}{r}/SQRT(3)", "calc", "0.00")
        for cle, k in [("h", "h"), ("b", "b"), ("tw", "tw"), ("tf", "tf"), ("r", "r"), ("Ac", "A"), ("Iyc", "Iy"),
                       ("Izc", "Iz"), ("Wyelc", "Wyel"), ("Wyplc", "Wypl"), ("Wzelc", "Wzel"), ("Wzplc", "Wzpl"),
                       ("iy", "iy"), ("iz", "iz"), ("It", "It"), ("Iw", "Iw")]:
            ecrire(ws, r, cle, cols_s, c[k], "gsa", fmt_de(cols_s, cle))
        ecrire(ws, r, "cy", cols_s, c["courbe_y"], "gsa")
        ecrire(ws, r, "cz", cols_s, c["courbe_z"], "gsa")
        ecrire(ws, r, "clt", cols_s, f'=IF({cols_s["h"]}{r}/{cols_s["b"]}{r}<=2,"a","b")', "calc")
        for cle, cc in (("ay", "cy"), ("az", "cz"), ("alt", "clt")):
            ecrire(ws, r, cle, cols_s, f"=INDEX({ALPHA_VALS},MATCH({cols_s[cc]}{r},{ALPHA_NOMS},0))", "calc", "0.00")
        ecrire(ws, r, "rA", cols_s, f"={cols_s['A']}{r}*1000000/{cols_s['Ac']}{r}", "calc", "0.0000")
        ecrire(ws, r, "rIy", cols_s, f"={cols_s['Iy']}{r}*1E12/{cols_s['Iyc']}{r}", "calc", "0.0000")
        ecrire(ws, r, "rWe", cols_s, f"={cols_s['Wely']}{r}*1E9/{cols_s['Wyelc']}{r}", "calc", "0.0000")
        ecrire(ws, r, "rWp", cols_s, f"={cols_s['Wply']}{r}*1E9/{cols_s['Wyplc']}{r}", "calc", "0.0000")

    def sec(cle, r, fam):                       # lookup dans Sections par numero de famille
        return f"INDEX('Sections'!${cols_s[cle]}${SEC0}:${cols_s[cle]}${SEC1},{fam})"

    # ================================================================== Éléments (efforts + ELU)
    cols_e = Colonnes([
        ("elem", "Élément", "", "id|Identification", "0", 8),
        ("type", "Type", "", "id", "@", 7),
        ("fam", "Famille", "= section GSA", "id", "0", 8),
        ("pos", "Position n°", "1 à 5", "id", "0", 8),
        ("pct", "Position (% L)", "0/25/50/75/100 depuis le nœud 1", "id", "0", 9),
        ("N", "N (N)", "GSA, >0 = traction", "gsa|Efforts lus dans GSA (SI) — combinaison C1", "#,##0.0", 12),
        ("Fy", "Fy (N)", "GSA", "gsa", "#,##0.0", 11),
        ("Fz", "Fz (N)", "GSA", "gsa", "#,##0.0", 11),
        ("Mxx", "Mxx (N·m)", "GSA", "gsa", "#,##0.0", 11),
        ("My", "My (N·m)", "GSA", "gsa", "#,##0.0", 12),
        ("Mz", "Mz (N·m)", "GSA", "gsa", "#,##0.0", 11),
        ("Nk", "N (kN)", "= N/1000", "conv|Mêmes efforts en kN / kN·m (comparables à l'écran GSA)", "#,##0.00", 10),
        ("Fyk", "Fy (kN)", "", "conv", "#,##0.00", 9),
        ("Fzk", "Fz (kN)", "", "conv", "#,##0.00", 9),
        ("Mxxk", "Mxx (kN·m)", "", "conv", "#,##0.00", 10),
        ("Myk", "My (kN·m)", "", "conv", "#,##0.00", 10),
        ("Mzk", "Mz (kN·m)", "", "conv", "#,##0.00", 10),
        ("A", "A (m²)", "Sections", "sect|Section (recopiée depuis l'onglet Sections)", "0.00000", 9),
        ("Wply", "Wpl,y (m³)", "Sections", "sect", "0.000E+00", 10),
        ("Wplz", "Wpl,z (m³)", "Sections", "sect", "0.000E+00", 10),
        ("Wely", "Wel,y (m³)", "Sections", "sect", "0.000E+00", 10),
        ("Welz", "Wel,z (m³)", "Sections", "sect", "0.000E+00", 10),
        ("Wt", "Wt (m³)", "Sections", "sect", "0.000E+00", 10),
        ("Avy", "Avy (m²)", "Sections", "sect", "0.000E+00", 10),
        ("Avz", "Avz (m²)", "Sections", "sect", "0.000E+00", 10),
        ("fy", "fy (MPa)", "Sections", "sect", "0.0", 8),
        ("sN", "σN = N/A (MPa)", "N/A/1e6", "etape|Critère « combiné » — 1re passe : module PLASTIQUE (EC3 6.2.1)", "0.000", 10),
        ("sMy", "My/Wpl,y (MPa)", "", "etape", "0.000", 10),
        ("sMz", "Mz/Wpl,z (MPa)", "", "etape", "0.000", 10),
        ("fmax", "max flexion (MPa)", "max des 4 combinaisons de signes ±My/W ± Mz/W", "etape", "0.000", 11),
        ("fmin", "min flexion (MPa)", "min des 4 combinaisons", "etape", "0.000", 11),
        ("C1", "C1 = σN + max (MPa)", "contraintes_c1_c2", "etape", "0.000", 11),
        ("C2", "C2 = σN + min (MPa)", "", "etape", "0.000", 11),
        ("amp", "max(C1, −C2) (MPa)", "amplitude de la case", "etape", "0.000", 11),
        ("tcp", "taux = amp/fy (Wpl)", "classe 1 ou 2", "res", "0.0000", 10),
        ("sMye", "My/Wel,y (MPa)", "", "etape|Même calcul avec le module ÉLASTIQUE (utilisé si classe 3)", "0.000", 10),
        ("sMze", "Mz/Wel,z (MPa)", "", "etape", "0.000", 10),
        ("fmaxe", "max flexion (MPa)", "", "etape", "0.000", 11),
        ("fmine", "min flexion (MPa)", "", "etape", "0.000", 11),
        ("C1e", "C1 (MPa)", "", "etape", "0.000", 10),
        ("C2e", "C2 (MPa)", "", "etape", "0.000", 10),
        ("ampe", "max(C1, −C2) (MPa)", "", "etape", "0.000", 11),
        ("tce", "taux = amp/fy (Wel)", "classe 3", "res", "0.0000", 10),
        ("tors", "|Mxx|/Wt (MPa)", "", "etape|Torsion (EC3 6.2.7)", "0.000", 10),
        ("ttors", "taux torsion", "(|Mxx|/Wt)/(fy/√3)", "res", "0.0000", 10),
        ("tauy", "|Fy|/Avy (MPa)", "", "etape|Cisaillement (EC3 6.2.6)", "0.000", 10),
        ("tauz", "|Fz|/Avz (MPa)", "", "etape", "0.000", 10),
        ("tcy", "taux cisaill. y", "(|Fy|/Avy)/(fy/√3)", "res", "0.0000", 10),
        ("tcz", "taux cisaill. z", "", "res", "0.0000", 10),
        ("tcis", "taux cisaillement", "max(y, z)", "res", "0.0000", 10),
    ])
    ws = ws_el
    entetes(ws, cols_e, f"Éléments × positions : efforts GSA et contraintes ELU — treillis Pratt, {LIBELLE}",
            "Une ligne par élément et par position (31 × 5). Bleu = lu dans GSA ; noir = formule ; vert = lien. "
            "Voir l'onglet « Lisez-moi » pour la méthode. Le critère retenu par élément est dans « ELU synthèse ».")
    ROW_EL = {}
    for ie, e in enumerate(elements):
        eid, fam = e["element"], e["famille"]
        efforts = D["efforts"][str(eid)]
        for p in range(5):
            r = LIGNE0 + ie * 5 + p
            ROW_EL[(eid, p)] = r
            ecrire(ws, r, "elem", cols_e, eid, "gsa", "0")
            ecrire(ws, r, "type", cols_e, e["type"], "gsa")
            ecrire(ws, r, "fam", cols_e, fam, "gsa", "0")
            ecrire(ws, r, "pos", cols_e, p + 1, "txt", "0")
            ecrire(ws, r, "pct", cols_e, 25 * p, "txt", "0")
            for j, cle in enumerate(["N", "Fy", "Fz", "Mxx", "My", "Mz"]):
                ecrire(ws, r, cle, cols_e, efforts[p][j], "gsa", "#,##0.0")
            for cle, src in [("Nk", "N"), ("Fyk", "Fy"), ("Fzk", "Fz"), ("Mxxk", "Mxx"), ("Myk", "My"), ("Mzk", "Mz")]:
                ecrire(ws, r, cle, cols_e, f"={cols_e[src]}{r}/1000", "calc", "#,##0.00")
            F = f"$C{r}"
            for cle, sc in [("A", "A"), ("Wply", "Wply"), ("Wplz", "Wplz"), ("Wely", "Wely"), ("Welz", "Welz"),
                            ("Wt", "Wt"), ("Avy", "Avy"), ("Avz", "Avz"), ("fy", "fy")]:
                ecrire(ws, r, cle, cols_e, "=" + sec(sc, r, F), "lien", fmt_de(cols_e, cle))
            c = lambda k: f"{cols_e[k]}{r}"                                    # noqa: E731
            ecrire(ws, r, "sN", cols_e, f"={c('N')}/{c('A')}/1000000", "calc", "0.000")
            ecrire(ws, r, "sMy", cols_e, f"={c('My')}/{c('Wply')}/1000000", "calc", "0.000")
            ecrire(ws, r, "sMz", cols_e, f"={c('Mz')}/{c('Wplz')}/1000000", "calc", "0.000")
            ecrire(ws, r, "fmax", cols_e, f"=MAX({c('sMy')}+{c('sMz')},{c('sMy')}-{c('sMz')},-{c('sMy')}+{c('sMz')},-{c('sMy')}-{c('sMz')})", "calc", "0.000")
            ecrire(ws, r, "fmin", cols_e, f"=MIN({c('sMy')}+{c('sMz')},{c('sMy')}-{c('sMz')},-{c('sMy')}+{c('sMz')},-{c('sMy')}-{c('sMz')})", "calc", "0.000")
            ecrire(ws, r, "C1", cols_e, f"={c('sN')}+{c('fmax')}", "calc", "0.000")
            ecrire(ws, r, "C2", cols_e, f"={c('sN')}+{c('fmin')}", "calc", "0.000")
            ecrire(ws, r, "amp", cols_e, f"=MAX({c('C1')},-{c('C2')})", "calc", "0.000")
            ecrire(ws, r, "tcp", cols_e, f"={c('amp')}/{c('fy')}", "calc", "0.0000")
            ecrire(ws, r, "sMye", cols_e, f"={c('My')}/{c('Wely')}/1000000", "calc", "0.000")
            ecrire(ws, r, "sMze", cols_e, f"={c('Mz')}/{c('Welz')}/1000000", "calc", "0.000")
            ecrire(ws, r, "fmaxe", cols_e, f"=MAX({c('sMye')}+{c('sMze')},{c('sMye')}-{c('sMze')},-{c('sMye')}+{c('sMze')},-{c('sMye')}-{c('sMze')})", "calc", "0.000")
            ecrire(ws, r, "fmine", cols_e, f"=MIN({c('sMye')}+{c('sMze')},{c('sMye')}-{c('sMze')},-{c('sMye')}+{c('sMze')},-{c('sMye')}-{c('sMze')})", "calc", "0.000")
            ecrire(ws, r, "C1e", cols_e, f"={c('sN')}+{c('fmaxe')}", "calc", "0.000")
            ecrire(ws, r, "C2e", cols_e, f"={c('sN')}+{c('fmine')}", "calc", "0.000")
            ecrire(ws, r, "ampe", cols_e, f"=MAX({c('C1e')},-{c('C2e')})", "calc", "0.000")
            ecrire(ws, r, "tce", cols_e, f"={c('ampe')}/{c('fy')}", "calc", "0.0000")
            ecrire(ws, r, "tors", cols_e, f"=ABS({c('Mxx')})/{c('Wt')}/1000000", "calc", "0.000")
            ecrire(ws, r, "ttors", cols_e, f"={c('tors')}/({c('fy')}/SQRT(3))", "calc", "0.0000")
            ecrire(ws, r, "tauy", cols_e, f"=ABS({c('Fy')})/{c('Avy')}/1000000", "calc", "0.000")
            ecrire(ws, r, "tauz", cols_e, f"=ABS({c('Fz')})/{c('Avz')}/1000000", "calc", "0.000")
            ecrire(ws, r, "tcy", cols_e, f"={c('tauy')}/({c('fy')}/SQRT(3))", "calc", "0.0000")
            ecrire(ws, r, "tcz", cols_e, f"={c('tauz')}/({c('fy')}/SQRT(3))", "calc", "0.0000")
            ecrire(ws, r, "tcis", cols_e, f"=MAX({c('tcy')},{c('tcz')})", "calc", "0.0000")
    EL1 = LIGNE0 + NE * 5 - 1

    # ================================================================== ELU synthèse
    cols_y = Colonnes([
        ("elem", "Élément", "", "id|Élément (GSA)", "0", 8),
        ("type", "Type", "", "id", "@", 7),
        ("fam", "Famille", "", "id", "0", 8),
        ("nom", "Nom GSA", "", "id", "@", 13),
        ("n1", "Nœud 1", "", "id", "0", 7),
        ("n2", "Nœud 2", "", "id", "0", 7),
        ("L", "L (m)", "GSA", "gsa", "0.000", 8),
        ("ml", "kg/m", "Sections", "sect", "0.0", 7),
        ("m", "Masse (kg)", "L × kg/m", "res", "#,##0.0", 10),
        ("pg", "Position n° gouvernante (1re passe, Wpl)", "MATCH(max amp)", "etape|Case gouvernante et classe (EC3 §5.5)", "0", 12),
        ("Ng", "N (kN)", "à la case", "etape", "#,##0.00", 10),
        ("Myg", "My (kN·m)", "", "etape", "#,##0.00", 10),
        ("Mzg", "Mz (kN·m)", "", "etape", "#,##0.00", 10),
        ("ctw", "c/tw (âme)", "pipeline : (h−2r−2tf)/tw", "pipe", "0.00", 9),
        ("ctf", "c/tf (semelle)", "pipeline : (b/2−tw/2−r)/tf", "pipe", "0.00", 9),
        ("eps", "ε", "√(235/fy)", "pipe", "0.000", 7),
        ("sc", "σ comprimée (MPa)", "pipeline (classification)", "pipe", "0.00", 10),
        ("so", "σ opposée (MPa)", "", "pipe", "0.00", 10),
        ("cl", "Classe ELU", "pipeline : classe_section à la case", "pipe", "0", 8),
        ("amp", "max amp Wpl (MPa)", "max des 5 positions", "etape|Critères par élément", "0.000", 10),
        ("tc", "Taux combiné", "classe 1-2 : amp(Wpl)/fy ; classe 3 : amp(Wel)/fy ; classe 4 : rejeté", "res", "0.0000", 12),
        ("ampe", "max amp Wel (MPa)", "", "etape", "0.000", 10),
        ("tt", "Taux torsion (max)", "", "res", "0.0000", 9),
        ("tcs", "Taux cisaillement (max)", "", "res", "0.0000", 10),
        ("tr", "Taux retenu (max des critères disponibles)", "appv2 : combine/torsion/cisaillement, ignore le critère rejeté", "res", "0.0000", 12),
        ("st", "Statut", "classe 4 → critère combiné rejeté", "res", "@", 18),
        ("py", "Taux retenu — pipeline (Python)", "criteres_dimensionnants + _critere_retenu", "pipe|Contrôle", "0.0000", 12),
        ("ec", "Écart", "|Excel − pipeline|", "conv", "0.0E+00", 10),
    ])
    ws = ws_syn
    entetes(ws, cols_y, "ELU — synthèse par élément, puis par famille",
            "Pour chaque élément : case gouvernante, classe EC3, et taux des trois critères du pipeline (combiné, torsion, cisaillement). "
            "La famille prend le MAX de ses éléments ; un critère combiné REJETÉ (classe 4) rend la famille ∞ pour l'évaluateur de l'étude.")
    ROW_Y = {}
    for ie, e in enumerate(elements):
        eid, fam = e["element"], e["famille"]
        r = LIGNE0 + ie
        ROW_Y[eid] = r
        v = D["elu"][str(eid)]
        r0, r1 = ROW_EL[(eid, 0)], ROW_EL[(eid, 4)]
        rng = lambda k: f"'Éléments'!${cols_e[k]}${r0}:${cols_e[k]}${r1}"      # noqa: E731
        ecrire(ws, r, "elem", cols_y, eid, "gsa", "0")
        ecrire(ws, r, "type", cols_y, e["type"], "gsa")
        ecrire(ws, r, "fam", cols_y, fam, "gsa", "0")
        ecrire(ws, r, "nom", cols_y, e["nom"], "gsa")
        ecrire(ws, r, "n1", cols_y, e["noeuds"][0], "gsa", "0")
        ecrire(ws, r, "n2", cols_y, e["noeuds"][1], "gsa", "0")
        ecrire(ws, r, "L", cols_y, e["longueur_m"], "gsa", "0.000")
        ecrire(ws, r, "ml", cols_y, "=" + sec("ml", r, f"$C{r}"), "lien", "0.0")
        ecrire(ws, r, "m", cols_y, f"={cols_y['L']}{r}*{cols_y['ml']}{r}", "calc", "#,##0.0")
        ecrire(ws, r, "pg", cols_y, f"=MATCH(MAX({rng('amp')}),{rng('amp')},0)", "calc", "0")
        for cle, src in [("Ng", "Nk"), ("Myg", "Myk"), ("Mzg", "Mzk")]:
            ecrire(ws, r, cle, cols_y, f"=INDEX({rng(src)},{cols_y['pg']}{r})", "lien", "#,##0.00")
        cf = v["classif"]
        for cle, k in [("ctw", "c_sur_tw"), ("ctf", "c_sur_tf"), ("eps", "epsilon"), ("sc", "sigma_comprime"), ("so", "sigma_oppose")]:
            ecrire(ws, r, cle, cols_y, cf[k], "pipe", fmt_de(cols_y, cle))
        c_cl = ecrire(ws, r, "cl", cols_y, v["classe"], "pipe", "0")
        if v["classe"] == 3:
            c_cl.font = f_(ORANGE, gras=True)
            c_cl.fill = fond("F8CBAD")
        ecrire(ws, r, "amp", cols_y, f"=MAX({rng('amp')})", "calc", "0.000")
        ecrire(ws, r, "ampe", cols_y, f"=MAX({rng('ampe')})", "calc", "0.000")
        fy = sec("fy", r, f"$C{r}")
        cl = f"{cols_y['cl']}{r}"
        ecrire(ws, r, "tc", cols_y, f'=IF({cl}=4,"REJETÉ",IF({cl}=3,{cols_y["ampe"]}{r},{cols_y["amp"]}{r})/{fy})', "calc", "0.0000")
        ecrire(ws, r, "tt", cols_y, f"=MAX({rng('ttors')})", "calc", "0.0000")
        ecrire(ws, r, "tcs", cols_y, f"=MAX({rng('tcis')})", "calc", "0.0000")
        ecrire(ws, r, "tr", cols_y, f"=MAX(IF(ISNUMBER({cols_y['tc']}{r}),{cols_y['tc']}{r},0),{cols_y['tt']}{r},{cols_y['tcs']}{r})", "calc", "0.0000")
        ecrire(ws, r, "st", cols_y, f'=IF({cl}=4,"{REJET}","OK")', "calc")
        ecrire(ws, r, "py", cols_y, v["retenu"]["taux"], "pipe", "0.0000")
        ecrire(ws, r, "ec", cols_y, f"=ABS({cols_y['tr']}{r}-{cols_y['py']}{r})", "calc", "0.0E+00")
    Y0, Y1 = LIGNE0, LIGNE0 + NE - 1
    # ---- bloc famille
    RF0 = Y1 + 5
    ws[f"A{RF0 - 2}"] = "ELU par famille — ce que lit l'évaluateur de l'étude (taux ELU de chaque famille)"
    ws[f"A{RF0 - 2}"].font = f_(gras=True, taille=11)
    entetes_f = ["Famille", "Désignation", "Nb éléments", "Masse (kg)", "Taux ELU — évaluateur", "Taux ELU — pipeline (Python)", "Écart"]
    for i, h in enumerate(entetes_f, start=1):
        c = ws.cell(row=RF0 - 1, column=i, value=h)
        c.font = f_(gras=True)
        c.fill = fond(FOND["res"])
        c.alignment = Alignment(wrap_text=True, horizontal="center")
    famC, stC, trC, mC = (f"${cols_y[k]}${Y0}:${cols_y[k]}${Y1}" for k in ("fam", "st", "tr", "m"))
    FAM_ELU = {}
    for f in range(1, 11):
        r = RF0 + f - 1
        FAM_ELU[f] = f"'ELU synthèse'!$E${r}"
        ws[f"A{r}"] = f
        ws[f"B{r}"] = f"F{f} {sections[f]['famille']}"
        ws[f"C{r}"] = f"=COUNTIF({famC},A{r})"
        ws[f"D{r}"] = f"=SUMIF({famC},A{r},{mC})"
        ws[f"E{r}"] = f'=IF(COUNTIFS({famC},A{r},{stC},"REJETÉ*")>0,"REJETÉ",_xlfn.MAXIFS({trC},{famC},A{r}))'
        rej = any(D["elu"][str(e["element"])]["combine_rejete"] for e in elements if e["famille"] == f)
        py = math.inf if rej else max(D["elu"][str(e["element"])]["retenu"]["taux"] for e in elements if e["famille"] == f)
        ws[f"F{r}"] = "REJETÉ (∞)" if rej else py
        ws[f"G{r}"] = f'=IF(ISNUMBER(E{r}),ABS(E{r}-F{r}),IF(E{r}="REJETÉ","accord","écart"))'
        for col in "ABCDEFG":
            ws[f"{col}{r}"].border = BORD
            ws[f"{col}{r}"].font = f_(ORANGE) if col == "F" else f_()
        ws[f"F{r}"].number_format = "0.0000"
        ws[f"E{r}"].number_format = "0.0000"
        ws[f"D{r}"].number_format = "#,##0.0"
        ws[f"G{r}"].number_format = "0.0E+00"
    ws[f"A{RF0 + 10}"] = "Masse totale (kg)"
    ws[f"A{RF0 + 10}"].font = f_(gras=True)
    ws[f"D{RF0 + 10}"] = f"=SUM(D{RF0}:D{RF0 + 9})"
    ws[f"D{RF0 + 10}"].font = f_(gras=True)
    ws[f"D{RF0 + 10}"].number_format = "#,##0.0"
    MASSE_TOT = f"'ELU synthèse'!$D${RF0 + 10}"
    MASSE_PY = sum(e["longueur_m"] * sections[e["famille"]]["masse_kg_m"] for e in elements)
    ws[f"F{RF0 + 10}"] = MASSE_PY
    ws[f"F{RF0 + 10}"].font = f_(ORANGE)
    ws[f"F{RF0 + 10}"].number_format = "#,##0.0"
    ws[f"E{RF0 + 10}"] = "masse Python (Σ L × kg/m) →"
    ws[f"E{RF0 + 10}"].font = f_(GRIS, italique=True)
    ws.column_dimensions["B"].width = 18

    # ================================================================== Stabilité
    cols_t = Colonnes([
        ("elem", "Élément", "", "id|Cas de stabilité (élément × position)", "0", 8),
        ("fam", "Famille", "", "id", "0", 8),
        ("pos", "Pos. n°", "", "id", "0", 6),
        ("pct", "Pos. %", "", "id", "0", 6),
        ("N", "N (kN)", "Éléments, >0 traction", "conv|Torseur de la case (lu dans « Éléments »)", "#,##0.00", 9),
        ("My", "My (kN·m)", "", "conv", "#,##0.00", 9),
        ("Mz", "Mz (kN·m)", "", "conv", "#,##0.00", 9),
        ("My0", "My début", "position 1 (0 %)", "conv|Diagramme de moment de l'élément (0 / 50 / 100 %)", "#,##0.00", 9),
        ("My50", "My milieu", "position 3 (50 %)", "conv", "#,##0.00", 9),
        ("My100", "My fin", "position 5 (100 %)", "conv", "#,##0.00", 9),
        ("Mz0", "Mz début", "", "conv", "#,##0.00", 9),
        ("Mz50", "Mz milieu", "", "conv", "#,##0.00", 9),
        ("Mz100", "Mz fin", "", "conv", "#,##0.00", 9),
        ("A", "A (mm²)", "Sections", "sect|Section (catalogue, mm)", "#,##0", 9),
        ("iy", "iy (mm)", "", "sect", "0.0", 7),
        ("iz", "iz (mm)", "", "sect", "0.0", 7),
        ("h", "h (mm)", "", "sect", "0.0", 7),
        ("Iz", "Iz (mm⁴)", "", "sect", "0.000E+00", 11),
        ("It", "It (mm⁴)", "", "sect", "0.000E+00", 11),
        ("Iw", "Iw (mm⁶)", "", "sect", "0.000E+00", 12),
        ("Wyel", "Wel,y (mm³)", "", "sect", "0.000E+00", 11),
        ("Wypl", "Wpl,y (mm³)", "", "sect", "0.000E+00", 11),
        ("Wzel", "Wel,z (mm³)", "", "sect", "0.000E+00", 11),
        ("Wzpl", "Wpl,z (mm³)", "", "sect", "0.000E+00", 11),
        ("ctw", "c/tw", "âme", "pipe|Classe de section EC3 §5.5 (valeurs du pipeline)", "0.00", 8),
        ("ctf", "c/tf", "semelle", "pipe", "0.00", 8),
        ("sc", "σ comprimée (MPa)", "N/A − My·(h/2−tf−r)/Iy", "pipe", "0.00", 10),
        ("so", "σ opposée (MPa)", "", "pipe", "0.00", 10),
        ("cam", "Classe âme", "", "pipe", "0", 7),
        ("cse", "Classe semelle", "", "pipe", "0", 7),
        ("cl", "Classe", "max(âme, semelle)", "pipe", "0", 7),
        ("Lcy", "Lfy (m)", "Paramètres", "etape|Flambement (EC3 6.3.1)", "0.00", 7),
        ("Lcz", "Lfz (m)", "", "etape", "0.00", 7),
        ("lam1", "λ1 = π√(E/fy)", "6.3.1.3(1)", "etape", "0.000", 9),
        ("ly", "λ̄y = Lfy/(iy λ1)", "", "etape", "0.0000", 10),
        ("lz", "λ̄z", "", "etape", "0.0000", 9),
        ("ay", "αy", "Sections", "etape", "0.00", 6),
        ("az", "αz", "", "etape", "0.00", 6),
        ("phy", "Φy = 0,5(1+α(λ̄−0,2)+λ̄²)", "[6.49]", "etape", "0.0000", 11),
        ("phz", "Φz", "", "etape", "0.0000", 9),
        ("chy", "χy = min(1/(Φ+√(Φ²−λ̄²)), 1)", "", "etape", "0.0000", 11),
        ("chz", "χz", "", "etape", "0.0000", 9),
        ("Nry", "Nb,Rd,y (kN) = χ A fy/γM1", "[6.47]", "etape", "#,##0.0", 11),
        ("Nrz", "Nb,Rd,z (kN)", "", "etape", "#,##0.0", 11),
        ("tfl", "Taux flambement", "0 si N>0 ; sinon |N|/min(Nb,Rd)", "res", "0.0000", 10),
        ("Ld", "Ldév (m)", "Paramètres", "etape|Déversement (EC3 6.3.2, méthode générale)", "0.00", 7),
        ("C1", "C1", "Annexe MCR §3.5 (pipeline)", "pipe", "0.0000", 8),
        ("C2", "C2", "Annexe MCR §3.5 (pipeline)", "pipe", "0.0000", 8),
        ("zg", "zg = h/2 (mm)", "charge en semelle sup.", "etape", "0.0", 8),
        ("Mcr", "Mcr (kN·m)", "Annexe F : C1π²EIz/(kL)²·[√((k/kw)²Iw/Iz+(kL)²GIt/(π²EIz)+(C2zg)²)−C2zg]", "etape", "#,##0.0", 12),
        ("Wy", "Wy (mm³) : Wpl si classe 1-2, Wel si 3", "", "etape", "0.000E+00", 11),
        ("llt", "λ̄LT = √(Wy fy/Mcr)", "[6.56]", "etape", "0.0000", 10),
        ("alt", "αLT", "", "etape", "0.00", 6),
        ("phl", "ΦLT", "", "etape", "0.0000", 9),
        ("chl", "χLT", "", "etape", "0.0000", 9),
        ("Mbr", "Mb,Rd (kN·m) = χLT Wy fy/γM1", "[6.55]", "etape", "#,##0.0", 11),
        ("Mym", "My max (kN·m)", "max des 3 points du diagramme", "etape", "#,##0.00", 10),
        ("tdv", "Taux déversement", "My max / Mb,Rd", "res", "0.0000", 10),
        ("ny", "n_y = |N|/Nb,Rd,y", "", "etape|Flexion composée [6.61] et [6.62] (Annexe B)", "0.0000", 9),
        ("nz", "n_z", "", "etape", "0.0000", 8),
        ("Cmy", "Cmy", "Tableau B.3 (pipeline)", "pipe", "0.0000", 8),
        ("Cmz", "Cmz", "Tableau B.3 (pipeline)", "pipe", "0.0000", 8),
        ("kyy", "kyy", "Tableau B.1 (pipeline)", "pipe", "0.0000", 8),
        ("kyz", "kyz", "", "pipe", "0.0000", 8),
        ("kzy", "kzy", "Tableau B.2 (pipeline)", "pipe", "0.0000", 8),
        ("kzz", "kzz", "Tableau B.1 (pipeline)", "pipe", "0.0000", 8),
        ("Wz", "Wz (mm³) : Wpl ou Wel", "", "etape", "0.000E+00", 11),
        ("Mzr", "Mz,Rd (kN·m)", "", "etape", "#,##0.0", 10),
        ("Mzm", "Mz max (kN·m)", "", "etape", "#,##0.00", 10),
        ("t61", "Taux [6.61] = ny + kyy·My/Mb,Rd + kyz·Mz/Mz,Rd", "0 si N>0", "res", "0.0000", 12),
        ("t62", "Taux [6.62] = nz + kzy·My/Mb,Rd + kzz·Mz/Mz,Rd", "0 si N>0", "res", "0.0000", 12),
        ("tau", "Taux de stabilité = max des 4", "", "res|Résultat", "0.0000", 11),
        ("cas", "Cas gouvernant", "", "res", "@", 18),
        ("py", "Taux — pipeline (Python)", "verifier_stabilite (non arrondi)", "pipe|Contrôle", "0.0000", 11),
        ("pyc", "Cas — pipeline", "", "pipe", "@", 18),
        ("ec", "Écart", "|Excel − pipeline|", "conv", "0.0E+00", 10),
    ])
    ws = ws_stab
    entetes(ws, cols_t, "Stabilité EC3 §6.3 par élément — familles F1 à F6 (membrures et montants), toutes positions",
            "Même calcul que `Evaluateur._stabilite_element` : chaque élément à ses 5 positions, diagramme de moment de l'élément, Lfy = Lfz = Ldév = 6 m, "
            "k = kw = 1. Orange = valeur du pipeline non reformulée ; une classe 4 est refusée (ligne grise).")
    ROW_T = {}
    cas_stab = [s for s in D["stab"]]
    for i, s in enumerate(cas_stab):
        r = LIGNE0 + i
        eid, fam, p = s["element"], s["famille"], s["pos"]
        ROW_T[(eid, p)] = r
        rr = lambda q, k, e_=eid: f"'Éléments'!${cols_e[k]}${ROW_EL[(e_, q)]}"      # noqa: E731
        c = lambda k: f"{cols_t[k]}{r}"                                           # noqa: E731
        ecrire(ws, r, "elem", cols_t, eid, "gsa", "0")
        ecrire(ws, r, "fam", cols_t, fam, "gsa", "0")
        ecrire(ws, r, "pos", cols_t, p + 1, "txt", "0")
        ecrire(ws, r, "pct", cols_t, 25 * p, "txt", "0")
        ecrire(ws, r, "N", cols_t, "=" + rr(p, "Nk"), "lien", "#,##0.00")
        ecrire(ws, r, "My", cols_t, "=" + rr(p, "Myk"), "lien", "#,##0.00")
        ecrire(ws, r, "Mz", cols_t, "=" + rr(p, "Mzk"), "lien", "#,##0.00")
        for cle, q, k in [("My0", 0, "Myk"), ("My50", 2, "Myk"), ("My100", 4, "Myk"),
                          ("Mz0", 0, "Mzk"), ("Mz50", 2, "Mzk"), ("Mz100", 4, "Mzk")]:
            ecrire(ws, r, cle, cols_t, "=" + rr(q, k), "lien", "#,##0.00")
        for cle, sc in [("A", "Ac"), ("iy", "iy"), ("iz", "iz"), ("h", "h"), ("Iz", "Izc"), ("It", "It"), ("Iw", "Iw"),
                        ("Wyel", "Wyelc"), ("Wypl", "Wyplc"), ("Wzel", "Wzelc"), ("Wzpl", "Wzplc")]:
            ecrire(ws, r, cle, cols_t, "=" + sec(sc, r, f"$B{r}"), "lien", fmt_de(cols_t, cle))
        cf = s["classif"]
        for cle, k in [("ctw", "c_sur_tw"), ("ctf", "c_sur_tf"), ("sc", "sigma_comprime"), ("so", "sigma_oppose")]:
            ecrire(ws, r, cle, cols_t, cf[k], "pipe", fmt_de(cols_t, cle))
        ecrire(ws, r, "cam", cols_t, s["classe_ame"], "pipe", "0")
        ecrire(ws, r, "cse", cols_t, s["classe_semelle"], "pipe", "0")
        c_cl = ecrire(ws, r, "cl", cols_t, s["classe"], "pipe", "0")
        if s["classe"] == 3:
            c_cl.font = f_(ORANGE, gras=True)
            c_cl.fill = fond("F8CBAD")
        if s["erreur"]:                                           # classe 4 : refuse
            for k in cols_t.idx:
                cell = ws[f"{cols_t[k]}{r}"]
                if cell.value is None:
                    cell.fill = fond(FOND["rejet"])
                    cell.border = BORD
            ecrire(ws, r, "tau", cols_t, REJET, "rejet")
            ecrire(ws, r, "cas", cols_t, "refusé : SectionClasse4", "rejet")
            ecrire(ws, r, "py", cols_t, REJET, "pipe")
            continue
        cl = c("cl")
        ecrire(ws, r, "Lcy", cols_t, f"={PAR['Lcr_y']}", "lien", "0.00")
        ecrire(ws, r, "Lcz", cols_t, f"={PAR['Lcr_z']}", "lien", "0.00")
        ecrire(ws, r, "lam1", cols_t, f"=PI()*SQRT({PAR['E']}/{PAR['fy']})", "calc", "0.000")
        ecrire(ws, r, "ly", cols_t, f"={c('Lcy')}*1000/({c('iy')}*{c('lam1')})", "calc", "0.0000")
        ecrire(ws, r, "lz", cols_t, f"={c('Lcz')}*1000/({c('iz')}*{c('lam1')})", "calc", "0.0000")
        ecrire(ws, r, "ay", cols_t, "=" + sec("ay", r, f"$B{r}"), "lien", "0.00")
        ecrire(ws, r, "az", cols_t, "=" + sec("az", r, f"$B{r}"), "lien", "0.00")
        for ph, ch, lam, al in (("phy", "chy", "ly", "ay"), ("phz", "chz", "lz", "az")):
            ecrire(ws, r, ph, cols_t, f"=0.5*(1+{c(al)}*({c(lam)}-0.2)+{c(lam)}^2)", "calc", "0.0000")
            ecrire(ws, r, ch, cols_t, f"=MIN(1/({c(ph)}+SQRT(MAX({c(ph)}^2-{c(lam)}^2,0))),1)", "calc", "0.0000")
        ecrire(ws, r, "Nry", cols_t, f"={c('chy')}*{c('A')}*{PAR['fy']}/{PAR['gM1']}/1000", "calc", "#,##0.0")
        ecrire(ws, r, "Nrz", cols_t, f"={c('chz')}*{c('A')}*{PAR['fy']}/{PAR['gM1']}/1000", "calc", "#,##0.0")
        ecrire(ws, r, "tfl", cols_t, f"=IF({c('N')}>0,0,ABS({c('N')})/MIN({c('Nry')},{c('Nrz')}))", "calc", "0.0000")
        ecrire(ws, r, "Ld", cols_t, f"={PAR['Ldev']}", "lien", "0.00")
        dv = s["deversement"]
        ecrire(ws, r, "C1", cols_t, dv["C1"], "pipe", "0.0000")
        ecrire(ws, r, "C2", cols_t, dv["C2"], "pipe", "0.0000")
        ecrire(ws, r, "zg", cols_t, f"={c('h')}/2", "calc", "0.0")
        Lmm = f"({c('Ld')}*1000)"
        kL = f"({PAR['k']}*{Lmm})"
        ecrire(ws, r, "Mcr", cols_t,
               f"={c('C1')}*PI()^2*{PAR['E']}*{c('Iz')}/{kL}^2*(SQRT(({PAR['k']}/{PAR['kw']})^2*{c('Iw')}/{c('Iz')}"
               f"+{kL}^2*{PAR['G']}*{c('It')}/(PI()^2*{PAR['E']}*{c('Iz')})+({c('C2')}*{c('zg')})^2)-{c('C2')}*{c('zg')})/1000000",
               "calc", "#,##0.0")
        ecrire(ws, r, "Wy", cols_t, f"=IF({cl}=3,{c('Wyel')},{c('Wypl')})", "calc", "0.000E+00")
        ecrire(ws, r, "llt", cols_t, f"=SQRT({c('Wy')}*{PAR['fy']}/({c('Mcr')}*1000000))", "calc", "0.0000")
        ecrire(ws, r, "alt", cols_t, "=" + sec("alt", r, f"$B{r}"), "lien", "0.00")
        ecrire(ws, r, "phl", cols_t, f"=0.5*(1+{c('alt')}*({c('llt')}-0.2)+{c('llt')}^2)", "calc", "0.0000")
        ecrire(ws, r, "chl", cols_t, f"=MIN(1/({c('phl')}+SQRT(MAX({c('phl')}^2-{c('llt')}^2,0))),1)", "calc", "0.0000")
        ecrire(ws, r, "Mbr", cols_t, f"={c('chl')}*{c('Wy')}*{PAR['fy']}/{PAR['gM1']}/1000000", "calc", "#,##0.0")
        ecrire(ws, r, "Mym", cols_t, f"=MAX(ABS({c('My0')}),ABS({c('My50')}),ABS({c('My100')}))", "calc", "#,##0.00")
        ecrire(ws, r, "tdv", cols_t, f"={c('Mym')}/{c('Mbr')}", "calc", "0.0000")
        ecrire(ws, r, "ny", cols_t, f"=ABS({c('N')})/{c('Nry')}", "calc", "0.0000")
        ecrire(ws, r, "nz", cols_t, f"=ABS({c('N')})/{c('Nrz')}", "calc", "0.0000")
        ecrire(ws, r, "Cmy", cols_t, s["Cmy"], "pipe", "0.0000")
        ecrire(ws, r, "Cmz", cols_t, s["Cmz"], "pipe", "0.0000")
        ecrire(ws, r, "kyy", cols_t, s["yy"]["kyy"], "pipe", "0.0000")
        ecrire(ws, r, "kyz", cols_t, s["yy"]["kyz"], "pipe", "0.0000")
        ecrire(ws, r, "kzy", cols_t, s["zz"]["kzy"], "pipe", "0.0000")
        ecrire(ws, r, "kzz", cols_t, s["zz"]["kzz"], "pipe", "0.0000")
        ecrire(ws, r, "Wz", cols_t, f"=IF({cl}=3,{c('Wzel')},{c('Wzpl')})", "calc", "0.000E+00")
        ecrire(ws, r, "Mzr", cols_t, f"={c('Wz')}*{PAR['fy']}/{PAR['gM1']}/1000000", "calc", "#,##0.0")
        ecrire(ws, r, "Mzm", cols_t, f"=MAX(ABS({c('Mz0')}),ABS({c('Mz50')}),ABS({c('Mz100')}))", "calc", "#,##0.00")
        ecrire(ws, r, "t61", cols_t, f"=IF({c('N')}>0,0,{c('ny')}+{c('kyy')}*{c('Mym')}/{c('Mbr')}+{c('kyz')}*{c('Mzm')}/{c('Mzr')})", "calc", "0.0000")
        ecrire(ws, r, "t62", cols_t, f"=IF({c('N')}>0,0,{c('nz')}+{c('kzy')}*{c('Mym')}/{c('Mbr')}+{c('kzz')}*{c('Mzm')}/{c('Mzr')})", "calc", "0.0000")
        ecrire(ws, r, "tau", cols_t, f"=MAX({c('tfl')},{c('tdv')},{c('t61')},{c('t62')})", "calc", "0.0000")
        ecrire(ws, r, "cas", cols_t,
               f'=IF({c("tau")}={c("tfl")},"Flambement",IF({c("tau")}={c("tdv")},"Déversement",'
               f'IF({c("tau")}={c("t61")},"Fléchi + comprimé yy","Fléchi + comprimé zz")))', "calc")
        ecrire(ws, r, "py", cols_t, s["taux"], "pipe", "0.0000")
        ecrire(ws, r, "pyc", cols_t, s["cas"], "pipe")
        ecrire(ws, r, "ec", cols_t, f"=ABS({c('tau')}-{c('py')})", "calc", "0.0E+00")
    T0, T1 = LIGNE0, LIGNE0 + len(cas_stab) - 1
    RT0 = T1 + 5
    ws[f"A{RT0 - 2}"] = "Stabilité par famille — ce que lit l'évaluateur (max des éléments et des positions ; REJETÉ si un cas est de classe 4)"
    ws[f"A{RT0 - 2}"].font = f_(gras=True, taille=11)
    for i, h in enumerate(["Famille", "Désignation", "Nb cas", "Nb cas rejetés", "Taux stabilité — évaluateur", "Taux — pipeline (Python)", "Écart"], start=1):
        cc = ws.cell(row=RT0 - 1, column=i, value=h)
        cc.font = f_(gras=True)
        cc.fill = fond(FOND["res"])
        cc.alignment = Alignment(wrap_text=True, horizontal="center")
    famT, tauT = f"${cols_t['fam']}${T0}:${cols_t['fam']}${T1}", f"${cols_t['tau']}${T0}:${cols_t['tau']}${T1}"
    FAM_STAB = {}
    for f in range(1, 7):
        r = RT0 + f - 1
        FAM_STAB[f] = f"'Stabilité'!$E${r}"
        ws[f"A{r}"] = f
        ws[f"B{r}"] = f"F{f} {sections[f]['famille']}"
        ws[f"C{r}"] = f"=COUNTIF({famT},A{r})"
        ws[f"D{r}"] = f'=COUNTIFS({famT},A{r},{tauT},"REJETÉ*")'
        ws[f"E{r}"] = f'=IF(D{r}>0,"REJETÉ",_xlfn.MAXIFS({tauT},{famT},A{r}))'
        cas_f = [s for s in cas_stab if s["famille"] == f]
        rej = any(s["erreur"] for s in cas_f)
        ws[f"F{r}"] = "REJETÉ (erreur)" if rej else max(s["taux"] for s in cas_f)
        ws[f"G{r}"] = f'=IF(ISNUMBER(E{r}),ABS(E{r}-F{r}),IF(E{r}="REJETÉ","accord","écart"))'
        for col in "ABCDEFG":
            ws[f"{col}{r}"].border = BORD
            ws[f"{col}{r}"].font = f_(ORANGE) if col == "F" else f_()
        ws[f"E{r}"].number_format = "0.0000"
        ws[f"F{r}"].number_format = "0.0000"
        ws[f"G{r}"].number_format = "0.0E+00"

    # ================================================================== ELS
    ws = ws_els
    ws["A1"] = "ELS — déplacements des nœuds (combinaison C1) et critère ELS_glob_1"
    ws["A1"].font = f_(gras=True, taille=13)
    ws["A2"] = ("Le pipeline lit Ux, Uy, Uz de TOUS les nœuds (`deplacements_noeuds_par_permutation`), puis retient |Uz| des nœuds portant le nom ELS_glob_1. "
                "Seul le nœud 5 porte ce nom. Réactions : contrôle d'équilibre.")
    ws["A2"].font = f_(GRIS, italique=True)
    hd = ["Nœud", "x (m)", "y (m)", "z (m)", "Nom GSA", "Ddl bloqués", "Ux (m)", "Uy (m)", "Uz (m)", "Ux (mm)", "Uy (mm)", "Uz (mm)",
          "|Uz| (mm)", "Nœud du critère ELS_glob_1 (1/0)", "Réaction Fx (N)", "Réaction Fz (N)", "Réaction Myy (N·m)"]
    bandes = {1: "Nœuds (GSA)", 7: "Déplacements lus dans GSA", 10: "Conversion et critère", 15: "Réactions d'appui (GSA)"}
    for i, h in enumerate(hd, start=1):
        c = ws.cell(row=5, column=i, value=h)
        c.font = f_(gras=True)
        c.fill = fond(FOND["gsa"] if i in (7, 8, 9, 15, 16, 17) else FOND["conv"])
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
        c.border = BORD
        ws.column_dimensions[L(i)].width = 13
    for col, t in bandes.items():
        ws.cell(row=4, column=col, value=t).font = f_(gras=True, taille=9)
    ws.row_dimensions[5].height = 45
    N0 = LIGNE0 - 1
    for i, n in enumerate(D["noeuds"]):
        r = N0 + i
        ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"], ws[f"E{r}"] = n["node"], n["x"], n["y"], n["z"], n["nom"]
        ws[f"F{r}"] = " ".join(nm for nm, v in zip(["X", "Y", "Z", "XX", "YY", "ZZ"], n["appui"]) if v)
        ws[f"G{r}"], ws[f"H{r}"], ws[f"I{r}"] = n["Ux_m"], n["Uy_m"], n["Uz_m"]
        ws[f"J{r}"], ws[f"K{r}"], ws[f"L{r}"] = f"=G{r}*1000", f"=H{r}*1000", f"=I{r}*1000"
        ws[f"M{r}"] = f"=ABS(L{r})"
        ws[f"N{r}"] = f'=IF(E{r}="ELS_glob_1",1,0)'
        ws[f"O{r}"], ws[f"P{r}"], ws[f"Q{r}"] = n["Fx"], n["Fz"], n["Myy"]
        for col in range(1, 18):
            cell = ws.cell(row=r, column=col)
            cell.border = BORD
            cell.font = f_(BLEU) if col in (1, 2, 3, 4, 5, 6, 7, 8, 9, 15, 16, 17) else f_()
        for col in "GHI":
            ws[f"{col}{r}"].number_format = "0.000000E+00"
        for col in "JKLM":
            ws[f"{col}{r}"].number_format = "0.0000"
        for col in "OPQ":
            ws[f"{col}{r}"].number_format = "#,##0.0"
    NL = N0 + len(D["noeuds"]) - 1
    rb = NL + 3
    ws[f"A{rb}"] = "Critère ELS_glob_1"
    ws[f"A{rb}"].font = f_(gras=True, taille=11)
    lig = [
        ("Direction comparée", "z", None, "texte"),
        ("Limite (mm) = portée / dénominateur", f"={PAR['portee']}/{PAR['denom_els']}", "0.000", "calc"),
        ("Valeur = max |Uz| des nœuds du critère (mm)", f"=SUMPRODUCT(MAX(N{N0}:N{NL}*M{N0}:M{NL}))", "0.0000", "calc"),
        ("Taux ELS = valeur / limite", None, "0.000000", "calc"),
        ("Valeur — pipeline (arrondie à 3 décimales, mm)", D["els"]["valeur_mm"], "0.000", "pipe"),
        ("Taux — pipeline (arrondi à 4 décimales)", D["els"]["taux"], "0.0000", "pipe"),
        ("Écart de taux (Excel − pipeline) : arrondi du pipeline", None, "0.0E+00", "calc"),
    ]
    for i, (lib, val, fm, kind) in enumerate(lig):
        r = rb + 1 + i
        ws[f"A{r}"] = lib
        ws[f"A{r}"].font = f_()
        ws[f"E{r}"] = val
        ws[f"E{r}"].font = f_(ORANGE) if kind == "pipe" else f_()
        if kind == "pipe":
            ws[f"E{r}"].fill = fond("FFF2CC")
        if fm:
            ws[f"E{r}"].number_format = fm
    ws[f"E{rb + 4}"] = f"=E{rb + 3}/E{rb + 2}"
    ws[f"E{rb + 7}"] = f"=ABS(E{rb + 4}-E{rb + 6})"
    ELS_TAUX = f"'ELS'!$E${rb + 4}"
    ELS_VAL = f"'ELS'!$E${rb + 3}"
    rc = rb + 10
    ws[f"A{rc}"] = "Contrôle d'équilibre vertical"
    ws[f"A{rc}"].font = f_(gras=True, taille=11)
    q = -D["charges"][0]["valeur"] / 1000.0
    ws[f"A{rc + 1}"], ws[f"E{rc + 1}"] = "q (kN/m) — GSA : −20 000 N/m suivant Z, membrure sup.", q
    ws[f"E{rc + 1}"].font = f_(BLEU)
    ws[f"A{rc + 2}"], ws[f"E{rc + 2}"] = "Longueur chargée (m) = somme des éléments de la famille 1", \
        f"=SUMIF('ELU synthèse'!$C${Y0}:$C${Y1},1,'ELU synthèse'!$G${Y0}:$G${Y1})"
    ws[f"A{rc + 3}"], ws[f"E{rc + 3}"] = "Charge totale q × L (kN)", f"=E{rc + 1}*E{rc + 2}"
    ws[f"A{rc + 4}"], ws[f"E{rc + 4}"] = "Σ réactions Fz (kN)", f"=SUM(P{N0}:P{NL})/1000"
    ws[f"A{rc + 5}"], ws[f"E{rc + 5}"] = "Écart (kN)", f"=E{rc + 4}-E{rc + 3}"
    ws[f"A{rc + 6}"], ws[f"E{rc + 6}"] = "Σ réactions Fx (kN) — doit être nul", f"=SUM(O{N0}:O{NL})/1000"
    for i in range(1, 7):
        ws[f"A{rc + i}"].font = f_()
        if i > 1:
            ws[f"E{rc + i}"].font = f_()
        ws[f"E{rc + i}"].number_format = "#,##0.000"
    ws.column_dimensions["A"].width = 24
    ws.freeze_panes = "B6"

    # ================================================================== Coût
    ws = ws_cout
    ws["A1"] = f"Fonction coût — treillis Pratt, {LIBELLE}"
    ws["A1"].font = f_(gras=True, taille=13)
    ws["A2"] = ("coût = masse × (1 + a·K)^b × (1 + a_ELS·K_ELS)^b_ELS ; K = Σ coef·max(0, taux−1)^exposant sur l'ELU (10 familles) et la stabilité par barre "
                "(6 familles) ; K_ELS sur la flèche. Tous les paramètres valent 1 (Paramètres). Un taux REJETÉ vaut ∞ pour le pipeline (cout.py : inf).")
    ws["A2"].font = f_(GRIS, italique=True)
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[2].height = 42
    ws.merge_cells("A2:K2")
    hd = ["N°", "Critère", "Groupe", "Source du taux", "Taux (lien)", "Statut", "Seuil", "Dépassement = max(0, taux − seuil)",
          "Coefficient", "Exposant", "Pénalité = coef × dépassement^exposant", "Taux — pipeline (Python)" + (" / évaluateur GSA" if D["reference_evaluateur"] else ""), "Écart"]
    for i, h in enumerate(hd, start=1):
        c = ws.cell(row=4, column=i, value=h)
        c.font = f_(gras=True)
        c.fill = fond(FOND["res"])
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
        c.border = BORD
    ws.row_dimensions[4].height = 55
    ref = D["reference_evaluateur"]
    from math import inf  # noqa: E402
    py_elu, py_stab = [], []
    for f in range(1, 11):
        rej = any(D["elu"][str(e["element"])]["combine_rejete"] for e in elements if e["famille"] == f)
        py_elu.append(inf if rej else max(D["elu"][str(e["element"])]["retenu"]["taux"] for e in elements if e["famille"] == f))
    for f in range(1, 7):
        cas_f = [s_ for s_ in cas_stab if s_["famille"] == f]
        py_stab.append(inf if any(s_["erreur"] for s_ in cas_f) else max(s_["taux"] for s_ in cas_f))
    rows_c = []
    for f in range(1, 11):
        rows_c.append((f"ELU F{f} {sections[f]['famille']}", "ELU", "ELU synthèse (famille)", FAM_ELU[f], f"elu_F{f}"))
    for f in range(1, 7):
        rows_c.append((f"Stabilité F{f} {sections[f]['famille']}", "stab", "Stabilité (famille)", FAM_STAB[f], f"stab_F{f}"))
    rows_c.append(("ELS : flèche du nœud 5 / 160 mm", "ELS", "ELS", ELS_TAUX, "els_1"))
    C0 = 5
    for i, (nom, grp, src, lien, cle) in enumerate(rows_c):
        r = C0 + i
        ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"] = i + 1, nom, grp, src
        ws[f"E{r}"] = f"={lien}"
        ws[f"E{r}"].font = f_(VERT)
        ws[f"F{r}"] = f'=IF(ISNUMBER(E{r}),"OK","REJETÉ")'
        ws[f"G{r}"] = 1
        ws[f"G{r}"].font = f_(BLEU)
        ws[f"H{r}"] = f'=IF(F{r}="OK",MAX(0,E{r}-G{r}),"∞")'
        pc, pe = {"ELU": ("coef_elu", "exposant_elu"), "stab": ("coef_stab", "exposant_stab"), "ELS": ("coef_els", "exposant_els")}[grp]
        ws[f"I{r}"] = f"={PAR[pc]}"
        ws[f"I{r}"].font = f_(VERT)
        ws[f"J{r}"] = f"={PAR[pe]}"
        ws[f"J{r}"].font = f_(VERT)
        ws[f"K{r}"] = f'=IF(F{r}="OK",I{r}*H{r}^J{r},"∞")'
        if ref is not None:
            valeur_py = ref[cle]
        elif cle.startswith("elu_F"):
            valeur_py = py_elu[int(cle[5:]) - 1]
        elif cle.startswith("stab_F"):
            valeur_py = py_stab[int(cle[6:]) - 1]
        else:
            valeur_py = D["els"]["taux"]
        ws[f"L{r}"] = "∞ (rejeté)" if valeur_py == inf else valeur_py
        ws[f"L{r}"].font = f_(ORANGE)
        ws[f"L{r}"].fill = fond("FFF2CC")
        ws[f"M{r}"] = (f'=IF(AND(ISNUMBER(E{r}),ISNUMBER(L{r})),ABS(E{r}-L{r}),'
                       f'IF(AND(NOT(ISNUMBER(E{r})),NOT(ISNUMBER(L{r}))),"accord (∞)","ÉCART"))')
        for col in "ABCDEFGHIJKLM":
            ws[f"{col}{r}"].border = BORD
            if ws[f"{col}{r}"].font.name != ARIAL:
                ws[f"{col}{r}"].font = f_()
        for col in "EGHIJKL":
            ws[f"{col}{r}"].number_format = "0.0000"
        ws[f"M{r}"].number_format = "0.0E+00"
    C1_ = C0 + len(rows_c) - 1
    ELU_R = f"K{C0}:K{C0 + 9}"
    STAB_R = f"K{C0 + 10}:K{C0 + 15}"
    ELS_R = f"K{C1_}"
    rk = C1_ + 3
    ws[f"A{rk - 1}"] = "Assemblage"
    ws[f"A{rk - 1}"].font = f_(gras=True, taille=11)
    bloc = [
        ("K = Σ pénalités ELU + stabilité (∞ si un taux est rejeté)", f'=IF(COUNTIF(K{C0}:K{C0 + 15},"∞")>0,"∞",SUM(K{C0}:K{C0 + 15}))', "0.0000"),
        ("K_ELS = Σ pénalités ELS", f'=IF(COUNTIF({ELS_R},"∞")>0,"∞",SUM({ELS_R}))', "0.0000"),
        ("Masse réelle (kg) = Σ L × masse linéique (ELU synthèse)", f"={MASSE_TOT}", "#,##0.0"),
        ("Facteur (1 + a·K)^b", f'=IF(E{rk}="∞","∞",(1+{PAR["a"]}*E{rk})^{PAR["b"]})', "0.0000"),
        ("Facteur (1 + a_ELS·K_ELS)^b_ELS", f'=IF(E{rk + 1}="∞","∞",(1+{PAR["a_els"]}*E{rk + 1})^{PAR["b_els"]})', "0.0000"),
        ("COÛT (kg-équivalent)", f'=IF(OR(E{rk + 3}="∞",E{rk + 4}="∞"),"∞ — design rejeté",E{rk + 2}*E{rk + 3}*E{rk + 4})', "#,##0.00"),
    ]
    for i, (lib, formule, fm) in enumerate(bloc):
        r = rk + i
        ws[f"B{r}"] = lib
        ws[f"B{r}"].font = f_(gras=(i == 5))
        ws[f"E{r}"] = formule
        ws[f"E{r}"].font = f_(gras=(i == 5))
        ws[f"E{r}"].number_format = fm
        ws[f"E{r}"].border = BORD
    ws.cell(row=rk + 5, column=5).fill = fond("D9E1F2")
    # ---- partie numerique + reference python
    rp = rk + 8
    ws[f"A{rp - 1}"] = "Information : partie numérique, hors critères rejetés (NON calculée par le pipeline)"
    ws[f"A{rp - 1}"].font = f_(gras=True, taille=11)
    ws[f"B{rp}"], ws[f"E{rp}"] = "K partiel = Σ pénalités des critères non rejetés", f"=SUM(K{C0}:K{C0 + 15})"
    ws[f"B{rp + 1}"], ws[f"E{rp + 1}"] = "Nombre de critères rejetés (∞)", f'=COUNTIF(F{C0}:F{C1_},"REJETÉ")'
    ws[f"B{rp + 2}"], ws[f"E{rp + 2}"] = "Nombre de critères en dépassement (taux > 1)", f'=COUNTIF(H{C0}:H{C1_},">0")'
    for i in range(3):
        ws[f"B{rp + i}"].font = f_()
        ws[f"E{rp + i}"].font = f_()
        ws[f"E{rp + i}"].border = BORD
    ws[f"E{rp}"].number_format = "0.0000"
    rr_ = rp + 5
    ws[f"A{rr_ - 1}"] = "Contrôle : fonction cout.py du projet (Python)"
    ws[f"A{rr_ - 1}"].font = f_(gras=True, taille=11)
    sys.path.insert(0, str(ICI.parent))
    import modele as mo                                                          # noqa: E402
    from commun.opti.cout import cout_configuration                              # noqa: E402
    taux_elu, taux_stab = py_elu, py_stab
    res_py = cout_configuration(MASSE_PY, taux_elu, taux_stab, [D["els"]["taux"]], mo.PARAMS_COUT)
    def txt(v):
        return "∞ (inf)" if v == inf else v
    ws[f"B{rr_}"], ws[f"E{rr_}"] = "cout_configuration : K", txt(res_py["K"])
    ws[f"B{rr_ + 1}"], ws[f"E{rr_ + 1}"] = "cout_configuration : K_ELS", txt(res_py["K_ELS"])
    ws[f"B{rr_ + 2}"], ws[f"E{rr_ + 2}"] = "cout_configuration : coût (kg)", txt(res_py["cout_kg"])
    ws[f"B{rr_ + 3}"], ws[f"E{rr_ + 3}"] = "Évaluateur de l'étude (GSA) : coût (kg)", ref["cout_kg"] if ref else "non calculable (classe 4)"
    ws[f"B{rr_ + 4}"], ws[f"E{rr_ + 4}"] = "Écart Excel − cout.py", \
        f'=IF(AND(ISNUMBER(E{rk + 5}),ISNUMBER(E{rr_ + 2})),E{rk + 5}-E{rr_ + 2},IF(AND(LEFT(E{rk + 5},1)="∞",LEFT(E{rr_ + 2},1)="∞"),"accord (∞ = ∞)","ÉCART"))'
    for i in range(5):
        ws[f"B{rr_ + i}"].font = f_()
        ws[f"E{rr_ + i}"].font = f_(ORANGE) if i < 4 else f_()
        ws[f"E{rr_ + i}"].border = BORD
    for i in (0, 1, 2, 3):
        ws[f"E{rr_ + i}"].number_format = "#,##0.0000"
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 40
    for col, w in zip("CDEFGHIJKLM", [8, 24, 14, 10, 7, 16, 11, 9, 16, 22, 12]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "C5"

    # ================================================================== Stab chaîne (info)
    ws = ws_chaine
    ws["A1"] = "Critères de stabilité de chaîne instab_bar_X de l'appli — INFORMATIF, non utilisés par l'étude"
    ws["A1"].font = f_(gras=True, taille=13)
    ws["A2"] = ("L'appli vérifie un membre physique de 48 m (chaîne d'éléments) en lisant My/Mz seulement à 0, L/2 et L de la chaîne entière. "
                "L'étude vérifie à la place chaque élément de 6 m (onglet Stabilité), parce que ce diagramme à 3 points manque les moments intermédiaires.")
    ws["A2"].font = f_(GRIS, italique=True)
    for i, h in enumerate(["Critère", "Éléments (chaîne)", "Longueur (m)", "Lfy / Lfz / Ldév (m)", "Classe", "Taux — appli (chaîne)", "Cas gouvernant",
                           "C1", "C2", "Taux max par élément — étude", "Rapport chaîne / éléments"], start=1):
        c = ws.cell(row=4, column=i, value=h)
        c.font = f_(gras=True)
        c.fill = fond(FOND["res"])
        c.alignment = Alignment(wrap_text=True, horizontal="center")
        ws.column_dimensions[L(i)].width = 20
    ws.row_dimensions[4].height = 40
    for i, ch in enumerate(D["chaine"]):
        r = 5 + i
        num = int(ch["nom"].split("_")[-1])
        ws[f"A{r}"] = ch["nom"]
        ws[f"B{r}"] = " ".join(str(x) for x in ch["elements"])
        ws[f"C{r}"] = ch["longueur_m"]
        ws[f"D{r}"] = f"{ch['longueur_flambement_y_m']} / {ch['longueur_flambement_z_m']} / {ch['longueur_deversement_m']}"
        ws[f"E{r}"], ws[f"F{r}"], ws[f"G{r}"], ws[f"H{r}"], ws[f"I{r}"] = ch["classe"], ch["taux_stabilite"], ch["cas"], ch["C1"], ch["C2"]
        ws[f"J{r}"] = f"={FAM_STAB[num]}"
        ws[f"K{r}"] = f"=F{r}/J{r}"
        for col in "ABCDEFGHIJK":
            ws[f"{col}{r}"].border = BORD
            ws[f"{col}{r}"].font = f_(ORANGE) if col in "EFGHI" else (f_(VERT) if col == "J" else f_())
        for col in "FHIJK":
            ws[f"{col}{r}"].number_format = "0.0000"
    ws.column_dimensions["B"].width = 34

    # ================================================================== Lisez-moi
    ws = ws_lisez
    ws.column_dimensions["A"].width = 130
    rejets_elu = sorted({e["famille"] for e in elements if D["elu"][str(e["element"])]["combine_rejete"]})
    nb_rej = sum(1 for s in cas_stab if s["erreur"])
    texte = [
        (f"Classeur de vérification — treillis Pratt, {LIBELLE}", "titre"),
        (f"Modèle {meta['modele']}, combinaison {meta['combinaison']} (« ELU » = A1), nuance {meta['nuance']}, généré le {meta['date']}. "
         "Chaque nombre vient de GSA (bleu) ou d'une formule Excel (noir) ; les valeurs du pipeline sont en orange pour comparaison.", ""),
        ("", ""),
        ("Ordre des onglets", "h"),
        ("1. Éléments : efforts GSA des 31 éléments à 5 positions, puis toutes les étapes des contraintes ELU (combiné plastique, combiné élastique, torsion, cisaillement).", ""),
        ("2. Coût : la fonction coût cout.py rejouée en formules (12 paramètres = 1), avec le contrôle par la fonction Python du projet.", ""),
        ("3. ELU synthèse : par élément, case gouvernante, classe EC3 §5.5, taux des trois critères ; par famille, ce que lit l'évaluateur ; masses.", ""),
        ("4. Stabilité : EC3 §6.3 par élément (F1 à F6), à chaque position — classe, flambement, déversement, [6.61]/[6.62], chaque étape en colonne.", ""),
        ("5. ELS : déplacements de tous les nœuds, critère ELS_glob_1, réactions d'appui et équilibre vertical.", ""),
        ("6. Sections : propriétés GSA et catalogue, avec le contrôle GSA ↔ catalogue (rapports = 1).", ""),
        ("7. Paramètres : constantes (E, G, longueurs de flambement, limite de flèche, paramètres de coût, facteurs α).", ""),
        ("8. Stab chaîne (info) : critère de chaîne instab_bar_X de l'appli, non utilisé par l'étude.", ""),
        ("", ""),
        ("Code couleur", "h"),
        ("Police bleue : donnée lue dans GSA ou paramètre saisi. Police noire : formule Excel. Police verte : lien vers un autre onglet.", ""),
        ("Police orange sur fond jaune : valeur du pipeline non reformulée dans Excel (classe de section, C1/C2, Cm, k de l'Annexe B, ou valeur de comparaison).", ""),
        ("Fond gris : cas refusé par le pipeline (classe 4).", ""),
        ("", ""),
        ("Comment vérifier ce que je lis dans GSA", "h"),
        ("Dans GSA, afficher les efforts et moments des éléments 1D pour la combinaison C1, avec 5 positions par élément (0, 25, 50, 75, 100 % depuis le premier nœud de l'élément). "
         "Les colonnes N, Fy, Fz, Mxx, My, Mz de l'onglet Éléments doivent retrouver ces valeurs, avec N > 0 = traction.", ""),
        ("Déplacements : afficher les déplacements nodaux de C1, nœud 5, composante Uz. Sections : propriétés de la section GSA correspondante.", ""),
        ("Équilibre : l'onglet ELS compare la somme des réactions verticales à la charge totale q × L = 960 kN (écart de l'ordre du millième de newton).", ""),
        ("", ""),
        ("Ce que le classeur recalcule (formules) et ce qu'il reprend du pipeline (orange)", "h"),
        ("Formules : contraintes combinées, torsion, cisaillement, taux ELU ; élancements, χ, Nb,Rd, Mcr (Annexe F), χLT, Mb,Rd, taux de flambement, de déversement, [6.61], [6.62] ; "
         "flèche ; masse ; pénalités, K, K_ELS, coût.", ""),
        ("Valeurs du pipeline : classe de section (tableau 5.2), C1 et C2 (formules analytiques §3.5 de l'Annexe MCR), Cmy/Cmz (tableau B.3), kyy/kyz/kzy/kzz (tableaux B.1 et B.2). "
         "Leurs intermédiaires (c/t, σ comprimée, σ opposée) sont affichés pour un contrôle à la main.", ""),
        ("", ""),
        ("Résultats pour cette configuration", "h"),
    ]
    if rejets_elu:
        texte += [
            (f"IPE600 est de CLASSE 4 en compression : c/tw de l'âme = 42,83, limite de la classe 3 en compression pure = 42·ε = 42 (S235). "
             f"Les familles {', '.join('F' + str(f) for f in rejets_elu)} (montants, toujours comprimés) sont donc de classe 4.", ""),
            ("ELU : le critère combiné de ces barres est rejeté (pas de module efficace EN 1993-1-5 dans le pipeline). L'évaluateur de l'étude donne alors ∞ pour ces familles. "
             "Attention : l'appli retient dans ce cas le max de la torsion et du cisaillement, soit un taux quasi nul (0,00) — défaut identifié, une tâche de correction est proposée.", ""),
            (f"Stabilité : {nb_rej} cas sur {len(cas_stab)} (les 7 montants × 5 positions) sont refusés (SectionClasse4). Les membrures F1 et F2 sont vérifiées.", ""),
            ("Coût : ∞ pour le pipeline — l'IPE600 partout n'est pas évaluable. L'onglet Coût montre toutefois le mécanisme et la partie numérique. "
             "Pour exercer la pénalité sur des chiffres, voir le classeur compagnon IPE300 (même structure, tous les cas calculables).", ""),
        ]
    if not rejets_elu:
        from collections import Counter
        cl_elu = Counter(D["elu"][str(e["element"])]["classe"] for e in elements)
        cl_stab = Counter(x["classe"] for x in cas_stab)
        el3 = sorted(e["element"] for e in elements if D["elu"][str(e["element"])]["classe"] == 3)
        n_exc = sum(1 for t in py_elu + py_stab + [D["els"]["taux"]] if t != math.inf and t > 1)
        texte += [
            ("Aucune section de classe 4 : tous les cas ELU et de stabilité sont calculables et comparés à l'évaluateur de l'étude (GSA).", ""),
            (f"Classes de section rencontrées — ELU, par élément : classe 1 : {cl_elu.get(1, 0)}, classe 2 : {cl_elu.get(2, 0)}, classe 3 : {cl_elu.get(3, 0)} ; "
             f"stabilité, par cas (élément × position) : classe 1 : {cl_stab.get(1, 0)}, classe 2 : {cl_stab.get(2, 0)}, classe 3 : {cl_stab.get(3, 0)}.", ""),
        ]
        if el3:
            texte += [
                (f"Classe 3 (cellules en orange foncé) : éléments {', '.join(str(x) for x in el3)} à l'ELU. Une section de classe 3 est vérifiée avec le module ÉLASTIQUE : "
                 "à l'ELU, le taux combiné prend la colonne « max amp Wel » de « ELU synthèse » (au lieu de « max amp Wpl ») ; en stabilité, Wy et Wz (colonnes « Wy », « Wz ») "
                 "valent Wel, et les facteurs kij du tableau B.1 passent à leur ligne « classe 3 ».", ""),
            ]
        if n_exc == 0:
            texte += [("Aucun critère n'est en dépassement : toutes les pénalités sont nulles et le coût est égal à la masse.", "")]
        else:
            texte += [(f"{n_exc} critère(s) en dépassement (taux > 1) : ils sont pénalisés dans l'onglet Coût, qui retombe sur le coût de l'évaluateur de l'étude.", "")]
    texte += [
        ("", ""),
        ("Points d'attention connus", "h"),
        ("ELS : le pipeline arrondit la valeur à 3 décimales (mm) et le taux à 4 décimales ; Excel garde la valeur exacte. L'écart est affiché.", ""),
        ("E : GSA porte E = 200 GPa, le moteur de stabilité EC3 prend 210 GPa (Paramètres). Cela ne change pas les efforts (E uniforme), seulement la flèche et les taux de flambement.", ""),
        ("Stabilité de chaîne : non utilisée (voir l'onglet dédié) ; l'étude vérifie chaque élément de 6 m.", ""),
        ("Une seule combinaison (C1) existe dans le modèle : elle sert d'ELU et d'ELS, sans coefficient de pondération.", ""),
    ]
    for i, (t, kind) in enumerate(texte, start=1):
        c = ws.cell(row=i, column=1, value=t)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        c.font = f_(gras=kind in ("titre", "h"), taille=13 if kind == "titre" else (11 if kind == "h" else 10))

    chemin = ICI / f"verification_{meta['profil']}.xlsx"
    wb.save(chemin)
    print("ecrit :", chemin)


if __name__ == "__main__":
    main()
