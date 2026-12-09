"""Citations used by the rocket engine plugin. All public; see ``docs/data_sources.md``."""

from __future__ import annotations

from madphy.core.provenance import Citation

__all__ = [
    "ALDO_ARGROW_1994",
    "ANDERSON_2003",
    "BARTZ_1957",
    "COLEBROOK_1939",
    "COOLPROP_2014",
    "DITTUS_BOELTER_1930",
    "ELHIRTSI_ZEBBICHE_2023",
    "GNIELINSKI_1975",
    "HUBER_2009",
    "INCROPERA_2007",
    "KAYS_CRAWFORD_1993",
    "NACA_1135",
    "ROARK_2002",
    "RP_1311_P1",
    "RP_1311_P2",
    "SP_125",
    "SP_8120",
    "TAYLOR_1968",
    "TN_D7207",
    "TP_2002_211556",
    "TP_2862",
    "VENTERS_2019",
    "WINTERTON_1998",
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

SAUER_1947 = Citation(
    key="naca-tm-1147",
    authors="Sauer, R.",
    title="General Characteristics of the Flow through Nozzles at Near Critical Speeds",
    year=1947,
    publisher="NACA TM 1147 (translation of DLF Forschungsbericht 1992, 1944)",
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

# --- Phase 4 cooling ---------------------------------------------------------------------
# "unchecked" in a locator: taken from the standard text, not re-read against a copy here.

BARTZ_1957 = Citation(
    key="bartz-1957",
    authors="Bartz, D. R.",
    title=(
        "A Simple Equation for Rapid Estimation of Rocket Nozzle Convective Heat Transfer "
        "Coefficients"
    ),
    year=1957,
    publisher="Jet Propulsion 27(1), 49-51",
    doi="10.2514/8.12572",
)

TP_2862 = Citation(
    key="nasa-tp-2862",
    authors="Masters, P. A.; Armstrong, E. S.; Price, H. G.",
    title=(
        "High-Pressure Calorimeter Chamber Tests for Liquid Oxygen/Kerosene (LOX/RP-1) Rocket "
        "Combustion"
    ),
    year=1988,
    publisher="NASA TP-2862",
    url="https://ntrs.nasa.gov/citations/19890006608",
)

DITTUS_BOELTER_1930 = Citation(
    key="dittus-boelter-1930",
    authors="Dittus, F. W.; Boelter, L. M. K.",
    title="Heat Transfer in Automobile Radiators of the Tubular Type",
    year=1930,
    publisher=(
        "University of California Publications in Engineering 2(13), 443-461; reprinted in "
        "Int. Commun. Heat Mass Transfer 12 (1985) 3-22"
    ),
    doi="10.1016/0735-1933(85)90003-X",
)

GNIELINSKI_1975 = Citation(
    key="gnielinski-1975",
    authors="Gnielinski, V.",
    title=(
        "Neue Gleichungen fuer den Waerme- und den Stoffuebergang in turbulent durchstroemten "
        "Rohren und Kanaelen"
    ),
    year=1975,
    publisher="Forschung im Ingenieurwesen 41(1), 8-16",
    locator="Nu = (f/8)(Re - 1000) Pr / (1 + 12.7 (f/8)^0.5 (Pr^(2/3) - 1))",
    doi="10.1007/BF02559682",
)

TAYLOR_1968 = Citation(
    key="taylor-1968",
    authors="Taylor, M. F.",
    title=(
        "A Method of Predicting Heat Transfer Coefficients in the Cooling Passages of NERVA and "
        "Phoebus-2 Rocket Nozzles"
    ),
    year=1968,
    publisher="NASA TM X-52437 (NTRS 19680014393)",
    locator="eq. (1), p. 1; Table I (range of experimental conditions), p. 4",
)

WINTERTON_1998 = Citation(
    key="winterton-1998",
    authors="Winterton, R. H. S.",
    title="Where did the Dittus and Boelter equation come from?",
    year=1998,
    publisher="Int. J. Heat Mass Transfer 41(4-5), 809-810",
    locator="Nu = 0.023 Re^0.8 Pr^0.4 (heating) as the form in use",
    doi="10.1016/S0017-9310(97)00177-4",
)

ANDERSON_2003 = Citation(
    key="anderson-2003",
    authors="Anderson, J. D.",
    title="Modern Compressible Flow: With Historical Perspective, 3rd edition",
    year=2003,
    publisher="McGraw-Hill",
)

TN_D7207 = Citation(
    key="nasa-tn-d-7207",
    authors="Schacht, R. L.; Quentmeyer, R. J.",
    title=(
        "Coolant-Side Heat-Transfer Rates for a Hydrogen-Oxygen Rocket and a New Technique for "
        "Data Correlation"
    ),
    year=1973,
    publisher="NASA TN D-7207 (NTRS 19730010241)",
    url="https://ntrs.nasa.gov/citations/19730010241",
)

COLEBROOK_1939 = Citation(
    key="colebrook-1939",
    authors="Colebrook, C. F.",
    title=(
        "Turbulent Flow in Pipes, with Particular Reference to the Transition Region between "
        "the Smooth and Rough Pipe Laws"
    ),
    year=1939,
    publisher="Journal of the Institution of Civil Engineers 11(4), 133-156",
    doi="10.1680/ijoti.1939.13150",
)

INCROPERA_2007 = Citation(
    key="incropera-2007",
    authors="Incropera, F. P.; DeWitt, D. P.; Bergman, T. L.; Lavine, A. S.",
    title="Fundamentals of Heat and Mass Transfer, 6th edition",
    year=2007,
    publisher="Wiley",
)

KAYS_CRAWFORD_1993 = Citation(
    key="kays-crawford-1993",
    authors="Kays, W. M.; Crawford, M. E.",
    title="Convective Heat and Mass Transfer, 3rd edition",
    year=1993,
    publisher="McGraw-Hill",
)

COOLPROP_2014 = Citation(
    key="coolprop-2014",
    authors="Bell, I. H.; Wronski, J.; Quoilin, S.; Lemort, V.",
    title=(
        "Pure and Pseudo-pure Fluid Thermophysical Property Evaluation and the Open-Source "
        "Thermophysical Property Library CoolProp"
    ),
    year=2014,
    publisher="Ind. Eng. Chem. Res. 53(6), 2498-2508",
    doi="10.1021/ie4033999",
)

HUBER_2009 = Citation(
    key="huber-2009-rp1",
    authors="Huber, M. L.; Lemmon, E. W.; Ott, L. S.; Bruno, T. J.",
    title=(
        "Preliminary Surrogate Mixture Models for the Thermophysical Properties of Rocket "
        "Propellants RP-1 and RP-2"
    ),
    year=2009,
    publisher="Energy & Fuels 23, 3083-3088",
    locator="Table 3 (288.7 K, 101.325 kPa); Conclusions",
    doi="10.1021/ef900216z",
    url="https://tsapps.nist.gov/publication/get_pdf.cfm?pub_id=900238",
)

# --- Phase 5 structure -------------------------------------------------------------------

ROARK_2002 = Citation(
    key="roark-2002",
    authors="Young, W. C.; Budynas, R. G.",
    title="Roark's Formulas for Stress and Strain, 7th edition",
    year=2002,
    publisher="McGraw-Hill",
    locator="Table 8.1, both ends fixed, uniformly distributed load: M = w l^2 / 12 (unchecked)",
)

VENTERS_2019 = Citation(
    key="venters-2019",
    authors=(
        "Venters, J. P.; Costa, M.; Unruh, E. C.; Lineberry, D. M.; Frederick, R. A.; Wood, J.; "
        "Hulka, J."
    ),
    title=(
        "Uncertainty Analysis of Experimental Discharge Coefficients in Additively Manufactured "
        "Liquid Injector Elements"
    ),
    year=2019,
    publisher="UAH Propulsion Research Center / NASA MSFC (NTRS 20190030431)",
    locator="Table 4: flow geometry 2, machined baseline Cd 0.941, ten SLM vendors 0.661-0.962",
    url="https://ntrs.nasa.gov/citations/20190030431",
)
