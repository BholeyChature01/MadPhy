"""Citations used by the rocket engine plugin. All public; see ``docs/data_sources.md``."""

from __future__ import annotations

from madphy.core.provenance import Citation

__all__ = [
    "ALDO_ARGROW_1994",
    "ELHIRTSI_ZEBBICHE_2023",
    "NACA_1135",
    "RP_1311_P1",
    "RP_1311_P2",
    "SP_125",
    "SP_8120",
    "TP_2002_211556",
]

NACA_1135 = Citation(
    key="naca-1135",
    authors="Ames Research Staff",
    title="Equations, Tables, and Charts for Compressible Flow",
    year=1953,
    publisher="NACA Report 1135",
    url="https://ntrs.nasa.gov/citations/19930091059",
)

RP_1311_P1 = Citation(
    key="nasa-rp-1311-1",
    authors="Gordon, S.; McBride, B. J.",
    title=(
        "Computer Program for Calculation of Complex Chemical Equilibrium Compositions and "
        "Applications. I. Analysis"
    ),
    year=1994,
    publisher="NASA RP-1311",
    url="https://ntrs.nasa.gov/citations/19950013764",
)

RP_1311_P2 = Citation(
    key="nasa-rp-1311-2",
    authors="McBride, B. J.; Gordon, S.",
    title=(
        "Computer Program for Calculation of Complex Chemical Equilibrium Compositions and "
        "Applications. II. Users Manual and Program Description"
    ),
    year=1996,
    publisher="NASA RP-1311",
    url="https://ntrs.nasa.gov/citations/19960044559",
)

TP_2002_211556 = Citation(
    key="nasa-tp-2002-211556",
    authors="McBride, B. J.; Zehe, M. J.; Gordon, S.",
    title="NASA Glenn Coefficients for Calculating Thermodynamic Properties of Individual Species",
    year=2002,
    publisher="NASA TP-2002-211556",
    url="https://ntrs.nasa.gov/citations/20020085330",
)

ALDO_ARGROW_1994 = Citation(
    key="aldo-argrow-1994",
    authors="Aldo, A. C.; Argrow, B. M.",
    title="Supersonic Minimum Length Nozzle Design for Dense Gases",
    year=1994,
    publisher="NASA NTRS 19940019183 (N94-23656), pp. 329-342",
    url="https://ntrs.nasa.gov/citations/19940019183",
)

SP_8120 = Citation(
    key="nasa-sp-8120",
    authors="NASA",
    title="Liquid Rocket Engine Nozzles (NASA Space Vehicle Design Criteria)",
    year=1976,
    publisher="NASA SP-8120",
    url="https://ntrs.nasa.gov/citations/19770009165",
)

ELHIRTSI_ZEBBICHE_2023 = Citation(
    key="elhirtsi-zebbiche-2023",
    authors="Abdallah Elhirtsi, A.; Zebbiche, T.",
    title="Design and performance evaluation of a high temperature axisymmetric plug nozzle",
    year=2023,
    publisher="INCAS Bulletin 15(3), pp. 3-18, doi:10.13111/2066-8201.2023.15.3.1 (CC BY-NC-ND)",
    url="https://bulletin.incas.ro/files/abdallah-elhirtsi__zebbiche__vol_15_iss_3.pdf",
)

SP_125 = Citation(
    key="nasa-sp-125",
    authors="Huzel, D. K.; Huang, D. H.",
    title="Design of Liquid Propellant Rocket Engines, second edition",
    year=1971,
    publisher="NASA SP-125",
    url="https://ntrs.nasa.gov/citations/19710019929",
)
