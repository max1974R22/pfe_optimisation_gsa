# -*- coding: utf-8 -*-
"""
Formules du PPT v7 en images PNG (mathtext, police Computer Modern, fond
transparent), dans resultats/figures/formules/ :

  probleme.png       le probleme condense (masse, taux <= 1)
  cout.png           la fonction cout calibree
  elu.png            taux ELU de section (EC3 §6.2)
  flambement.png     flambement et deversement (EC3 §6.3.1-6.3.2)
  interaction.png    interaction flexion-compression (EC3 §6.3.3)
  els.png            taux ELS et version publiee du 10 barres

    python formules.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SORTIE = Path(__file__).resolve().parent / "resultats" / "figures" / "formules"
plt.rcParams.update({"mathtext.fontset": "cm", "font.family": "serif"})

FORMULES = {
    "probleme": [
        r"$\min_{\mu\,\in\,\mathcal{C}_1\times\cdots\times\mathcal{C}_G}\ M(\mu)=\sum_{g=1}^{G}\mu_g\,L_g$",
        r"$\mathrm{s.c.}\quad \mathbf{K}(\mu)\,\mathbf{u}=\mathbf{f}$",
        r"$\qquad\ \ \tau^{ELU}_{e}(\mu)\leq 1,\quad \tau^{stab}_{e}(\mu)\leq 1\qquad \forall\,e$",
        r"$\qquad\ \ \tau^{memb}_{j}(\mu)\leq 1\qquad\qquad\qquad\quad\ \forall\,j$",
        r"$\qquad\ \ \tau^{ELS}_{n}(\mu)\leq 1\qquad\qquad\qquad\quad\ \ \forall\,n$",
    ],
    "cout": [
        r"$\Phi(\mu)=M(\mu)\,\left(1+a\,K\right)^{b}\,\left(1+a_{ELS}\,K_{ELS}\right)^{b_{ELS}}$",
        r"$K=\sum_{e}\ \sum_{c\,\in\,\{ELU,\,stab\}}\langle\tau^{c}_{e}-1\rangle_{+}+\sum_{j}\langle\tau^{memb}_{j}-1\rangle_{+}"
        r"\qquad K_{ELS}=\sum_{n}\langle\tau^{ELS}_{n}-1\rangle_{+}$",
        r"$a=a_{ELS}=10,\quad b=b_{ELS}=1\qquad \langle x\rangle_{+}=\max(0,x)$",
    ],
    "elu": [
        r"$\tau^{ELU}_{e}=\max_{\mathrm{positions}}\ \max\left(\tau_{\sigma},\ \tau_{V},\ \tau_{T}\right)\qquad (\gamma_{M0}=1)$",
        r"$\tau_{\sigma}=\frac{1}{f_y}\left(\frac{|N_{Ed}|}{A}+\frac{|M_{y,Ed}|}{W_y}+\frac{|M_{z,Ed}|}{W_z}\right)"
        r"\qquad W=W_{pl}\ \mathrm{(classes\ 1\!-\!2)},\ W_{el}\ \mathrm{(classe\ 3)}$",
        r"$\tau_{V}=\max\left(\frac{|V_{z,Ed}|}{A_{vz}\,f_y/\sqrt{3}},\ \frac{|V_{y,Ed}|}{A_{vy}\,f_y/\sqrt{3}}\right)"
        r"\qquad \tau_{T}=\frac{|T_{Ed}|/W_t}{f_y/\sqrt{3}}$",
    ],
    "flambement": [
        r"$\chi=\frac{1}{\phi+\sqrt{\phi^{2}-\bar{\lambda}^{2}}}\leq 1\qquad \phi=\frac{1}{2}\left[1+\alpha\,(\bar{\lambda}-0{,}2)+\bar{\lambda}^{2}\right]"
        r"\qquad \bar{\lambda}=\sqrt{\frac{A\,f_y}{N_{cr}}}\qquad N_{cr}=\frac{\pi^{2}EI}{L_{cr}^{2}}$",
        r"$\chi_{LT}=\frac{1}{\phi_{LT}+\sqrt{\phi_{LT}^{2}-\bar{\lambda}_{LT}^{2}}}\qquad \bar{\lambda}_{LT}=\sqrt{\frac{W_y\,f_y}{M_{cr}}}"
        r"\qquad M_{cr}=C_1\,\frac{\pi^{2}EI_z}{L_{dev}^{2}}\sqrt{\frac{I_w}{I_z}+\frac{L_{dev}^{2}\,G\,I_t}{\pi^{2}EI_z}}$",
    ],
    "interaction": [
        r"$\tau^{stab}_{e}=\max\left(\frac{N_{Ed}}{\chi_y N_{Rk}/\gamma_{M1}}+k_{yy}\frac{M_{y,Ed}}{\chi_{LT}M_{y,Rk}/\gamma_{M1}}"
        r"+k_{yz}\frac{M_{z,Ed}}{M_{z,Rk}/\gamma_{M1}}\ ;\ "
        r"\frac{N_{Ed}}{\chi_z N_{Rk}/\gamma_{M1}}+k_{zy}\frac{M_{y,Ed}}{\chi_{LT}M_{y,Rk}/\gamma_{M1}}"
        r"+k_{zz}\frac{M_{z,Ed}}{M_{z,Rk}/\gamma_{M1}}\right)$",
    ],
    "els": [
        r"$\tau^{drift}_{k}=\frac{|u_{x,k}-u_{x,k-1}|}{h_k/300}\qquad \tau^{tete}=\frac{|u_{x,H}|}{H/500}"
        r"\qquad \tau^{fleche}=\frac{|w-w_{corde}|}{L/250}\qquad \tau^{noeud}_{n}=\frac{|u_n|}{50{,}8\ \mathrm{mm}}$",
    ],
    "litterature": [
        r"$\tau_{e}=\frac{|N_e|/A_e}{\sigma_{adm}}\quad (\sigma_{adm}=25\ \mathrm{ksi}=172{,}4\ \mathrm{MPa})"
        r"\qquad \tau_{n}=\frac{|u_n|}{2\ \mathrm{in}}\quad (50{,}8\ \mathrm{mm})$",
    ],
}


def _ligne(texte: str, taille: float):
    """Une ligne rendue seule (boite au plus juste), en image RGBA."""
    import io

    from PIL import Image
    fig = plt.figure(figsize=(0.1, 0.1))
    fig.text(0, 0, texte, fontsize=taille, ha="left", va="bottom", color="#0b0b0b")
    tampon = io.BytesIO()
    fig.savefig(tampon, dpi=300, bbox_inches="tight", pad_inches=0.04, transparent=True)
    plt.close(fig)
    tampon.seek(0)
    return Image.open(tampon).convert("RGBA")


def rendre(nom: str, lignes: list[str], taille: float = 20) -> Path:
    """Chaque ligne est rendue seule puis empilee (alignement a gauche) :
    l'interligne suit la hauteur reelle de chaque ligne (fractions...)."""
    from PIL import Image
    images = [_ligne(l, taille) for l in lignes]
    ecart = 30
    largeur = max(i.width for i in images)
    hauteur = sum(i.height for i in images) + ecart * (len(images) - 1)
    out = Image.new("RGBA", (largeur, hauteur), (255, 255, 255, 0))
    y = 0
    for im in images:
        out.paste(im, (0, y), im)
        y += im.height + ecart
    SORTIE.mkdir(parents=True, exist_ok=True)
    chemin = SORTIE / f"{nom}.png"
    out.save(chemin)
    print("ecrit :", chemin)
    return chemin


def main() -> None:
    for nom, lignes in FORMULES.items():
        rendre(nom, lignes)


if __name__ == "__main__":
    main()
