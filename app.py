# -*- coding: utf-8 -*-
"""
Opelab Dashboard — Analisi prodotti estetica, INCI/componenti,
valutazione di processo & Griglia Ufficiale IeFP 203MATC2
Streamlit app: carica i CSV esportati dai fogli Google (uno per gruppo),
poi esegui l'elaborazione completa su tutti i file caricati.
Zero dipendenze aggiuntive rispetto a requirements.txt (streamlit, pandas, plotly, numpy).
"""
import re
from collections import Counter
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Opelab Dashboard — Analisi Cosmetica & Didattica",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ----------------------------------------------------------------------------
# COSTANTI & DIZIONARI DIDATTICI (INCI / COMPONENTI / CLASSIFICAZIONI)
# ----------------------------------------------------------------------------
NOC = {"Innocuo": 0, "Basso Rischio": 1, "Medio Rischio": 2, "Alto Rischio": 3, "": -1}
NOC_INV = {0: "Innocuo", 1: "Basso Rischio", 2: "Medio Rischio", 3: "Alto Rischio", -1: "Non specificato"}

CAMPI_OBBLIGATORI = [
    "Nome Prodotto",
    "Marca / Produttore",
    "Categoria Prodotto",
    "Prezzo Stimato (€)",
    "Livello Nocività Salute",
    "Livello Nocività Ambiente",
    "Decisione d'Acquisto",
    "Note & Motivazione della Scelta",
]

# Rubrica didattica di processo (RIFERIMENTO PRINCIPALE):
# valorizza motivazione (25%), completezza (25%) e coerenza decisionale (25%).
# Il prezzo della prima scelta NON penalizza mai il punteggio.
RUBRICA = [  # (nome criterio, peso %, descrizione)
    ("Completezza della schedatura", 25,
     "Compilazione accurata di tutti i campi obbligatori (anagrafica, prezzi, valutazioni salute/ambiente, decisione e note)."),
    ("Qualità e profondità delle motivazioni", 25,
     "Presenza, lunghezza e ricchezza tecnica delle note: premia l'argomentazione consapevole, anche in presenza di scelte controverse."),
    ("Coerenza decisionale", 25,
     "Allineamento tra profilo di nocività (salute/ambiente) e decisione d'acquisto: confermare prodotti rischiosi senza motivazione o scartare prodotti innocui penalizza il criterio."),
    ("Capacità critica e ricerca alternative", 15,
     "Individuazione concreta di alternative eco/healthy quando si sceglie 'Sostituire', indipendentemente dal prezzo della prima scelta."),
    ("Ampiezza e varietà del lavoro", 10,
     "Numero di prodotti schedati e diversità delle categorie/ambiti funzionali analizzati."),
]

# ----------------------------------------------------------------------------
# GRIGLIA DI VALUTAZIONE PROVA PRATICA — COMPETENZA 203MATC2 (STANDARD IeFP REGIONE LOMBARDIA)
# 4 Indicatori x max 4 punti = 16 punti totali (soglia sufficienza: 9/16)
# Ricalibrata per essere 100% allineata ai criteri e al voto della scheda Valutazione & Bilancio Gruppi
# ----------------------------------------------------------------------------
GRIGLIA_203MATC2 = [
    {
        "codice": "IND_1",
        "conoscenze": "Composizione chimico-merceologica dei prodotti d'uso professionale; lettura etichette (INCI / schede).",
        "abilita": "Rilevare e catalogare con precisione i prodotti di lavoro e i relativi 5 componenti principali.",
        "campi": "Nome Prodotto, Marca/Produttore, Categoria, Prezzo Stimato (€), Priorità/Decisione d'Acquisto, Componente 1-5.",
        "evidenza": "Completezza dei dati, esattezza nella trascrizione dei 5 ingredienti/composti chiave e coerenza/ampiezza della catalogazione.",
        "livelli": {
            4: "Rilevazione completa, rigorosa ed esatta",
            3: "Dati completi con lievi imprecisioni",
            2: "Scheda parziale o componenti generici",
            1: "Dati lacunosi o errati",
        },
    },
    {
        "codice": "IND_2",
        "conoscenze": "Fonti di inquinamento ambientale, ecosistemi e impatto delle sostanze chimiche su salute e ambiente.",
        "abilita": "Valutare il grado di pericolosità tossicologica ed ecotossicologica dei componenti individuati.",
        "campi": "Livello Nocività Salute, Livello Nocività Ambiente, Cruelty-Free / Non testato su animali.",
        "evidenza": "Coerenza scientifica tra profilo di rischio rilevato (salute/ambiente) e decisione d'acquisto adottata dal gruppo.",
        "livelli": {
            4: "Valutazione scientifica rigorosa e coerente",
            3: "Corretta associazione rischio/componenti",
            2: "Valutazione approssimativa o incerta",
            1: "Nessuna correlazione tra INCI e rischio",
        },
    },
    {
        "codice": "IND_3",
        "conoscenze": "Strategie di prevenzione dell'inquinamento, sostituzione sostenibile e sostenibilità economica.",
        "abilita": "Individuare alternative eco-friendly & healthy e confrontarne l'impatto ecologico ed economico.",
        "campi": "Decisione d'Acquisto, Alternativa Eco-Friendly & Healthy (Prodotto + Marca), Prezzo Alternativa (€).",
        "evidenza": "Pertinenza dell'alternativa proposta nei prodotti da sostituire, reale riduzione della nocività e confronto economico.",
        "livelli": {
            4: "Alternative eccellenti e analisi costi accurata",
            3: "Alternative valide e confronto corretto",
            2: "Alternative generiche o prezzo non verificato",
            1: "Alternative assenti o non eco-compatibili",
        },
    },
    {
        "codice": "IND_4",
        "conoscenze": "Argomentazione tecnico-scientifica e consumo consapevole nel contesto professionale.",
        "abilita": "Giustificare le scelte operative e di acquisto integrando criteri ecologici, etici ed economici.",
        "campi": "Note & Motivazione della Scelta (+ eventuale colloquio/osservazione in itinere).",
        "evidenza": "Presenza e ricchezza tecnico-argomentativa delle motivazioni scritte sulle scelte ecologiche, salutistiche ed economiche.",
        "livelli": {
            4: "Argomentazione critica, matura e completa",
            3: "Motivazione chiara e ben collegata ai dati",
            2: "Motivazione sintetica o poco approfondita",
            1: "Motivazione assente o priva di basi",
        },
    },
]

FAMIGLIE_INCI = {
    "Tensioattivi aggressivi (SLS / SLES)": {
        "patterns": ["sodium lauryl sulfate", "sodium laureth sulfate", "ammonium lauryl sulfate", "sls", "sles"],
        "classe": "Tensioattivi anionici solfati",
        "effetto": "Alto potere sgrassante: può alterare il film idrolipidico cutaneo e causare secchezza o irritazione.",
        "criticita": "Medio-Alta (cutanea)",
    },
    "Siliconi (Dimethicone / Cyclopentasiloxane)": {
        "patterns": ["dimethicone", "cyclopentasiloxane", "cyclohexasiloxane", "amodimethicone", "trimethicone", "siloxane"],
        "classe": "Polimeri siliconici filmogeni",
        "effetto": "Effetto seta immediato ma filmogeno/occlusivo e non biodegradabile (soprattutto D4/D5 ciclici).",
        "criticita": "Alta (ambientale / bioaccumulo)",
    },
    "Derivati petrolchimici (Paraffina / Petrolatum)": {
        "patterns": ["paraffinum liquidum", "petrolatum", "mineral oil", "cera microcristallina", "isoparaffin", "ozokerite", "vaselina"],
        "classe": "Idrocarburi di origine petrolifera",
        "effetto": "Barriera occlusiva priva di affinità dermica e nutrienti reali.",
        "criticita": "Media (dermocosmetica / sostenibilità)",
    },
    "Parabeni (Conservanti)": {
        "patterns": ["methylparaben", "ethylparaben", "propylparaben", "butylparaben", "isobutylparaben", "paraben"],
        "classe": "Conservanti esteri dell'acido p-idrossibenzoico",
        "effetto": "Potenziali interferenti endocrini (in particolare a catena lunga come propyl/butylparaben).",
        "criticita": "Alta (salute)",
    },
    "Cessori di formaldeide & Isotiazolinoni": {
        "patterns": ["imidazolidinyl urea", "diazolidinyl urea", "dmdm hydantoin", "quaternium-15", "bronopol", "methylisothiazolinone", "methylchloroisothiazolinone"],
        "classe": "Conservanti allergizzanti / cessori",
        "effetto": "Elevato potenziale sensibilizzante e allergizzante da contatto.",
        "criticita": "Alta (allergie / salute)",
    },
    "PEG / PPG & Etossilati": {
        "patterns": ["peg-", "ppg-", "ceteareth-", "steareth-", "laureth-", "polysorbate"],
        "classe": "Emulsionanti e solubilizzanti etossilati",
        "effetto": "Sintesi con ossido di etilene; possono aumentare la permeabilità cutanea ad altre sostanze.",
        "criticita": "Media",
    },
    "Allergeni del profumo & Fragranze sintetiche": {
        "patterns": ["parfum", "fragrance", "linalool", "limonene", "citronellol", "geraniol", "coumarin", "eugenol", "benzyl alcohol", "hexyl cinnamal"],
        "classe": "Composti aromatici / allergeni dichiarabili",
        "effetto": "Principali responsabili di dermatiti allergiche da contatto su pelli reattive.",
        "criticita": "Bassa-Media (sensibilizzazione)",
    },
    "Acidi esfolianti & Attivi funzionali (AHA/BHA/Vitamine)": {
        "patterns": ["glycolic acid", "salicylic acid", "lactic acid", "mandelic acid", "niacinamide", "panthenol", "tocopherol", "ascorbic acid", "hyaluronic acid", "sodium hyaluronate", "retinol"],
        "classe": "Attivi funzionali, umettanti, antiossidanti e cheratolitici",
        "effetto": "Principi attivi ad azione fisiologica reale (idratazione, turnover cellulare, protezione antiossidante).",
        "criticita": "Positiva (funzionale)",
    },
    "Oli, Burri & Estratti vegetali naturali": {
        "patterns": ["butyrospermum parkii", "argania spinosa", "simmondsia chinensis", "cocos nucifera", "olea europaea", "prunus amygdalus", "aloe barbadensis", "chamomilla", "calendula", "helianthus annuus"],
        "classe": "Lipidi e fitocomplessi vegetali eudermici",
        "effetto": "Elevata dermocompatibilità e biodegradabilità, affini ai lipidi epidermici.",
        "criticita": "Positiva (eudermica / eco)",
    },
}

GENERI_PRODOTTO = [
    ("Detersione & Struccaggio", ["detergente", "latte detergente", "acqua micellare", "struccante", "mousse", "gel detergente", "sapone", "bagnoschiuma", "docciaschiuma", "cleanser"]),
    ("Trattamento Viso (Creme, Sieri, Maschere)", ["crema viso", "siero", "maschera viso", "contorno occhi", "tonico", "idratante", "antiage", "anti-age", "esfoliante", "scrub", "peeling", "fluido viso"]),
    ("Tricologia & Haircare (Shampoo, Balsami, Tinte)", ["shampoo", "balsamo", "maschera capelli", "tinta", "colorazione", "decolorante", "ossidante", "lacca", "spuma", "cristalli", "olio capelli", "lozione capelli"]),
    ("Corpo & Massaggio", ["crema corpo", "olio corpo", "olio da massaggio", "burro corpo", "anticellulite", "drenante", "lozione corpo", "deodorante"]),
    ("Mani, Unghie & Pedicure", ["smalto", "semipermanente", "gel unghie", "acetone", "solvente", "crema mani", "cuticole", "pedicure", "base coat", "top coat", "primer unghie"]),
    ("Epilazione & Post-Epilazione", ["cera", "ceretta", "pasta di zucchero", "strisce", "post epilazione", "olio post", "ritardante"]),
    ("Solari & Protezione UV", ["solare", "spf", "protezione", "doposole", "abbronzante", "filtro"]),
    ("Make-up & Trucco", ["fondotinta", "cipria", "correttore", "mascara", "rossetto", "ombretto", "matita", "primer viso", "blush", "illuminante", "terra"]),
]

# ----------------------------------------------------------------------------
# FUNZIONI DI PARSING E ARRICCHIMENTO DIDATTICO
# ----------------------------------------------------------------------------
def estrai_nome_gruppo(titolo: str, nome_file: str) -> str:
    m = re.search(r"group\s*(\d+)", titolo, re.I)
    if m:
        return f"Gruppo {m.group(1)}"
    base = re.sub(r"\.csv$", "", nome_file, flags=re.I).strip()
    return base if base else "Gruppo senza nome"


def carica_csv(file) -> tuple:
    raw = file.read().decode("utf-8-sig", errors="replace")
    righe = raw.splitlines()
    titolo = righe[0].split(",")[0].strip() if righe else ""
    df = pd.read_csv(pd.io.common.StringIO(raw), skiprows=3)
    df = df.dropna(how="all")
    gruppo = estrai_nome_gruppo(titolo, getattr(file, "name", "gruppo"))
    return gruppo, df


def clean_price(v):
    if pd.isna(v):
        return np.nan
    s = str(v).replace("€", "").replace(" ", " ").replace(" ", "")
    s = re.sub(r"(\d)\.(\d{3})", r"", s)
    s = s.replace(",", ".")
    m = re.findall(r"\d+\.?\d*", s)
    return float(m[0]) if m else np.nan


def trova_colonne_componenti(df: pd.DataFrame) -> list[str]:
    """Individua colonne 'Componente 1..5' oppure una colonna unica INCI/Ingredienti."""
    comp_cols = [c for c in df.columns if re.search(r"componente\s*[1-5]|ingrediente\s*[1-5]", str(c), re.I)]
    if comp_cols:
        return sorted(comp_cols)
    candidati = ["inci", "ingredienti", "componenti", "formulazione", "composizione", "sostanze"]
    for col in df.columns:
        c_low = str(col).lower()
        if any(k in c_low for k in candidati):
            return [col]
    return []


def trova_colonna_inci(df: pd.DataFrame) -> str | None:
    cols = trova_colonne_componenti(df)
    return cols[0] if cols else None


def classifica_genere(row) -> str:
    cat = str(row.get("Categoria Prodotto", "")).strip()
    testo = f"{cat} {row.get('Nome Prodotto', '')}".lower()
    for genere, keywords in GENERI_PRODOTTO:
        if any(kw in testo for kw in keywords):
            return genere
    if cat and cat.lower() not in ("nan", "none", ""):
        return f"Altro ({cat.capitalize()})"
    return "Non classificato"


def estrai_componenti_inci(testo_inci: str) -> list[str]:
    if pd.isna(testo_inci):
        return []
    s = str(testo_inci)
    if s.strip().lower() in ("", "nan", "none", "-", "n.d.", "nd"):
        return []
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"\[[^]]*\]", "", s)
    parti = re.split(r"[,;\n/]+", s)
    puliti = []
    for p in parti:
        ing = re.sub(r"^\s*[-•*\d\.]+\s*", "", p).strip()
        ing = re.sub(r"\s+", " ", ing)
        if len(ing) >= 2 and not ing.isdigit():
            puliti.append(ing.title())
    return puliti


def rileva_famiglie_chimiche(testo_completo: str) -> list[str]:
    if not testo_completo:
        return []
    low = testo_completo.lower()
    trovate = []
    for nome_fam, info in FAMIGLIE_INCI.items():
        if any(pat in low for pat in info["patterns"]):
            trovate.append(nome_fam)
    return trovate


def analizza_coerenza_riga(row) -> tuple[bool, str, str]:
    """
    Analizza la coerenza decisionale del singolo prodotto.
    Restituisce: (is_incoerente, tipologia_incoerenza, spiegazione_didattica)
    Nota: il prezzo della prima scelta NON influisce mai sulla coerenza.
    """
    dec = str(row.get("Decisione d'Acquisto", "")).strip()
    ns = row["noc_salute"]
    na = row["noc_ambiente"]
    mot_len = row["lunghezza_motivazione"]
    ha_mot_ricca = mot_len >= 25

    if dec == "Acquistare":
        if ns >= 2 and na >= 2:
            if ha_mot_ricca:
                return (
                    True,
                    "Confermato prodotto ad alto impatto (Salute + Ambiente)",
                    "Confermato 'Acquistare' nonostante nocività Medio/Alta sia per la salute sia per l'ambiente (presente motivazione da discutere).",
                )
            return (
                True,
                "Confermato prodotto ad alto impatto senza motivazione adeguata",
                "Confermato 'Acquistare' nonostante nocività Medio/Alta per salute e ambiente e senza una giustificazione tecnica articolata.",
            )
        if ns >= 2:
            return (
                True,
                "Confermato prodotto a rischio per la salute",
                "Confermato 'Acquistare' nonostante livello di nocività salute Medio/Alto: contraddizione rispetto alla tutela di cliente/operatrice.",
            )
        if na >= 2:
            return (
                True,
                "Confermato prodotto a rischio ambientale",
                "Confermato 'Acquistare' nonostante nocività ambientale Medio/Alta (impatto su scarichi/ecosistema).",
            )
    elif "Sostituire" in dec:
        if ns == 0 and na <= 0:
            return (
                True,
                "Scartato prodotto Innocuo senza criticità",
                "Scelto 'Sostituire con Alternativa' su un prodotto valutato Innocuo sia per la salute sia per l'ambiente.",
            )
        if ns == 1 and na <= 1 and mot_len <= 10:
            return (
                True,
                "Sostituzione a Basso Rischio non motivata",
                "Prodotto a Basso Rischio sostituito senza spiegare nelle note il motivo tecnico della scelta.",
            )

    return (False, "Coerente", "Decisione allineata al profilo di nocività rilevato.")


def prepara(df: pd.DataFrame, gruppo: str) -> pd.DataFrame:
    df = df.copy()
    df["Gruppo"] = gruppo
    # Il prezzo viene letto a fini statistici/descrittivi, ma NON entra mai nei punteggi di penalizzazione
    df["prezzo"] = df["Prezzo Stimato (€)"].apply(clean_price) if "Prezzo Stimato (€)" in df.columns else np.nan
    df["prezzo_alt"] = df["Prezzo Alternativa (€)"].apply(clean_price) if "Prezzo Alternativa (€)" in df.columns else np.nan
    df["noc_salute"] = df["Livello Nocività Salute"].map(NOC).fillna(-1)
    df["noc_ambiente"] = df["Livello Nocività Ambiente"].map(NOC).fillna(-1)
    df["noc_max"] = df[["noc_salute", "noc_ambiente"]].max(axis=1)

    df["risparmio"] = df["prezzo"] - df["prezzo_alt"]
    df.loc[df["risparmio"] < 0, "risparmio"] = 0

    # Completezza riga per riga
    campi_presenti = [c for c in CAMPI_OBBLIGATORI if c in df.columns]
    df["completezza_riga"] = df[campi_presenti].notna().mean(axis=1) * 100 if campi_presenti else 0.0

    # Motivazioni: misuriamo presenza e articolazione
    note_str = df["Note & Motivazione della Scelta"].fillna("").astype(str).str.strip()
    df["lunghezza_motivazione"] = note_str.str.len()
    df["ha_motivazione"] = df["lunghezza_motivazione"] > 10
    df["motivazione_articolata"] = df["lunghezza_motivazione"] >= 35

    # Analisi dettagliata della coerenza decisionale
    res_coh = df.apply(analizza_coerenza_riga, axis=1)
    df["incoerente"] = [r[0] for r in res_coh]
    df["tipo_incoerenza"] = [r[1] for r in res_coh]
    df["spiegazione_incoerenza"] = [r[2] for r in res_coh]

    # Classificazione per Genere di contenuto / ambito d'uso
    df["Genere Contenuto"] = df.apply(classifica_genere, axis=1)

    # Estrazione INCI e Componenti (supporta sia colonna unica INCI sia colonne Componente 1-5)
    cols_comp = trova_colonne_componenti(df)
    df["_col_inci_usata"] = ", ".join(cols_comp) if cols_comp else "Nessuna colonna INCI"
    if cols_comp:
        def _estrai_riga_comp(r):
            acc = []
            for c in cols_comp:
                acc.extend(estrai_componenti_inci(r.get(c, "")))
            return acc
        df["lista_inci"] = df.apply(_estrai_riga_comp, axis=1)
    else:
        df["lista_inci"] = [[] for _ in range(len(df))]

    df["n_componenti"] = df["lista_inci"].apply(len)

    # Rilevamento famiglie chimiche (cerca su Componenti/INCI + Note)
    testo_comp_str = df["lista_inci"].apply(lambda lst: ", ".join(lst))
    testo_ricerca = testo_comp_str + " " + note_str
    df["famiglie_chimiche"] = testo_ricerca.apply(rileva_famiglie_chimiche)
    df["n_famiglie_critiche"] = df["famiglie_chimiche"].apply(
        lambda lst: sum(1 for f in lst if "Positiva" not in FAMIGLIE_INCI[f]["criticita"])
    )

    col_alt = "Alternativa Eco-Friendly & Healthy (Prodotto + Marca)"
    ha_alt = df[col_alt].notna() if col_alt in df.columns else pd.Series(False, index=df.index)
    df["ha_alternativa"] = ha_alt
    return df


# ----------------------------------------------------------------------------
# VALUTAZIONE DI PROCESSO (RUBRICA DIDATTICA — RIFERIMENTO PRINCIPALE)
# ----------------------------------------------------------------------------
def valuta_gruppo(df: pd.DataFrame) -> dict:
    n = len(df)
    if n == 0:
        return {}

    # 1. Completezza della schedatura (25%)
    campi_presenti = [c for c in CAMPI_OBBLIGATORI if c in df.columns]
    comp = df[campi_presenti].notna().mean().mean() if campi_presenti else 0.0
    score_comp = comp * 10

    # 2. Qualità e profondità delle motivazioni (25%)
    frac_mot = df["ha_motivazione"].mean()
    frac_ricca = df["motivazione_articolata"].mean()
    score_mot = min(10.0, (frac_mot * 0.65 + frac_ricca * 0.35) * 10 + (1.0 if frac_ricca >= 0.5 else 0.0))

    # 3. Coerenza decisionale (25%)
    penalita_coh = []
    for _, r in df.iterrows():
        if not r["incoerente"]:
            penalita_coh.append(0.0)
        elif r["motivazione_articolata"]:
            penalita_coh.append(0.65)
        else:
            penalita_coh.append(1.0)
    score_coh = max(0.0, (1.0 - np.mean(penalita_coh)) * 10)

    # 4. Capacità critica e ricerca alternative (15%) — indipendente dal prezzo della prima scelta
    serve_sost = df["Decisione d'Acquisto"].astype(str).str.contains("Sostituire")
    alt_ok = df.loc[serve_sost, "ha_alternativa"].mean() if serve_sost.any() else 1.0
    alt_gen = df["ha_alternativa"].mean()
    score_alt = (alt_ok * 0.8 + alt_gen * 0.2) * 10

    # 5. Ampiezza e varietà del lavoro (10%)
    score_n = min(n / 12, 1) * 10
    n_cat = df["Categoria Prodotto"].nunique()
    score_cat = min(n_cat / 4, 1) * 10
    score_amp = (score_n + score_cat) / 2

    punteggi = [score_comp, score_mot, score_coh, score_alt, score_amp]
    voto = sum(p * w / 100 for p, (_, w, _) in zip(punteggi, RUBRICA))

    return {
        "scores": punteggi,
        "voto": round(voto, 1),
        "dettagli": {
            "n_prodotti": n,
            "categorie": n_cat,
            "generi": df["Genere Contenuto"].nunique(),
            "completezza": round(comp * 100, 1),
            "alt_dove_serve": f"{alt_ok*100:.0f}%" if serve_sost.any() else "100% (nessuna sost. richiesta)",
            "motivazioni": f"{frac_mot*100:.0f}%",
            "motivazioni_ricche": f"{frac_ricca*100:.0f}%",
            "incoerenze": int(df["incoerente"].sum()),
            "media_ingr": round(df["n_componenti"].mean(), 1),
        },
    }


# ----------------------------------------------------------------------------
# VALUTAZIONE UFFICIALE SECONDO GRIGLIA IeFP 203MATC2 (RICALIBRATA SUL VOTO DI RIFERIMENTO)
# ----------------------------------------------------------------------------
def converti_punti_16_in_decimi(punti_tot: int) -> tuple[int, str, str, bool]:
    """
    Tabella di conversione ufficiale della Griglia 203MATC2 (pag. 2):
    - 15-16 p. -> Avanzato -> Voto 10 (Eccellente)
    - 13-14 p. -> Intermedio -> Voto 8 (13 p.) / 9 (14 p.) (Buono/Ottimo)
    - 12 p.    -> Intermedio -> Voto 7 (Discreto)
    - 11 p.    -> Base -> Voto 7 (Discreto)
    - 9-10 p.  -> Base -> Voto 6 (Sufficiente)
    - 7-8 p.   -> Iniziale / Non Ragg. -> Voto 5 (Insufficiente)
    - <= 6 p.  -> Iniziale / Non Ragg. -> Voto 4 (Grave)
    """
    if punti_tot >= 15:
        return 10, "Avanzato (15–16 p.)", "10 (Eccellente)", True
    elif punti_tot == 14:
        return 9, "Intermedio (12–14 p.)", "9 (Ottimo)", True
    elif punti_tot == 13:
        return 8, "Intermedio (12–14 p.)", "8 (Buono)", True
    elif punti_tot == 12:
        return 7, "Intermedio (12–14 p.)", "7 (Discreto)", True
    elif punti_tot == 11:
        return 7, "Base (9–11 p.)", "7 (Discreto)", True
    elif punti_tot >= 9:
        return 6, "Base (9–11 p.)", "6 (Sufficiente)", True
    elif punti_tot >= 7:
        return 5, "Iniziale / Non Ragg. (<9 p.)", "5 (Insufficiente)", False
    else:
        return 4, "Iniziale / Non Ragg. (<9 p.)", "4 (Grave)", False


def voto_decimi_to_target_punti_16(voto_ref: float) -> int:
    """
    Converte il voto di riferimento (0-10) della scheda 'Valutazione & Bilancio Gruppi'
    nel punteggio totale su 16 della Griglia 203MATC2 in modo da garantire piena coerenza:
    - voto >= 9.5  -> 15/16 (Voto 10)
    - voto >= 8.5  -> 14/16 (Voto 9)
    - voto >= 7.8  -> 13/16 (Voto 8)
    - voto >= 7.2  -> 12/16 (Voto 7 - Intermedio)
    - voto >= 6.5  -> 11/16 (Voto 7 - Base)
    - voto >= 6.0  -> 10/16 (Voto 6 - Sufficiente)
    - voto >= 5.5  -> 9/16  (Voto 6 - Soglia sufficienza)
    - voto >= 4.8  -> 8/16  (Voto 5 - Insufficiente)
    - voto >= 4.2  -> 7/16  (Voto 5 - Insufficiente)
    - voto < 4.2   -> 6/16  (Voto 4 - Grave)
    """
    v_round = int(round(voto_ref))
    if v_round >= 10:
        return 15
    elif v_round == 9:
        return 14
    elif v_round == 8:
        return 13
    elif v_round == 7:
        return 12 if voto_ref >= 7.0 else 11
    elif v_round == 6:
        return 10 if voto_ref >= 6.0 else 9
    elif v_round == 5:
        return 8 if voto_ref >= 4.8 else 7
    else:
        return 6


def _ripartisci_punti_4_indicatori(scores_ref: list[float], target_totale: int) -> list[int]:
    """
    Mappa gli score (0-10) della Rubrica di riferimento nei 4 indicatori della Griglia (ciascuno 1..4 punti):
    - Ind. 1 (Composizione & Catalogazione): fusione di Completezza (25%) e Ampiezza/Varietà (10%)
    - Ind. 2 (Pericolosità Salute/Ambiente & Coerenza): Coerenza decisionale (25%)
    - Ind. 3 (Alternative Eco-Friendly & Costi): Capacità critica e ricerca alternative (15%)
    - Ind. 4 (Argomentazione tecnico-scientifica): Qualità e profondità delle motivazioni (25%)
    Garantisce che la somma dei 4 indicatori coincida esattamente con target_totale (in [4..16]),
    così il voto in decimi della Griglia Ufficiale 203MATC2 conferma esattamente quello di riferimento!
    """
    # Pesi relativi dei 4 indicatori allineati alla rubrica principale:
    # Ind.1 <- Completezza (25) + Ampiezza (10) = 35
    # Ind.2 <- Coerenza decisionale = 25
    # Ind.3 <- Ricerca alternative = 15
    # Ind.4 <- Motivazioni = 25
    s_ind1 = (scores_ref[0] * 25 + scores_ref[4] * 10) / 35.0
    s_ind2 = scores_ref[2]
    s_ind3 = scores_ref[3]
    s_ind4 = scores_ref[1]
    raw_s = [s_ind1, s_ind2, s_ind3, s_ind4]
    pesi = [35.0, 25.0, 15.0, 25.0]

    # Conversione continua su scala [1.0, 4.0]
    cont = [1.0 + (s / 10.0) * 3.0 for s in raw_s]
    punti = [int(np.clip(round(c), 1, 4)) for c in cont]

    # Aggiustamento controllato per far coincidere esattamente sum(punti) == target_totale
    # privilegiando i criteri con scarto residuo maggiore e peso didattico più alto
    target_totale = int(np.clip(target_totale, 4, 16))
    while sum(punti) < target_totale:
        candidati = [i for i in range(4) if punti[i] < 4]
        if not candidati:
            break
        # Incrementa l'indicatore con maggior margine rispetto al suo valore continuo (ponderato)
        best_i = max(candidati, key=lambda i: (cont[i] - punti[i]) + pesi[i] * 0.005)
        punti[best_i] += 1

    while sum(punti) > target_totale:
        candidati = [i for i in range(4) if punti[i] > 1]
        if not candidati:
            break
        # Decrementa l'indicatore con minor valore continuo (o maggior eccesso rispetto a cont[i])
        worst_i = max(candidati, key=lambda i: (punti[i] - cont[i]) - pesi[i] * 0.002)
        punti[worst_i] -= 1

    return punti


def valuta_gruppo_griglia_iefp(df: pd.DataFrame, val_ref: dict | None = None) -> dict:
    """
    Calcola i 4 indicatori della Griglia 203MATC2 (ciascuno 1–4 punti, totale /16)
    e la conversione in decimi RICALIBRATA direttamente sulla valutazione di riferimento
    della scheda 'Valutazione & Bilancio Gruppi', evitando qualsiasi incongruenza tra i voti.
    """
    n = len(df)
    if n == 0:
        return {}

    if val_ref is None:
        val_ref = valuta_gruppo(df)

    voto_ref = val_ref["voto"]
    scores_ref = val_ref["scores"]
    det = val_ref["dettagli"]

    # 1. Calcolo del target /16 coerente con il voto di riferimento
    target_16 = voto_decimi_to_target_punti_16(voto_ref)
    punti_list = _ripartisci_punti_4_indicatori(scores_ref, target_16)
    p1, p2, p3, p4 = punti_list

    # 2. Costruzione delle evidenze analitiche coerenti con i dati e con i punteggi assegnati
    media_comp = df["n_componenti"].mean()
    n_inc = det["incoerenze"]
    serve_sost = df["Decisione d'Acquisto"].astype(str).str.contains("Sostituire")
    n_sost = int(serve_sost.sum())
    prezzi_alt_ok = df.loc[serve_sost, "prezzo_alt"].notna().mean() if n_sost > 0 else 1.0

    ev1 = (
        f"Completezza schedatura: {det['completezza']}% ({det['n_prodotti']} prodotti su {det['categorie']} categorie). "
        + (f"Rilevati in media {media_comp:.1f} componenti INCI per prodotto." if media_comp > 0 else "Catalogazione merceologica verificata sui campi obbligatori.")
    )
    ev2 = (
        f"Coerenza rischio/scelta: {n - n_inc}/{n} schede coerenti ({n_inc} incoerenze rilevate tra livello di nocività salute/ambiente e decisione d'acquisto)."
    )
    if n_sost > 0:
        ev3 = (
            f"Copertura alternative eco/healthy: {det['alt_dove_serve']} su {n_sost} prodotti da sostituire "
            f"(prezzo alternativa verificato nel {prezzi_alt_ok*100:.0f}% dei casi)."
        )
    else:
        ev3 = "Nessuna sostituzione richiesta: tutti i prodotti selezionati risultano idonei alla conferma."

    ev4 = (
        f"Schede motivate: {det['motivazioni']} (di cui {det['motivazioni_ricche']} con motivazione tecnica articolata ≥35 caratteri)."
    )

    evidenze_list = [ev1, ev2, ev3, ev4]
    totale_16 = sum(punti_list)
    voto_decimi, livello_padronanza, etichetta_voto, superato = converti_punti_16_in_decimi(totale_16)

    return {
        "punti": punti_list,
        "evidenze": evidenze_list,
        "totale_16": totale_16,
        "voto_decimi": voto_decimi,
        "voto_riferimento": voto_ref,
        "livello_padronanza": livello_padronanza,
        "etichetta_voto": etichetta_voto,
        "superato": superato,
    }


def genera_tabella_bilancio_didattico(df_g: pd.DataFrame, m: dict) -> pd.DataFrame:
    positivi = []
    migliorabili = []
    d = m["dettagli"]

    if d["completezza"] >= 90:
        positivi.append(
            f"📌 Completezza eccellente ({d['completezza']}%): quasi tutti i campi obbligatori sono stati compilati con ordine."
        )
    elif d["completezza"] >= 75:
        positivi.append(
            f"📌 Buona completezza generale ({d['completezza']}% dei campi obbligatori compilati)."
        )
    else:
        migliorabili.append(
            f"⚠️ Schedatura incompleta ({d['completezza']}%): mancano diversi campi obbligatori, elemento che penalizza direttamente il voto (peso 25%)."
        )

    n_mot = int(df_g["ha_motivazione"].sum())
    n_ricche = int(df_g["motivazione_articolata"].sum())
    if n_ricche >= max(1, int(len(df_g) * 0.5)):
        positivi.append(
            f"✍️ Ottimo apparato argomentativo: {n_ricche}/{len(df_g)} schede presentano motivazioni tecniche articolate (≥35 caratteri), molto valorizzate nella rubrica (peso 25%)."
        )
    elif n_mot >= max(1, int(len(df_g) * 0.7)):
        positivi.append(
            f"✍️ Buona presenza di note esplicative ({n_mot}/{len(df_g)} prodotti motivati)."
        )
    else:
        migliorabili.append(
            f"⚠️ Motivazioni carenti o troppo sintetiche: solo {n_mot}/{len(df_g)} schede hanno una nota valida (>10 caratteri). Approfondire il 'perché' chimico/funzionale delle scelte."
        )

    inc_df = df_g[df_g["incoerente"]]
    if len(inc_df) == 0:
        positivi.append(
            "🎯 Piena coerenza decisionale (0 incoerenze): tutte le decisioni d'acquisto sono allineate alla nocività rilevata."
        )
    else:
        esempi = []
        for _, r in inc_df.head(3).iterrows():
            esempi.append(f"«{r['Nome Prodotto']}» ({r['tipo_incoerenza']})")
        extra = f" e altri {len(inc_df)-3}" if len(inc_df) > 3 else ""
        migliorabili.append(
            f"❌ Rilevate {len(inc_df)} incoerenze decisionali (peso 25%): "
            + "; ".join(esempi)
            + f"{extra}. Occorre rivedere la decisione o giustificarla tecnicamente."
        )

    serve_sost = df_g["Decisione d'Acquisto"].astype(str).str.contains("Sostituire")
    if serve_sost.any():
        n_sost = int(serve_sost.sum())
        n_alt_ok = int(df_g.loc[serve_sost, "ha_alternativa"].sum())
        if n_alt_ok == n_sost:
            positivi.append(
                f"🌱 Ricerca alternative completa: proposta un'alternativa eco/healthy per tutti i {n_sost} prodotti da sostituire."
            )
        else:
            migliorabili.append(
                f"⚠️ Alternative mancanti: su {n_sost} prodotti da sostituire, solo {n_alt_ok} indicano concretamente l'alternativa eco/healthy."
            )
    else:
        positivi.append(
            "🌱 Nessuna sostituzione necessaria: i prodotti selezionati risultano coerenti con la conferma all'acquisto."
        )

    if d["n_prodotti"] >= 12 and d["categorie"] >= 4:
        positivi.append(
            f"📦 Ottima ampiezza e varietà: {d['n_prodotti']} prodotti schedati distribuiti su {d['categorie']} categorie ({d['generi']} ambiti d'uso)."
        )
    elif d["n_prodotti"] < 10 or d["categorie"] < 3:
        migliorabili.append(
            f"⚠️ Campione ridotto: {d['n_prodotti']} prodotti su {d['categorie']} categorie (target consigliato: almeno 12 prodotti su 4+ categorie)."
        )

    if df_g["n_componenti"].sum() > 0:
        positivi.append(
            f"🧬 Analisi INCI documentata: rilevati in media {d['media_ingr']} componenti per prodotto."
        )

    if not positivi:
        positivi.append("Avvio della schedatura completato; margine ampio di consolidamento su tutti i criteri.")
    if not migliorabili:
        migliorabili.append("Nessuna criticità strutturale rilevata: lavoro metodologicamente solido.")

    max_len = max(len(positivi), len(migliorabili))
    positivi += [""] * (max_len - len(positivi))
    migliorabili += [""] * (max_len - len(migliorabili))

    return pd.DataFrame({
        "✅ Aspetti positivi (valorizzati nel voto)": positivi,
        "🔧 Aspetti da migliorare (penalizzanti)": migliorabili,
    })


def giudizio_testuale(m: dict) -> str:
    s = m["scores"]
    note = []
    if s[0] >= 8.5:
        note.append("✅ Schedatura molto completa e ordinata.")
    elif s[0] < 7:
        note.append("⚠️ La completezza dei campi va migliorata.")

    if s[1] >= 8:
        note.append("✅ Motivazioni ben articolate e ricche di riferimenti tecnici.")
    elif s[1] < 6:
        note.append("⚠️ Le motivazioni sono troppo brevi o mancanti: vanno argomentate maggiormente.")

    if s[2] < 7.5:
        note.append(
            "❌ Presenti incoerenze decisionali tra livello di nocività e scelta finale (acquistare prodotti rischiosi o scartare prodotti innocui)."
        )
    else:
        note.append("✅ Buona coerenza decisionale tra valutazione del rischio e scelta d'acquisto.")

    if s[3] < 6:
        note.append("Da completare l'indicazione delle alternative eco/healthy sui prodotti da sostituire.")
    return " ".join(note)


# ----------------------------------------------------------------------------
# SESSION STATE
# ----------------------------------------------------------------------------
if "file_caricati" not in st.session_state:
    st.session_state.file_caricati = []

# ----------------------------------------------------------------------------
# SIDEBAR — CARICAMENTO SEPARATO DEI FILE
# ----------------------------------------------------------------------------
with st.sidebar:
    st.title("🌿 Opelab Dashboard")
    st.caption("Analisi critica dei prodotti, INCI e valutazione IeFP 203MATC2")
    st.divider()
    st.subheader("1 · Carica i CSV dei gruppi")
    st.caption(
        "Esporta ogni foglio da Google Sheet: File → Scarica → CSV. "
        "Caricali uno alla volta, poi avvia l'analisi."
    )
    up = st.file_uploader("Seleziona un file CSV di un gruppo", type=["csv"], key="uploader")
    if up is not None:
        try:
            gruppo, df_raw = carica_csv(up)
            if not any(f["gruppo"] == gruppo for f in st.session_state.file_caricati):
                st.session_state.file_caricati.append({"gruppo": gruppo, "df": df_raw})
                st.success(f"✔ {gruppo} aggiunto ({len(df_raw)} prodotti)")
                st.rerun()
            else:
                st.warning(f"{gruppo} era già caricato.")
        except Exception as e:
            st.error(f"Errore di lettura: {e}")

    if st.session_state.file_caricati:
        st.subheader("2 · File in sessione")
        for i, f in enumerate(st.session_state.file_caricati):
            c1, c2 = st.columns([3, 1])
            c1.write(f"📄 **{f['gruppo']}** — {len(f['df'])} prod.")
            if c2.button("✖", key=f"rm{i}"):
                st.session_state.file_caricati.pop(i)
                st.rerun()
        st.divider()
        analizza = st.button("🔍 Esegui analisi completa", type="primary", use_container_width=True)
    else:
        analizza = False

# ----------------------------------------------------------------------------
# ELABORAZIONE
# ----------------------------------------------------------------------------
if analizza and st.session_state.file_caricati:
    frames = [prepara(f["df"], f["gruppo"]) for f in st.session_state.file_caricati]
    data = pd.concat(frames, ignore_index=True)
    valutazioni = {}
    griglie_iefp = {}
    for f in st.session_state.file_caricati:
        df_prep = prepara(f["df"], f["gruppo"])
        val_g = valuta_gruppo(df_prep)
        valutazioni[f["gruppo"]] = val_g
        griglie_iefp[f["gruppo"]] = valuta_gruppo_griglia_iefp(df_prep, val_g)
    st.session_state["data"] = data
    st.session_state["valutazioni"] = valutazioni
    st.session_state["griglie_iefp"] = griglie_iefp

# ----------------------------------------------------------------------------
# DASHBOARD
# ----------------------------------------------------------------------------
st.title("🌿 Scheda acquisti del salone — analisi critica, INCI e valutazione")

if "data" not in st.session_state:
    st.info(
        "👈 Carica nella sidebar i CSV esportati dai fogli Google dei gruppi "
        "(uno alla volta), poi premi **Esegui analisi completa**."
    )
    st.stop()

data = st.session_state["data"]
valutazioni = st.session_state["valutazioni"]
# Assicura che griglie_iefp sia sempre sincronizzato e ricalibrato su valutazioni
griglie_iefp = {
    g: valuta_gruppo_griglia_iefp(data[data["Gruppo"] == g], valutazioni[g])
    for g in sorted(data["Gruppo"].unique())
}
st.session_state["griglie_iefp"] = griglie_iefp
gruppi = sorted(data["Gruppo"].unique())

tab1, tab2, tab3, tab4, tab5, tab_iefp, tab6 = st.tabs([
    "📊 Panoramica & Incoerenze",
    "🧪 Generi & Componenti INCI",
    "🧴 Esplora Prodotti",
    "⚖️ Confronto gruppi",
    "🎓 Valutazione & Bilancio Gruppi",
    "📋 Griglia Ufficiale 203MATC2",
    "📖 Metodologia",
])

# ============================================================================
# TAB 1: PANORAMICA & FOCUS DIDATTICO SULLE INCOERENZE DECISIONALI
# ============================================================================
with tab1:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Prodotti schedati", len(data))
    c2.metric("Gruppi", len(gruppi))
    c3.metric(
        "Completezza media",
        f"{data['completezza_riga'].mean():.0f}%",
        help="Media dei campi obbligatori compilati su tutte le schede",
    )
    c4.metric(
        "Schede motivate",
        f"{data['ha_motivazione'].mean()*100:.0f}%",
        help="Percentuale di prodotti con motivazione > 10 caratteri",
    )
    n_inc_tot = int(data["incoerente"].sum())
    c5.metric(
        "Incoerenze decisionali",
        f"{n_inc_tot} ({n_inc_tot/len(data)*100:.0f}%)",
        delta=f"-{n_inc_tot} da discutere" if n_inc_tot > 0 else "0 criticità",
        delta_color="inverse",
    )

    st.subheader("🚨 Focus Didattico: Incoerenze Decisionali Rilevate")
    st.caption(
        "Questa sezione isola i casi in cui la decisione finale del gruppo ('Acquistare' o 'Sostituire') "
        "contraddice la valutazione di nocività espressa dal gruppo stesso. Il prezzo della prima scelta non penalizza mai."
    )

    inc_all = data[data["incoerente"]].copy()
    if len(inc_all):
        ic_left, ic_right = st.columns([1, 1.6])
        with ic_left:
            tipi_inc = inc_all["tipo_incoerenza"].value_counts().reset_index()
            tipi_inc.columns = ["Tipologia incoerenza", "Numero casi"]
            fig_inc = px.bar(
                tipi_inc,
                x="Numero casi",
                y="Tipologia incoerenza",
                orientation="h",
                color="Tipologia incoerenza",
                title="Distribuzione delle incoerenze per tipologia",
                color_discrete_sequence=px.colors.sequential.Reds_r,
            )
            fig_inc.update_layout(showlegend=False, yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig_inc, use_container_width=True)

        with ic_right:
            st.markdown("**Elenco analitico delle incoerenze da commentare in classe:**")
            st.dataframe(
                inc_all[
                    [
                        "Gruppo",
                        "Nome Prodotto",
                        "Livello Nocività Salute",
                        "Livello Nocività Ambiente",
                        "Decisione d'Acquisto",
                        "tipo_incoerenza",
                        "Note & Motivazione della Scelta",
                    ]
                ].rename(
                    columns={
                        "tipo_incoerenza": "Criticità rilevata",
                        "Note & Motivazione della Scelta": "Motivazione scritta dal gruppo",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )
    else:
        st.success("🎉 Nessuna incoerenza decisionale rilevata in nessun gruppo! Tutte le scelte sono coerenti con i rischi individuati.")

    st.divider()

    r1c1, r1c2 = st.columns(2)
    with r1c1:
        dec = data["Decisione d'Acquisto"].value_counts().reset_index()
        fig = px.pie(
            dec,
            names="Decisione d'Acquisto",
            values="count",
            title="Decisioni d'acquisto (tutti i gruppi)",
            color_discrete_sequence=px.colors.sequential.Greens_r,
        )
        st.plotly_chart(fig, use_container_width=True)
    with r1c2:
        noc = (
            data.groupby("Livello Nocività Salute")
            .size()
            .reindex(["Innocuo", "Basso Rischio", "Medio Rischio", "Alto Rischio"])
            .fillna(0)
        )
        fig = px.bar(
            x=noc.index,
            y=noc.values,
            color=noc.index,
            title="Distribuzione nocività per la salute",
            color_discrete_map={
                "Innocuo": "#2e7d32",
                "Basso Rischio": "#9ccc65",
                "Medio Rischio": "#ffb300",
                "Alto Rischio": "#c62828",
            },
            labels={"x": "", "y": "n° prodotti"},
        )
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("🌍 Matrice di rischio incrociato: Salute vs Ambiente")
    st.caption(
        "Permette di discutere in classe la differenza tra tossicità diretta per la persona "
        "(cliente/operatrice) e impatto ecologico (biodegradabilità, bioaccumulo acquatico)."
    )
    ordine_noc = ["Innocuo", "Basso Rischio", "Medio Rischio", "Alto Rischio"]
    mat_df = data[
        data["Livello Nocività Salute"].isin(ordine_noc)
        & data["Livello Nocività Ambiente"].isin(ordine_noc)
    ]
    if len(mat_df):
        pivot_noc = pd.crosstab(
            pd.Categorical(mat_df["Livello Nocività Salute"], categories=ordine_noc, ordered=True),
            pd.Categorical(mat_df["Livello Nocività Ambiente"], categories=ordine_noc, ordered=True),
            dropna=False,
        )
        fig_mat = px.imshow(
            pivot_noc,
            text_auto=True,
            color_continuous_scale="YlOrRd",
            labels=dict(x="Nocività Ambiente", y="Nocività Salute", color="Prodotti"),
            title="Distribuzione congiunta del rischio (numero di prodotti per quadrante)",
        )
        st.plotly_chart(fig_mat, use_container_width=True)

    st.subheader("💶 Confronto economico informativo (senza penalizzazione sul prezzo iniziale)")
    st.caption(
        "Dato puramente informativo per mostrare che un prodotto più sano non costa necessariamente di più "
        "(il prezzo della prima scelta non incide sul voto)."
    )
    alt = data[data["risparmio"].notna() & (data["risparmio"] >= 0)]
    if len(alt):
        fig = px.histogram(
            alt,
            x="risparmio",
            nbins=15,
            title=f"Differenza economica tra prodotto sostituito e alternativa eco/healthy "
                  f"(media € {alt['risparmio'].mean():.2f})",
            labels={"risparmio": "€ differenza per prodotto", "count": "n° prodotti"},
            color_discrete_sequence=["#2e7d32"],
        )
        st.plotly_chart(fig, use_container_width=True)

# ============================================================================
# TAB 2: GENERI DI CONTENUTO & STATISTICA COMPONENTI
# ============================================================================
with tab2:
    st.subheader("📦 Analisi per Genere di Contenuto (Ambito d'uso in salone)")
    st.caption(
        "Ogni prodotto viene ricondotto al suo ambito funzionale (detersione, tricologia, trattamento viso, "
        "unghie, epilazione, ecc.) per confrontare profilo di rischio, qualità delle motivazioni e incoerenze."
    )

    gen_stats = (
        data.groupby("Genere Contenuto", as_index=False)
        .agg(
            Prodotti=("Nome Prodotto", "count"),
            Completezza_Media=("completezza_riga", "mean"),
            Perc_Motivate=("ha_motivazione", lambda s: s.mean() * 100),
            Noc_Salute_Media=("noc_salute", lambda s: s[s >= 0].mean() if (s >= 0).any() else np.nan),
            Noc_Ambiente_Media=("noc_ambiente", lambda s: s[s >= 0].mean() if (s >= 0).any() else np.nan),
            Incoerenze=("incoerente", "sum"),
        )
        .sort_values("Prodotti", ascending=False)
    )

    g1, g2 = st.columns([1.25, 1])
    with g1:
        st.dataframe(
            gen_stats.rename(
                columns={
                    "Genere Contenuto": "Genere / Ambito d'uso",
                    "Completezza_Media": "Completezza %",
                    "Perc_Motivate": "% Motivate",
                    "Noc_Salute_Media": "Indice Noc. Salute (0-3)",
                    "Noc_Ambiente_Media": "Indice Noc. Ambiente (0-3)",
                }
            ).style.format(
                {
                    "Completezza %": "{:.0f}%",
                    "% Motivate": "{:.0f}%",
                    "Indice Noc. Salute (0-3)": "{:.2f}",
                    "Indice Noc. Ambiente (0-3)": "{:.2f}",
                },
                na_rep="n.d.",
            ),
            use_container_width=True,
            hide_index=True,
        )
    with g2:
        fig_treemap = px.treemap(
            data,
            path=["Genere Contenuto", "Livello Nocività Salute"],
            title="Mappa dei Generi di Contenuto per livello di nocività",
            color="Livello Nocività Salute",
            color_discrete_map={
                "Innocuo": "#2e7d32",
                "Basso Rischio": "#9ccc65",
                "Medio Rischio": "#ffb300",
                "Alto Rischio": "#c62828",
            },
        )
        st.plotly_chart(fig_treemap, use_container_width=True)

    dec_gen = (
        data.groupby(["Genere Contenuto", "Decisione d'Acquisto"])
        .size()
        .reset_index(name="n")
    )
    fig_dg = px.bar(
        dec_gen,
        y="Genere Contenuto",
        x="n",
        color="Decisione d'Acquisto",
        orientation="h",
        barmode="stack",
        title="Decisioni d'acquisto suddivise per Genere di prodotto",
        labels={"Genere Contenuto": "", "n": "n° prodotti"},
        color_discrete_sequence=px.colors.qualitative.Set2,
    )
    st.plotly_chart(fig_dg, use_container_width=True)

    st.divider()

    st.subheader("🧬 Classifica & Statistica dei Componenti (INCI & Famiglie Chimiche)")

    col_inci_rilevata = data["_col_inci_usata"].iloc[0]
    if col_inci_rilevata != "Nessuna colonna INCI":
        st.info(f"Colonna/e ingredienti individuata/e nel CSV: **{col_inci_rilevata}**")
    else:
        st.warning(
            "Nel CSV non è stata trovata una colonna esplicita intitolata 'INCI' o 'Componente 1-5'. "
            "L'analisi delle famiglie chimiche scansiona comunque le **Note & Motivazioni**."
        )

    st.markdown("#### 1 · Classifica delle Famiglie Chimiche rilevate nei prodotti")
    fam_rows = []
    for nome_fam, info in FAMIGLIE_INCI.items():
        mask = data["famiglie_chimiche"].apply(lambda lst: nome_fam in lst)
        n_prod = int(mask.sum())
        if n_prod > 0:
            sub = data[mask]
            n_acq_fam = int((sub["Decisione d'Acquisto"] == "Acquistare").sum())
            fam_rows.append(
                {
                    "Famiglia Chimica": nome_fam,
                    "Classe Tecnica": info["classe"],
                    "Prodotti rilevati": n_prod,
                    "% sul totale": round(n_prod / len(data) * 100, 1),
                    "Confermati 'Acquistare'": n_acq_fam,
                    "Profilo": info["criticita"],
                    "Significato cosmetologico": info["effetto"],
                }
            )

    if fam_rows:
        df_fam = pd.DataFrame(fam_rows).sort_values("Prodotti rilevati", ascending=False)
        fc1, fc2 = st.columns([1, 1.3])
        with fc1:
            fig_fam = px.bar(
                df_fam,
                x="Prodotti rilevati",
                y="Famiglia Chimica",
                orientation="h",
                color="Profilo",
                title="Frequenza delle famiglie chimiche nei prodotti schedati",
                labels={"Prodotti rilevati": "n° prodotti", "Famiglia Chimica": ""},
            )
            fig_fam.update_layout(yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig_fam, use_container_width=True)
        with fc2:
            st.dataframe(df_fam, use_container_width=True, hide_index=True)
    else:
        st.info("Nessuna famiglia chimica standard rilevata nei campi INCI o Note dei file caricati.")

    tutti_ingr = [ing for sub in data["lista_inci"] for ing in sub]
    if tutti_ingr:
        st.markdown("#### 2 · Top Componenti INCI più frequenti (Classifica assoluta e profilo di rischio)")
        top_n = st.slider("Numero di componenti INCI da visualizzare in classifica", 10, 40, 20, step=5)
        conteggio = Counter(tutti_ingr)

        ingr_stats = []
        for ing, freq in conteggio.most_common(top_n):
            mask_ing = data["lista_inci"].apply(lambda lst: ing in lst)
            sub_ing = data[mask_ing]
            noc_m = sub_ing.loc[sub_ing["noc_salute"] >= 0, "noc_salute"].mean()
            generi_ass = ", ".join(sub_ing["Genere Contenuto"].value_counts().head(2).index.tolist())
            ingr_stats.append(
                {
                    "Pos.": len(ingr_stats) + 1,
                    "Componente INCI": ing,
                    "Frequenza (n° prod.)": freq,
                    "Diffusione %": round(freq / len(data) * 100, 1),
                    "Nocività salute media (0-3)": round(noc_m, 2) if not np.isnan(noc_m) else np.nan,
                    "Ambiti prevalenti": generi_ass,
                }
            )
        df_ingr = pd.DataFrame(ingr_stats)

        ic1, ic2 = st.columns([1.2, 1])
        with ic1:
            fig_ingr = px.bar(
                df_ingr.head(15),
                x="Frequenza (n° prod.)",
                y="Componente INCI",
                orientation="h",
                color="Nocività salute media (0-3)",
                color_continuous_scale="RdYlGn_r",
                range_color=[0, 3],
                title="Top 15 Componenti INCI per frequenza e indice medio di rischio",
                labels={"Componente INCI": ""},
            )
            fig_ingr.update_layout(yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig_ingr, use_container_width=True)
        with ic2:
            st.dataframe(df_ingr, use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Scarica classifica componenti INCI (CSV)",
                df_ingr.to_csv(index=False).encode("utf-8-sig"),
                "classifica_componenti_inci.csv",
                "text/csv",
            )

# ============================================================================
# TAB 3: ESPLORA PRODOTTI (SCHEDA TECNICA DETTAGLIATA)
# ============================================================================
with tab3:
    st.subheader("🧴 Esplora e ispeziona i singoli prodotti schedati")
    f1, f2, f3, f4 = st.columns(4)
    fil_gruppo = f1.multiselect("Gruppo", gruppi, default=gruppi)
    fil_genere = f2.multiselect("Genere di contenuto", sorted(data["Genere Contenuto"].unique()))
    fil_dec = f3.multiselect("Decisione", data["Decisione d'Acquisto"].dropna().unique())
    solo_inc = f4.checkbox("🚨 Mostra solo incoerenze decisionali", value=False)

    cerca_ingr = st.text_input(
        "🔎 Filtra per ingrediente, marca o parola chiave (es. 'dimethicone', 'paraben', 'shampoo', 'aloe')",
        value="",
    )

    df_f = data[data["Gruppo"].isin(fil_gruppo)].copy()
    if fil_genere:
        df_f = df_f[df_f["Genere Contenuto"].isin(fil_genere)]
    if fil_dec:
        df_f = df_f[df_f["Decisione d'Acquisto"].isin(fil_dec)]
    if solo_inc:
        df_f = df_f[df_f["incoerente"]]
    if cerca_ingr.strip():
        q = cerca_ingr.strip().lower()
        mask_q = df_f.apply(lambda r: q in str(r.to_dict()).lower(), axis=1)
        df_f = df_f[mask_q]

    df_f["Famiglie Chimiche Rilevate"] = df_f["famiglie_chimiche"].apply(
        lambda lst: ", ".join(lst) if lst else "—"
    )

    cols = [
        "Gruppo",
        "Genere Contenuto",
        "Nome Prodotto",
        "Marca / Produttore",
        "Livello Nocività Salute",
        "Livello Nocività Ambiente",
        "Decisione d'Acquisto",
        "incoerente",
        "tipo_incoerenza",
        "Note & Motivazione della Scelta",
        "Alternativa Eco-Friendly & Healthy (Prodotto + Marca)",
    ]
    cols = [c for c in cols if c in df_f.columns]
    st.dataframe(
        df_f[cols].rename(
            columns={
                "incoerente": "Incoerente?",
                "tipo_incoerenza": "Esito Coerenza",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        "⬇️ Scarica tabella filtrata (CSV)",
        df_f[cols].to_csv(index=False).encode("utf-8-sig"),
        "prodotti_filtrati.csv",
        "text/csv",
    )

    st.divider()
    st.markdown("#### 🔬 Scheda di approfondimento singolo prodotto (uso didattico alla LIM)")
    if len(df_f):
        opzioni_prod = [
            f"[{r['Gruppo']}] {r['Nome Prodotto']} — {r['Marca / Produttore']} {'🚨' if r['incoerente'] else '✅'}"
            for _, r in df_f.iterrows()
        ]
        scelta = st.selectbox("Seleziona un prodotto per visualizzare la scheda completa:", opzioni_prod)
        idx_scelto = opzioni_prod.index(scelta)
        riga = df_f.iloc[idx_scelto]

        sc1, sc2, sc3 = st.columns([1.2, 1.3, 1])
        with sc1:
            st.markdown(f"**Prodotto:** {riga.get('Nome Prodotto', '—')}")
            st.markdown(f"**Marca:** {riga.get('Marca / Produttore', '—')}")
            st.markdown(f"**Genere / Ambito:** {riga.get('Genere Contenuto', '—')}")
            st.markdown(f"**Completezza scheda:** {riga['completezza_riga']:.0f}%")
            dec_val = riga.get("Decisione d'Acquisto", "—")
            st.markdown(f"**Decisione gruppo:** `{dec_val}`")
            if riga["incoerente"]:
                st.error(f"🚨 **Incoerenza decisionale:** {riga['spiegazione_incoerenza']}")
            else:
                st.success("✅ **Decisione coerente** con il profilo di rischio rilevato.")
        with sc2:
            st.markdown(f"**Nocività Salute:** {riga.get('Livello Nocività Salute', '—')}")
            st.markdown(f"**Nocività Ambiente:** {riga.get('Livello Nocività Ambiente', '—')}")
            st.markdown(f"**Famiglie chimiche rilevate:** {riga['Famiglie Chimiche Rilevate']}")
            st.markdown(f"**Note & Motivazione ({riga['lunghezza_motivazione']} car.):**")
            st.info(riga.get("Note & Motivazione della Scelta", "Nessuna nota inserita"))
        with sc3:
            alt_nome = riga.get("Alternativa Eco-Friendly & Healthy (Prodotto + Marca)", "Nessuna")
            st.markdown(f"**Alternativa proposta:** {alt_nome if pd.notna(alt_nome) else 'Nessuna'}")
            if pd.notna(riga["prezzo"]):
                st.markdown(f"**Prezzo prima scelta (solo info):** € {riga['prezzo']:.2f}")
            if pd.notna(riga["prezzo_alt"]):
                st.markdown(f"**Prezzo alternativa:** € {riga['prezzo_alt']:.2f}")

        if riga["lista_inci"]:
            with st.expander("Mostra componenti / lista INCI rilevata"):
                st.write(", ".join(riga["lista_inci"]))

# ============================================================================
# TAB 4: CONFRONTO GRUPPI
# ============================================================================
with tab4:
    st.subheader("Indicatori di processo per gruppo (senza penalizzazione sul prezzo iniziale)")
    righe = []
    for g in gruppi:
        m = valutazioni[g]
        g_iefp = griglie_iefp[g]
        righe.append(
            {
                "Gruppo": g,
                "Voto Processo (/10)": m["voto"],
                "Griglia 203MATC2 (/16)": f"{g_iefp['totale_16']} / 16",
                "Voto Griglia (/10)": g_iefp["voto_decimi"],
                "Prodotti": m["dettagli"]["n_prodotti"],
                "Completezza %": m["dettagli"]["completezza"],
                "Schede Motivate": m["dettagli"]["motivazioni"],
                "Incoerenze": m["dettagli"]["incoerenze"],
                "Alternative dove serve": m["dettagli"]["alt_dove_serve"],
            }
        )
    df_ind = pd.DataFrame(righe).set_index("Gruppo")
    st.dataframe(df_ind, use_container_width=True)

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        comp_mot = pd.DataFrame(
            [
                {
                    "Gruppo": g,
                    "Completezza (0-10)": round(valutazioni[g]["scores"][0], 1),
                    "Motivazioni (0-10)": round(valutazioni[g]["scores"][1], 1),
                    "Coerenza (0-10)": round(valutazioni[g]["scores"][2], 1),
                }
                for g in gruppi
            ]
        ).melt(id_vars="Gruppo", var_name="Pilastro didattico", value_name="Punteggio")
        fig = px.bar(
            comp_mot,
            x="Gruppo",
            y="Punteggio",
            color="Pilastro didattico",
            barmode="group",
            range_y=[0, 10],
            title="Confronto sui 3 pilastri chiave: Completezza, Motivazioni e Coerenza",
        )
        st.plotly_chart(fig, use_container_width=True)

    with r2c2:
        dec_g = data.groupby(["Gruppo", "Decisione d'Acquisto"]).size().reset_index(name="n")
        fig = px.bar(
            dec_g,
            x="Gruppo",
            y="n",
            color="Decisione d'Acquisto",
            title="Decisioni d'acquisto per gruppo",
            barmode="stack",
        )
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("Radar dei criteri di valutazione")
    fig = go.Figure()
    for g in gruppi:
        s = valutazioni[g]["scores"] + [valutazioni[g]["scores"][0]]
        fig.add_trace(
            go.Scatterpolar(
                r=s,
                theta=[r[0] for r in RUBRICA] + [RUBRICA[0][0]],
                fill="toself",
                name=g,
            )
        )
    fig.update_layout(polar=dict(radialaxis=dict(range=[0, 10])), height=500)
    st.plotly_chart(fig, use_container_width=True)

# ============================================================================
# TAB 5: VALUTAZIONE & BILANCIO POSITIVO/MIGLIORABILE (RIFERIMENTO PRINCIPALE)
# ============================================================================
with tab5:
    st.subheader(
        "🎓 Valutazione didattica di processo — Bilancio Punti di Forza vs Aree di Miglioramento"
    )
    st.info(
        "💡 **Principio di equità:** il prezzo d'acquisto della prima scelta **non influisce mai negativamente** sul voto. "
        "La valutazione premia la **completezza della schedatura (25%)**, la **qualità delle motivazioni (25%)** "
        "e la **coerenza decisionale (25%)**."
    )

    with st.expander("Visualizza i pesi della Rubrica di Valutazione"):
        for nome, peso, desc in RUBRICA:
            st.write(f"**{nome} — peso {peso}%**: {desc}")

    st.divider()
    for g in gruppi:
        m = valutazioni[g]
        df_g = data[data["Gruppo"] == g]
        with st.expander(f"**{g} — Voto di processo: {m['voto']} / 10** (Incoerenze: {m['dettagli']['incoerenze']})", expanded=True):
            c_left, c_right = st.columns([1, 2.2])
            with c_left:
                st.metric("Voto proposto", f"{m['voto']} / 10")
                df_v = pd.DataFrame(
                    {
                        "Criterio": [r[0] for r in RUBRICA],
                        "Voto (0-10)": [round(s, 1) for s in m["scores"]],
                        "Peso %": [r[1] for r in RUBRICA],
                    }
                )
                st.dataframe(df_v, hide_index=True, use_container_width=True)
                st.caption(giudizio_testuale(m))

            with c_right:
                st.markdown(f"#### 📋 Bilancio didattico — {g}")
                df_bilancio = genera_tabella_bilancio_didattico(df_g, m)
                st.table(df_bilancio)

                inc_g = df_g[df_g["incoerente"]]
                if len(inc_g):
                    st.markdown("**Dettaglio incoerenze decisionali da rivedere con il gruppo:**")
                    st.dataframe(
                        inc_g[
                            [
                                "Nome Prodotto",
                                "Livello Nocività Salute",
                                "Livello Nocività Ambiente",
                                "Decisione d'Acquisto",
                                "spiegazione_incoerenza",
                            ]
                        ].rename(columns={"spiegazione_incoerenza": "Spiegazione didattica"}),
                        hide_index=True,
                        use_container_width=True,
                    )

    st.divider()
    st.subheader("Riepilogo per il registro")
    df_reg = pd.DataFrame(
        [
            {
                "Gruppo": g,
                "Voto di processo (/10)": valutazioni[g]["voto"],
                "Completezza %": valutazioni[g]["dettagli"]["completezza"],
                "Motivazioni %": valutazioni[g]["dettagli"]["motivazioni"],
                "Incoerenze": valutazioni[g]["dettagli"]["incoerenze"],
                "Prodotti": valutazioni[g]["dettagli"]["n_prodotti"],
            }
            for g in gruppi
        ]
    )
    st.dataframe(df_reg, hide_index=True, use_container_width=True)
    st.download_button(
        "⬇️ Scarica valutazioni (CSV)",
        df_reg.to_csv(index=False).encode("utf-8-sig"),
        "valutazioni_gruppi.csv",
        "text/csv",
    )

# ============================================================================
# TAB 6: GRIGLIA UFFICIALE DI VALUTAZIONE IeFP 203MATC2 (ALLINEATA AL VOTO DI RIFERIMENTO)
# ============================================================================
with tab_iefp:
    st.subheader("📋 Griglia di Valutazione Prova Pratica — Scienze Ambientali e Sostenibilità")
    st.caption(
        "**Competenza di riferimento: 203MATC2 (Standard IeFP Regione Lombardia)** · "
        "Classe/Percorso: **3 EST A** · Docente/Formatore: **SIMONE CREMA**"
    )
    st.info(
        "«Utilizzare concetti e semplici procedure scientifiche per leggere fenomeni e risolvere semplici problemi "
        "legati al proprio contesto di vita quotidiano e professionale, nel rispetto dell'ambiente»"
    )
    st.success(
        "🔗 **Allineamento verificato:** la suddivisione nelle 4 voci della Griglia 203MATC2 è ricalibrata direttamente "
        "sui pesi e sul voto della scheda **Valutazione & Bilancio Gruppi**, confermando il voto finale di riferimento."
    )

    # 1. Tabella comparativa sintetica di tutti i gruppi (Base 16 -> Voto in Decimi)
    st.markdown("### 1 · Quadro di sintesi e conversione in decimi (tutti i gruppi)")
    righe_iefp_all = []
    for g in gruppi:
        gi = griglie_iefp[g]
        righe_iefp_all.append(
            {
                "Gruppo": g,
                "Voto Riferimento (/10)": f"{gi['voto_riferimento']} / 10",
                "1. Composizione & INCI (/4)": f"{gi['punti'][0]} / 4",
                "2. Pericolosità Salute/Amb. (/4)": f"{gi['punti'][1]} / 4",
                "3. Alternative & Costi (/4)": f"{gi['punti'][2]} / 4",
                "4. Argomentazione (/4)": f"{gi['punti'][3]} / 4",
                "Punteggio Totale (/16)": f"{gi['totale_16']} / 16",
                "Livello di Padronanza": gi["livello_padronanza"],
                "Voto Griglia (/10)": gi["etichetta_voto"],
                "Esito Prova": "✅ SUPERATO (≥6/10)" if gi["superato"] else "❌ NON SUPERATO (<6/10)",
            }
        )
    df_iefp_summary = pd.DataFrame(righe_iefp_all)
    st.dataframe(df_iefp_summary, hide_index=True, use_container_width=True)

    with st.expander("📐 Tabella ufficiale di conversione Punteggio (Base 16) → Voto in Decimi (Soglia sufficienza: 9/16)"):
        conv_table = pd.DataFrame({
            "Punti (Base 16)": ["4 – 6", "7 – 8", "9 – 10", "11 – 12", "13 – 14", "15 – 16"],
            "Livello di Padronanza": [
                "Iniziale / Non Ragg. (<9 p.)",
                "Iniziale / Non Ragg. (<9 p.)",
                "Base (9–11 p.)",
                "Base (11 p.) / Intermedio (12 p.)",
                "Intermedio (12–14 p.)",
                "Avanzato (15–16 p.)",
            ],
            "Voto in Decimi": [
                "4 (Grave)",
                "5 (Insuff.)",
                "6 (Sufficiente)",
                "7 (Discreto)",
                "8–9 (Buono/Ottimo)",
                "10 (Eccellente)",
            ],
            "Esito": ["NON SUPERATO", "NON SUPERATO", "SUPERATO", "SUPERATO", "SUPERATO", "SUPERATO"],
        })
        st.table(conv_table)

    st.divider()

    # 2. Scheda dettagliata per ciascun gruppo con possibilità di calibrazione docente in itinere
    st.markdown("### 2 · Griglia analitica per singolo gruppo (suddivisione nelle 4 voci e calibrazione orale)")
    st.caption(
        "I punteggi delle 4 voci sono pre-calibrati in modo da confermare il voto della scheda 'Valutazione & Bilancio Gruppi'. "
        "Puoi comunque rifinirli manualmente (es. integrando l'osservazione o il colloquio in itinere per l'Indicatore 4)."
    )

    for g in gruppi:
        gi = griglie_iefp[g]
        with st.expander(
            f"**{g}** — Voto Riferimento: **{gi['voto_riferimento']}/10** · Griglia 203MATC2: **{gi['totale_16']} / 16** → **{gi['etichetta_voto']}** ({'SUPERATO' if gi['superato'] else 'NON SUPERATO'})",
            expanded=True,
        ):
            col_calib, col_scheda = st.columns([1, 2.3])

            with col_calib:
                st.markdown("**Ripartizione punteggi (1–4 p.):**")
                p_mod = []
                etichette_brevi = [
                    "1. Composizione & INCI",
                    "2. Pericolosità Salute/Amb.",
                    "3. Alternative Eco & Costi",
                    "4. Argomentazione (+ orale)",
                ]
                for idx_ind, label_b in enumerate(etichette_brevi):
                    val_sel = st.selectbox(
                        label_b,
                        options=[4, 3, 2, 1],
                        index=[4, 3, 2, 1].index(gi["punti"][idx_ind]),
                        format_func=lambda x, i=idx_ind: f"{x}/4 — {GRIGLIA_203MATC2[i]['livelli'][x]}",
                        key=f"iefp_{g}_{idx_ind}",
                    )
                    p_mod.append(val_sel)

                tot_mod = sum(p_mod)
                voto_m, liv_m, etich_m, sup_m = converti_punti_16_in_decimi(tot_mod)

                st.divider()
                m1, m2 = st.columns(2)
                m1.metric("Totale Griglia", f"{tot_mod} / 16")
                m2.metric("Voto Finale", f"{voto_m} / 10", delta=f"Rif: {gi['voto_riferimento']}/10", delta_color="off")
                st.markdown(f"**Livello:** {liv_m}")
                if sup_m:
                    st.success(f"☑ **SUPERATO (≥6/10)** — {etich_m}")
                else:
                    st.error(f"☑ **NON SUPERATO (<6/10)** — {etich_m}")

            with col_scheda:
                st.markdown(f"#### Scheda Griglia Ufficiale 203MATC2 — {g}")
                righe_dettaglio = []
                for idx_ind, item in enumerate(GRIGLIA_203MATC2):
                    pt_att = p_mod[idx_ind]
                    righe_dettaglio.append(
                        {
                            "Conoscenze Scientifiche": item["conoscenze"],
                            "Abilità Operative & Indicatori": f"{item['abilita']} ({item['campi']})",
                            "Livello Attribuito": f"{pt_att}/4 — {item['livelli'][pt_att]}",
                            "Evidenza riscontrata nei dati del gruppo": gi["evidenze"][idx_ind],
                            "Punti": f"{pt_att} / 4",
                        }
                    )
                df_scheda_g = pd.DataFrame(righe_dettaglio)
                st.table(df_scheda_g)

                st.text_area(
                    f"Annotazioni del docente in corso di attività — {g}",
                    value=f"Gruppo {g}: punteggio {tot_mod}/16 ({liv_m}), voto {etich_m} (conferma valutazione di processo {gi['voto_riferimento']}/10). "
                          f"Evidenze principali: {gi['evidenze'][1]} {gi['evidenze'][3]}",
                    height=85,
                    key=f"nota_doc_{g}",
                )

    st.divider()
    # Esportazione CSV con punteggi eventualmente calibrati dal docente
    righe_export_iefp = []
    for g in gruppi:
        gi = griglie_iefp[g]
        p_finali = [
            st.session_state.get(f"iefp_{g}_{i}", gi["punti"][i]) for i in range(4)
        ]
        tot_f = sum(p_finali)
        v_f, liv_f, et_f, sup_f = converti_punti_16_in_decimi(tot_f)
        righe_export_iefp.append(
            {
                "Gruppo": g,
                "Competenza": "203MATC2",
                "Voto Riferimento Processo (/10)": gi["voto_riferimento"],
                "Ind.1 Composizione/INCI (/4)": p_finali[0],
                "Ind.2 Pericolosità Salute/Amb. (/4)": p_finali[1],
                "Ind.3 Alternative/Costi (/4)": p_finali[2],
                "Ind.4 Argomentazione (/4)": p_finali[3],
                "Totale (/16)": tot_f,
                "Livello Padronanza": liv_f,
                "Voto Decimi (/10)": v_f,
                "Giudizio": et_f,
                "Esito": "SUPERATO" if sup_f else "NON SUPERATO",
                "Annotazioni Docente": st.session_state.get(f"nota_doc_{g}", ""),
            }
        )
    df_exp_iefp = pd.DataFrame(righe_export_iefp)
    st.download_button(
        "⬇️ Scarica verbale Griglia 203MATC2 completa (CSV)",
        df_exp_iefp.to_csv(index=False).encode("utf-8-sig"),
        "griglia_valutazione_203MATC2.csv",
        "text/csv",
    )

# ============================================================================
# TAB 7: METODOLOGIA
# ============================================================================
with tab6:
    st.markdown("""
### Principi didattici della valutazione
1. **Neutralità rispetto al prezzo della prima scelta**: scegliere un prodotto costoso (o economico) come prodotto di partenza non comporta alcuna penalizzazione. Il prezzo viene rilevato solo a titolo informativo.
2. **Centralità di Completezza (25%), Motivazione (25%) e Coerenza Decisionale (25%)**:
   - **Completezza**: ogni scheda deve riportare tutti i dati anagrafici, valutativi e decisionali richiesti.
   - **Motivazione**: vengono premiate le note articolate (≥35 caratteri) che dimostrano capacità di analisi critica dell'INCI e delle funzioni del prodotto. Se un gruppo compie una scelta controversa ma la giustifica in modo approfondito, la penalizzazione viene attenuata.
   - **Coerenza decisionale**: confermare con *"Acquistare"* un prodotto classificato *Medio/Alto Rischio* (salute o ambiente) oppure scartare un prodotto *Innocuo* senza motivo rappresenta un'incoerenza didattica evidenziata sia nella panoramica sia nella scheda del singolo gruppo.
3. **Allineamento con la Griglia Ufficiale Prova Pratica IeFP — Competenza 203MATC2**:
   - Il voto calcolato nella scheda **Valutazione & Bilancio Gruppi** costituisce il riferimento principale e viene convertito nel corrispondente punteggio su **16** secondo la tabella ufficiale (`4-6 → 4`, `7-8 → 5`, `9-10 → 6`, `11-12 → 7`, `13-14 → 8/9`, `15-16 → 10`), ripartendolo proporzionalmente nei 4 indicatori ufficiali da **1 a 4 punti ciascuno**:
     1. *Composizione chimico-merceologica dei prodotti d'uso professionale e lettura etichette (INCI / schede)* (`/4`) ← Completezza & Ampiezza
     2. *Fonti di inquinamento ambientale, ecosistemi e impatto delle sostanze chimiche su salute e ambiente* (`/4`) ← Coerenza rischio/scelta
     3. *Strategie di prevenzione dell'inquinamento, sostituzione sostenibile e sostenibilità economica* (`/4`) ← Ricerca alternative eco/healthy
     4. *Argomentazione tecnico-scientifica e consumo consapevole nel contesto professionale* (`/4`) ← Qualità e profondità delle motivazioni

### Note sulla privacy
I CSV non contengono nomi degli studenti: si valutano i gruppi (Gruppo 1, 2, ...).
Per l'assegnazione del voto individuale, il docente confronta il giudizio di gruppo
con l'attività osservata in classe durante la compilazione.
""")
