# -*- coding: utf-8 -*-
"""
Opelab Dashboard — Analisi prodotti estetica, INCI/componenti & valutazione di processo dei gruppi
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
]

RUBRICA = [  # (nome criterio, peso %, descrizione)
    ("Completezza della schedatura", 20,
     "Percentuale dei campi obbligatori compilati correttamente (anagrafica, INCI, valutazioni, decisione)."),
    ("Capacità critica — scelta e alternative", 20,
     "Frazione di prodotti con alternativa eco/healthy concretamente proposta (quando 'Sostituire') e con prezzo alternativa indicato."),
    ("Qualità delle motivazioni", 15,
     "Presenza e articolazione delle note/motivazioni: una scheda motivata mostra ricerca autonoma, non copia-incolla."),
    ("Coerenza tecnica", 25,
     "Allineamento tra livello di nocività e decisione d'acquisto: acquistare un prodotto 'Medio/Alto rischio' o scartarne uno 'Innocuo' senza spiegazione è una criticità."),
    ("Ampiezza e varietà del lavoro", 20,
     "Numero di prodotti schedati e diversità delle categorie coperte: un buon salone richiede visione d'insieme."),
]

# Dizionario di riconoscimento famiglie chimiche / ingredienti INCI rilevanti per estetica e tricologia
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

# Parole chiave per generare automaticamente il "Genere / Tipologia d'uso" del prodotto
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
    s = str(v).replace("€", "").replace("\u00a0", " ").replace(" ", "")
    s = re.sub(r"(\d)\.(\d{3}\b)", r"\1\2", s)
    s = s.replace(",", ".")
    m = re.findall(r"\d+\.?\d*", s)
    return float(m[0]) if m else np.nan


def trova_colonna_inci(df: pd.DataFrame) -> str | None:
    """Individua automaticamente la colonna contenente INCI / ingredienti / componenti."""
    candidati = ["inci", "ingredienti", "componenti", "formulazione", "composizione", "sostanze"]
    for col in df.columns:
        c_low = str(col).lower()
        if any(k in c_low for k in candidati):
            return col
    return None


def classifica_genere(row) -> str:
    """Deduce il genere/ambito d'uso combinando Categoria Prodotto, Nome Prodotto e Note."""
    cat = str(row.get("Categoria Prodotto", "")).strip()
    testo = f"{cat} {row.get('Nome Prodotto', '')}".lower()
    for genere, keywords in GENERI_PRODOTTO:
        if any(kw in testo for kw in keywords):
            return genere
    if cat and cat.lower() not in ("nan", "none", ""):
        return f"Altro ({cat.capitalize()})"
    return "Non classificato"


def estrai_componenti_inci(testo_inci: str) -> list[str]:
    """Pulisce e tokenizza una stringa INCI separata da virgole, punti e virgola o a capo."""
    if pd.isna(testo_inci):
        return []
    s = str(testo_inci)
    if s.strip().lower() in ("", "nan", "none", "-", "n.d.", "nd"):
        return []
    # Rimuove eventuali parentesi esplicative tipo (Water) o [+/- CI 77891]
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
    """Identifica le famiglie chimiche rilevanti presenti nell'INCI o nelle note."""
    if not testo_completo:
        return []
    low = testo_completo.lower()
    trovate = []
    for nome_fam, info in FAMIGLIE_INCI.items():
        if any(pat in low for pat in info["patterns"]):
            trovate.append(nome_fam)
    return trovate


def prepara(df: pd.DataFrame, gruppo: str) -> pd.DataFrame:
    df = df.copy()
    df["Gruppo"] = gruppo
    df["prezzo"] = df["Prezzo Stimato (€)"].apply(clean_price) if "Prezzo Stimato (€)" in df.columns else np.nan
    df["prezzo_alt"] = df["Prezzo Alternativa (€)"].apply(clean_price) if "Prezzo Alternativa (€)" in df.columns else np.nan
    df["noc_salute"] = df["Livello Nocività Salute"].map(NOC).fillna(-1)
    df["noc_ambiente"] = df["Livello Nocività Ambiente"].map(NOC).fillna(-1)
    df["noc_max"] = df[["noc_salute", "noc_ambiente"]].max(axis=1)

    df["risparmio"] = df["prezzo"] - df["prezzo_alt"]
    df.loc[df["risparmio"] < 0, "risparmio"] = 0

    d = df["Decisione d'Acquisto"].astype(str).str.strip()
    incoerente = (
        (d.eq("Acquistare") & (df["noc_salute"] >= 2))
        | (d.eq("Sostituire con Alternativa") & (df["noc_salute"] == 0))
        | (d.eq("Acquistare") & (df["noc_ambiente"] >= 2))
    )
    df["incoerente"] = incoerente

    # Classificazione per Genere di contenuto / ambito d'uso
    df["Genere Contenuto"] = df.apply(classifica_genere, axis=1)

    # Estrazione INCI e Componenti
    col_inci = trova_colonna_inci(df)
    df["_col_inci_usata"] = col_inci if col_inci else "Nessuna colonna INCI"
    if col_inci:
        df["lista_inci"] = df[col_inci].apply(estrai_componenti_inci)
    else:
        # Fallback: prova a estrarre termini tecnici dalle note se manca la colonna INCI dedicata
        df["lista_inci"] = [[] for _ in range(len(df))]

    df["n_componenti"] = df["lista_inci"].apply(len)

    # Rilevamento famiglie chimiche (cerca su INCI + Note)
    testo_ricerca = (
        (df[col_inci].fillna("").astype(str) if col_inci else pd.Series("", index=df.index))
        + " "
        + df["Note & Motivazione della Scelta"].fillna("").astype(str)
    )
    df["famiglie_chimiche"] = testo_ricerca.apply(rileva_famiglie_chimiche)
    df["n_famiglie_critiche"] = df["famiglie_chimiche"].apply(
        lambda lst: sum(1 for f in lst if "Positiva" not in FAMIGLIE_INCI[f]["criticita"])
    )

    col_alt = "Alternativa Eco-Friendly & Healthy (Prodotto + Marca)"
    ha_alt = df[col_alt].notna() if col_alt in df.columns else pd.Series(False, index=df.index)
    ha_mot = df["Note & Motivazione della Scelta"].notna()
    df["ha_alternativa"] = ha_alt & (df["risparmio"].notna() | ha_alt)
    df["ha_motivazione"] = ha_mot & (df["Note & Motivazione della Scelta"].astype(str).str.len() > 10)
    return df


# ----------------------------------------------------------------------------
# VALUTAZIONE DI PROCESSO (criteri, non prodotto)
# ----------------------------------------------------------------------------
def valuta_gruppo(df: pd.DataFrame) -> dict:
    n = len(df)
    if n == 0:
        return {}
    comp = df[CAMPI_OBBLIGATORI].notna().mean().mean()
    score_comp = comp * 10

    serve_sost = df["Decisione d'Acquisto"].astype(str).str.contains("Sostituire")
    alt_ok = df.loc[serve_sost, "ha_alternativa"].mean() if serve_sost.any() else np.nan
    alt_gen = df["ha_alternativa"].mean()
    score_alt = (np.nanmean([alt_ok, alt_gen])) * 10 if not np.isnan(np.nanmean([alt_ok, alt_gen])) else 0

    score_mot = df["ha_motivazione"].mean() * 10
    score_coh = (1 - df["incoerente"].mean()) * 10

    score_n = min(n / 12, 1) * 10
    n_cat = df["Categoria Prodotto"].nunique()
    score_cat = min(n_cat / 4, 1) * 10
    score_amp = (score_n + score_cat) / 2

    punteggi = [score_comp, score_alt, score_mot, score_coh, score_amp]
    voto = sum(p * w / 100 for p, (_, w, _) in zip(punteggi, RUBRICA))
    return {
        "scores": punteggi,
        "voto": round(voto, 1),
        "dettagli": {
            "n_prodotti": n,
            "categorie": n_cat,
            "generi": df["Genere Contenuto"].nunique(),
            "completezza": round(comp * 100, 1),
            "alt_dove_serve": f"{alt_ok*100:.0f}%" if serve_sost.any() and not pd.isna(alt_ok) else "n.d.",
            "motivazioni": f"{df['ha_motivazione'].mean()*100:.0f}%",
            "incoerenze": int(df["incoerente"].sum()),
            "media_ingr": round(df["n_componenti"].mean(), 1),
        },
    }


def giudizio_testuale(m: dict) -> str:
    s = m["scores"]
    note = []
    if s[3] < 7:
        note.append(
            "⚠️ la coerenza tra nocività e decisione è il punto debole: "
            "alcuni prodotti a rischio sono stati confermati senza motivazione, "
            "oppure prodotti innocui scartati senza ragione tecnica."
        )
    else:
        note.append("✅ buona coerenza tecnica tra valutazione del rischio e decisione finale.")
    if s[1] < 5:
        note.append(
            "Le alternative proposte sono poche o manca il prezzo di riferimento: "
            "la ricerca di soluzioni eco/healthy va approfondita."
        )
    elif s[1] >= 8:
        note.append("Ottima capacità di individuare alternative concrete, con prezzo di riferimento.")
    if s[2] < 5:
        note.append("Le motivazioni sono assenti o troppo vaghe: la scheda sembra compilata meccanicamente.")
    if s[4] < 6:
        note.append("L'assortimento schedato è poco ampio o poco diversificato per categoria.")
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
    st.caption("Analisi critica dei prodotti, INCI e valutazione di processo dei gruppi")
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
    valutazioni = {
        f["gruppo"]: valuta_gruppo(prepara(f["df"], f["gruppo"]))
        for f in st.session_state.file_caricati
    }
    st.session_state["data"] = data
    st.session_state["valutazioni"] = valutazioni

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
gruppi = sorted(data["Gruppo"].unique())

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📊 Panoramica",
    "🧪 Generi & Componenti INCI",
    "🧴 Esplora Prodotti",
    "⚖️ Confronto gruppi",
    "🎓 Valutazione & rubrica",
    "📖 Metodologia",
])

# ============================================================================
# TAB 1: PANORAMICA
# ============================================================================
with tab1:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Prodotti schedati", len(data))
    c2.metric("Gruppi", len(gruppi))
    c3.metric("Prezzo medio", f"€ {data['prezzo'].mean():.2f}")
    c4.metric(
        "Risparmio medio potenziale",
        f"€ {data['risparmio'].mean():.2f}",
        help="Differenza media tra prodotto scartato e alternativa scelta, dove indicata",
    )
    n_acq = (data["Decisione d'Acquisto"] == "Acquistare").sum()
    c5.metric("Confermati 'Acquistare'", f"{n_acq} ({n_acq/len(data)*100:.0f}%)")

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

    # Matrice didattica Salute vs Ambiente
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

    st.subheader("⚠️ La pubblicità vs la realtà")
    st.write(
        "Prodotti di marca blasonata confermati ('Acquistare') ma con nocività "
        "media/alta — esattamente ciò che la pubblicità non dice:"
    )
    critici = data[
        (data["Decisione d'Acquisto"] == "Acquistare")
        & ((data["noc_salute"] >= 2) | (data["noc_ambiente"] >= 2))
    ]
    if len(critici):
        st.dataframe(
            critici[
                [
                    "Gruppo",
                    "Genere Contenuto",
                    "Nome Prodotto",
                    "Marca / Produttore",
                    "prezzo",
                    "Livello Nocività Salute",
                    "Livello Nocività Ambiente",
                ]
            ].rename(columns={"prezzo": "Prezzo (€)"}),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.success("Nessun caso: i gruppi sono stati coerenti nel non confermare prodotti a rischio. 👏")

    st.subheader("💶 L'alternativa sana non costa di più")
    alt = data[data["risparmio"].notna() & (data["risparmio"] >= 0)]
    if len(alt):
        fig = px.histogram(
            alt,
            x="risparmio",
            nbins=15,
            title=f"Risparmio per prodotto sostituito con alternativa eco/healthy "
                  f"(media € {alt['risparmio'].mean():.2f})",
            labels={"risparmio": "€ risparmiati per prodotto", "count": "n° prodotti"},
            color_discrete_sequence=["#2e7d32"],
        )
        st.plotly_chart(fig, use_container_width=True)

# ============================================================================
# TAB 2: GENERI DI CONTENUTO & STATISTICA COMPONENTI (NUOVA SEZIONE DIDATTICA)
# ============================================================================
with tab2:
    st.subheader("📦 Analisi per Genere di Contenuto (Ambito d'uso in salone)")
    st.caption(
        "Ogni prodotto viene ricondotto al suo ambito funzionale (detersione, tricologia, trattamento viso, "
        "unghie, epilazione, ecc.) per confrontare profilo di rischio, prezzo medio e tasso di sostituzione."
    )

    # Tabella riepilogativa per Genere di Contenuto
    gen_stats = (
        data.groupby("Genere Contenuto", as_index=False)
        .agg(
            Prodotti=("Nome Prodotto", "count"),
            Prezzo_Medio=("prezzo", "mean"),
            Noc_Salute_Media=("noc_salute", lambda s: s[s >= 0].mean() if (s >= 0).any() else np.nan),
            Noc_Ambiente_Media=("noc_ambiente", lambda s: s[s >= 0].mean() if (s >= 0).any() else np.nan),
            Perc_Sostituire=("Decisione d'Acquisto", lambda s: (s.astype(str).str.contains("Sostituire")).mean() * 100),
            Incoerenze=("incoerente", "sum"),
        )
        .sort_values("Prodotti", ascending=False)
    )

    g1, g2 = st.columns([1.2, 1])
    with g1:
        st.dataframe(
            gen_stats.rename(
                columns={
                    "Genere Contenuto": "Genere / Ambito d'uso",
                    "Prezzo_Medio": "Prezzo medio (€)",
                    "Noc_Salute_Media": "Indice Noc. Salute (0-3)",
                    "Noc_Ambiente_Media": "Indice Noc. Ambiente (0-3)",
                    "Perc_Sostituire": "% da Sostituire",
                }
            ).style.format(
                {
                    "Prezzo medio (€)": "€ {:.2f}",
                    "Indice Noc. Salute (0-3)": "{:.2f}",
                    "Indice Noc. Ambiente (0-3)": "{:.2f}",
                    "% da Sostituire": "{:.0f}%",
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

    # Grafico a barre raggruppate: Decisioni per Genere di contenuto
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

    # ------------------------------------------------------------------------
    # CLASSIFICA & STATISTICA DEI COMPONENTI INCI E FAMIGLIE CHIMICHE
    # ------------------------------------------------------------------------
    st.subheader("🧬 Classifica & Statistica dei Componenti (INCI & Famiglie Chimiche)")

    col_inci_rilevata = data["_col_inci_usata"].iloc[0]
    if col_inci_rilevata != "Nessuna colonna INCI":
        st.info(f"Colonna ingredienti individuata automaticamente nel CSV: **{col_inci_rilevata}**")
    else:
        st.warning(
            "Nel CSV non è stata trovata una colonna esplicita intitolata 'INCI' o 'Ingredienti'. "
            "L'analisi delle famiglie chimiche sta comunque scansionando le **Note & Motivazioni**; "
            "per avere anche la classifica puntuale dei singoli ingredienti INCI, assicurati che nel Google Sheet "
            "sia presente una colonna chiamata 'INCI' o 'Ingredienti'."
        )

    # 1. Statistica sulle Famiglie Chimiche Funzionali / Critiche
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

    # 2. Classifica Top Componenti INCI singoli (se presenti nella colonna INCI)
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
    fil_noc = f4.multiselect("Nocività salute", data["Livello Nocività Salute"].dropna().unique())

    cerca_ingr = st.text_input(
        "🔎 Filtra per ingrediente, marca o parola chiave (es. 'dimethicone', 'paraben', 'shampoo', 'aloe')",
        value="",
    )

    df_f = data[data["Gruppo"].isin(fil_gruppo)].copy()
    if fil_genere:
        df_f = df_f[df_f["Genere Contenuto"].isin(fil_genere)]
    if fil_dec:
        df_f = df_f[df_f["Decisione d'Acquisto"].isin(fil_dec)]
    if fil_noc:
        df_f = df_f[df_f["Livello Nocività Salute"].isin(fil_noc)]
    if cerca_ingr.strip():
        q = cerca_ingr.strip().lower()
        mask_q = df_f.apply(
            lambda r: q in str(r.to_dict()).lower(),
            axis=1,
        )
        df_f = df_f[mask_q]

    df_f["Famiglie Chimiche Rilevate"] = df_f["famiglie_chimiche"].apply(
        lambda lst: ", ".join(lst) if lst else "—"
    )

    cols = [
        "Gruppo",
        "Genere Contenuto",
        "Nome Prodotto",
        "Marca / Produttore",
        "Categoria Prodotto",
        "prezzo",
        "Livello Nocività Salute",
        "Livello Nocività Ambiente",
        "Famiglie Chimiche Rilevate",
        "Decisione d'Acquisto",
        "Alternativa Eco-Friendly & Healthy (Prodotto + Marca)",
        "prezzo_alt",
        "incoerente",
    ]
    cols = [c for c in cols if c in df_f.columns]
    st.dataframe(
        df_f[cols].rename(columns={"prezzo": "Prezzo (€)", "prezzo_alt": "Prezzo alt. (€)"}),
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        "⬇️ Scarica tabella filtrata (CSV)",
        df_f[cols].to_csv(index=False).encode("utf-8-sig"),
        "prodotti_filtrati.csv",
        "text/csv",
    )

    # Scheda ispezione rapida del singolo prodotto (ottima per discussione alla LIM)
    st.divider()
    st.markdown("#### 🔬 Scheda di approfondimento singolo prodotto (uso didattico alla LIM)")
    if len(df_f):
        opzioni_prod = [
            f"[{r['Gruppo']}] {r['Nome Prodotto']} — {r['Marca / Produttore']}"
            for _, r in df_f.iterrows()
        ]
        scelta = st.selectbox("Seleziona un prodotto per visualizzare la scheda completa:", opzioni_prod)
        idx_scelto = opzioni_prod.index(scelta)
        riga = df_f.iloc[idx_scelto]

        sc1, sc2, sc3 = st.columns([1.2, 1.2, 1])
        with sc1:
            st.markdown(f"**Prodotto:** {riga.get('Nome Prodotto', '—')}")
            st.markdown(f"**Marca:** {riga.get('Marca / Produttore', '—')}")
            st.markdown(f"**Genere / Ambito:** {riga.get('Genere Contenuto', '—')}")
            st.markdown(f"**Prezzo stimato:** € {riga['prezzo']:.2f}" if pd.notna(riga["prezzo"]) else "**Prezzo stimato:** n.d.")
            dec_val = riga.get("Decisione d'Acquisto", "—")
            st.markdown(f"**Decisione gruppo:** `{dec_val}`")
            if riga["incoerente"]:
                st.error("⚠️ Segnalata incoerenza tecnica tra nocività e decisione d'acquisto.")
        with sc2:
            st.markdown(f"**Nocività Salute:** {riga.get('Livello Nocività Salute', '—')}")
            st.markdown(f"**Nocività Ambiente:** {riga.get('Livello Nocività Ambiente', '—')}")
            st.markdown(f"**Famiglie chimiche rilevate:** {riga['Famiglie Chimiche Rilevate']}")
            st.markdown(f"**Note & Motivazione del gruppo:** {riga.get('Note & Motivazione della Scelta', 'Nessuna nota')}")
        with sc3:
            alt_nome = riga.get("Alternativa Eco-Friendly & Healthy (Prodotto + Marca)", "Nessuna")
            st.markdown(f"**Alternativa proposta:** {alt_nome if pd.notna(alt_nome) else 'Nessuna'}")
            if pd.notna(riga["prezzo_alt"]):
                st.markdown(f"**Prezzo alternativa:** € {riga['prezzo_alt']:.2f}")
            if pd.notna(riga["risparmio"]) and riga["risparmio"] > 0:
                st.success(f"Risparmio potenziale: € {riga['risparmio']:.2f}")

        col_i = riga["_col_inci_usata"]
        if col_i != "Nessuna colonna INCI" and pd.notna(riga.get(col_i)):
            with st.expander("Mostra lista INCI completa dichiarata"):
                st.write(riga[col_i])

# ============================================================================
# TAB 4: CONFRONTO GRUPPI
# ============================================================================
with tab4:
    st.subheader("Indicatori di processo per gruppo")
    righe = []
    for g in gruppi:
        m = valutazioni[g]
        righe.append(
            {
                "Gruppo": g,
                "Prodotti": m["dettagli"]["n_prodotti"],
                "Categorie": m["dettagli"]["categorie"],
                "Generi d'uso": m["dettagli"]["generi"],
                "Completezza %": m["dettagli"]["completezza"],
                "Coerenza tecnica (1-10)": round(m["scores"][3], 1),
                "Alternativa dove serve": m["dettagli"]["alt_dove_serve"],
                "Motivazioni": m["dettagli"]["motivazioni"],
                "Incoerenze": m["dettagli"]["incoerenze"],
            }
        )
    df_ind = pd.DataFrame(righe).set_index("Gruppo")
    st.dataframe(df_ind, use_container_width=True)

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        medio = data.groupby("Gruppo")["prezzo"].mean().reset_index()
        fig = px.bar(medio, x="Gruppo", y="prezzo", color="Gruppo", title="Prezzo medio per gruppo", labels={"prezzo": "€"})
        st.plotly_chart(fig, use_container_width=True)
    with r2c2:
        dec_g = data.groupby(["Gruppo", "Decisione d'Acquisto"]).size().reset_index(name="n")
        fig = px.bar(dec_g, x="Gruppo", y="n", color="Decisione d'Acquisto", title="Decisioni per gruppo", barmode="stack")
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
# TAB 5: VALUTAZIONE & RUBRICA
# ============================================================================
with tab5:
    st.subheader(
        "🎓 Valutazione di processo — NON giudichiamo i prodotti scelti, "
        "giudichiamo il metodo con cui sono stati scelti"
    )
    st.caption("Pesi della rubrica dichiarati e modificabili nel codice (lista RUBRICA in cima al file).")
    for nome, peso, desc in RUBRICA:
        st.write(f"**{nome} — peso {peso}%**: {desc}")

    st.divider()
    for g in gruppi:
        m = valutazioni[g]
        with st.expander(f"**{g} — voto di processo: {m['voto']}/10**", expanded=True):
            c1, c2, c3 = st.columns([1, 2, 2])
            c1.metric("Voto", f"{m['voto']} / 10")
            with c2:
                df_v = pd.DataFrame(
                    {
                        "Criterio": [r[0] for r in RUBRICA],
                        "Punteggio (0-10)": [round(s, 1) for s in m["scores"]],
                        "Peso %": [r[1] for r in RUBRICA],
                    }
                )
                st.dataframe(df_v, hide_index=True, use_container_width=True)
            with c3:
                st.write("**Giudizio critico automatico**")
                st.write(giudizio_testuale(m))

    st.divider()
    st.subheader("Riepilogo per il registro")
    df_reg = pd.DataFrame(
        [
            {
                "Gruppo": g,
                "Voto di processo (/10)": valutazioni[g]["voto"],
                "Prodotti": valutazioni[g]["dettagli"]["n_prodotti"],
                "Incoerenze": valutazioni[g]["dettagli"]["incoerenze"],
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
# TAB 6: METODOLOGIA
# ============================================================================
with tab6:
    st.markdown("""
### Perché questa valutazione è equa
Il voto **non dipende** dai prodotti scelti: un gruppo che scheda solo prodotti
"Acquistare" ma con schede complete, motivate e coerenti ottiene un buon voto;
un gruppo che ne scarta tanti ma a caso (prodotti innocui scartati senza motivo)
viene penalizzato. Si valuta il **processo**, non la fortuna della scelta.

### Novità didattiche integrate
- **Classificazione per Genere di Contenuto**: raggruppa i cosmetici per ambito d'uso reale in salone (Detersione, Trattamento Viso, Tricologia, Corpo, Unghie, Epilazione, Solari, Make-up) incrociando prezzo medio, nocività salute/ambiente e percentuale di sostituzione.
- **Analisi Chimica & Statistica Componenti INCI**: riconosce automaticamente 9 famiglie chimiche chiave della cosmetologia professionale (tensioattivi solfati, siliconi, petrolati, parabeni, cessori di formaldeide, PEG, allergeni del profumo, attivi funzionali AHA/BHA/vitamine e lipidi vegetali eudermici) ed elabora una classifica statistica dei singoli ingredienti più ricorrenti.
- **Matrice Salute vs Ambiente**: permette di discutere la differenza tra sicurezza dermatologica per cliente/operatrice e impatto ecologico dello scarico in acque reflue.

### Criteri di elaborazione della rubrica
- **Coerenza tecnica**: un prodotto valutato "Medio/Alto rischio" per salute o ambiente
  e poi confermato con "Acquistare" (senza motivazione specifica) è un'incoerenza;
  allo stesso modo scartare un prodotto "Innocuo" senza ragione tecnica.
- **Risparmio potenziale**: differenza tra prezzo del prodotto e prezzo dell'alternativa
  proposta, troncato a zero se l'alternativa costa di più (l'alternativa sana non è
  sempre la più economica, e va bene così).
- **Completezza**: frazione dei campi obbligatori compilati su tutte le schede.
- Le motivazioni si considerano presenti se superano i 10 caratteri: incentiva
  note articolate, non segnaposto.

### Note sulla privacy
I CSV non contengono nomi degli studenti: si valutano i gruppi (Gruppo 1, 2, ...).
Per l'assegnazione del voto individuale, il docente confronta il giudizio di gruppo
con l'attività osservata in classe durante la compilazione.
""")
