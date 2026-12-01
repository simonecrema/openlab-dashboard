# -*- coding: utf-8 -*-
"""
Opelab Dashboard — Analisi prodotti estetica & valutazione di processo dei gruppi
Streamlit app: carica i CSV esportati dai fogli Google (uno per gruppo),
poi esegui l'elaborazione completa su tutti i file caricati.
"""
import re
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Opelab Dashboard", page_icon="🌿",
                   layout="wide", initial_sidebar_state="expanded")

# ----------------------------------------------------------------------------
# COSTANTI
# ----------------------------------------------------------------------------
NOC = {"Innocuo": 0, "Basso Rischio": 1, "Medio Rischio": 2, "Alto Rischio": 3, "": -1}
CAMPI_OBBLIGATORI = ["Nome Prodotto", "Marca / Produttore", "Categoria Prodotto",
                     "Prezzo Stimato (€)", "Livello Nocività Salute",
                     "Livello Nocività Ambiente", "Decisione d'Acquisto"]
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

# ----------------------------------------------------------------------------
# PARSING
# ----------------------------------------------------------------------------
def estrai_nome_gruppo(titolo: str, nome_file: str) -> str:
    """Cerca 'GROUP n' nel titolo del foglio, altrimenti usa il nome file."""
    m = re.search(r"group\s*(\d+)", titolo, re.I)
    if m:
        return f"Gruppo {m.group(1)}"
    base = re.sub(r"\.csv$", "", nome_file, flags=re.I).strip()
    return base if base else "Gruppo senza nome"

def carica_csv(file) -> tuple:
    """Legge un CSV esportato da Google Sheet: titolo riga 1, istruzioni riga 2,
    sezioni riga 3, header veri riga 4."""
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
    s = re.sub(r"(\d)\.(\d{3}\b)", r"\1\2", s)  # rimuovi separatore migliaia
    s = s.replace(",", ".")
    m = re.findall(r"\d+\.?\d*", s)
    return float(m[0]) if m else np.nan

def prepara(df: pd.DataFrame, gruppo: str) -> pd.DataFrame:
    df = df.copy()
    df["Gruppo"] = gruppo
    df["prezzo"] = df["Prezzo Stimato (€)"].apply(clean_price)
    df["prezzo_alt"] = df["Prezzo Alternativa (€)"].apply(clean_price)
    df["noc_salute"] = df["Livello Nocività Salute"].map(NOC).fillna(-1)
    df["noc_ambiente"] = df["Livello Nocività Ambiente"].map(NOC).fillna(-1)
    df["risparmio"] = df["prezzo"] - df["prezzo_alt"]
    df.loc[df["risparmio"] < 0, "risparmio"] = 0  # alternativa più cara = 0 risparmio
    d = df["Decisione d'Acquisto"].astype(str).str.strip()
    incoerente = ((d.eq("Acquistare") & (df["noc_salute"] >= 2)) |
                  (d.eq("Sostituire con Alternativa") & (df["noc_salute"] == 0)) |
                  (d.eq("Acquistare") & (df["noc_ambiente"] >= 2)))
    df["incoerente"] = incoerente
    ha_alt = df["Alternativa Eco-Friendly & Healthy (Prodotto + Marca)"].notna()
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
    # 1. Completezza
    comp = df[CAMPI_OBBLIGATORI].notna().mean().mean()
    score_comp = comp * 10
    # 2. Capacità critica: alternative concrete dove servirebbe sostituire
    serve_sost = df["Decisione d'Acquisto"].astype(str).str.contains("Sostituire")
    alt_ok = df.loc[serve_sost, "ha_alternativa"].mean() if serve_sost.any() else np.nan
    alt_gen = df["ha_alternativa"].mean()
    score_alt = (np.nanmean([alt_ok, alt_gen])) * 10 if not np.isnan(np.nanmean([alt_ok, alt_gen])) else 0
    # 3. Motivazioni
    score_mot = df["ha_motivazione"].mean() * 10
    # 4. Coerenza tecnica (peso maggiore: è la competenza disciplinare)
    score_coh = (1 - df["incoerente"].mean()) * 10
    # 5. Ampiezza e varietà (target: 12+ prodotti, >=4 categorie)
    score_n = min(n / 12, 1) * 10
    n_cat = df["Categoria Prodotto"].nunique()
    score_cat = min(n_cat / 4, 1) * 10
    score_amp = (score_n + score_cat) / 2

    punteggi = [score_comp, score_alt, score_mot, score_coh, score_amp]
    voto = sum(p * w / 100 for p, (_, w, _) in zip(punteggi, RUBRICA))
    return {"scores": punteggi, "voto": round(voto, 1),
            "dettagli": {"n_prodotti": n, "categorie": n_cat,
                         "completezza": round(comp * 100, 1),
                         "alt_dove_serve": f"{alt_ok*100:.0f}%" if serve_sost.any() and not pd.isna(alt_ok) else "n.d.",
                         "motivazioni": f"{df['ha_motivazione'].mean()*100:.0f}%",
                         "incoerenze": int(df["incoerente"].sum())}}

def giudizio_testuale(m: dict) -> str:
    s = m["scores"]
    note = []
    if s[3] < 7:
        note.append("⚠️ la coerenza tra nocività e decisione è il punto debole: "
                    "alcuni prodotti a rischio sono stati confermati senza motivazione, "
                    "oppure prodotti innocui scartati senza ragione tecnica.")
    else:
        note.append("✅ buona coerenza tecnica tra valutazione del rischio e decisione finale.")
    if s[1] < 5:
        note.append("Le alternative proposte sono poche o manca il prezzo di riferimento: "
                    "la ricerca di soluzioni eco/healthy va approfondita.")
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
    st.session_state.file_caricati = []   # lista di dict: {gruppo, df}

# ----------------------------------------------------------------------------
# SIDEBAR — CARICAMENTO SEPARATO DEI FILE
# ----------------------------------------------------------------------------
with st.sidebar:
    st.title("🌿 Opelab Dashboard")
    st.caption("Analisi critica dei prodotti e valutazione di processo dei gruppi")
    st.divider()
    st.subheader("1 · Carica i CSV dei gruppi")
    st.caption("Esporta ogni foglio da Google Sheet: File → Scarica → CSV. "
               "Caricali uno alla volta, poi avvia l'analisi.")
    up = st.file_uploader("Seleziona un file CSV di un gruppo",
                          type=["csv"], key="uploader")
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
        analizza = st.button("🔍 Esegui analisi completa", type="primary",
                             use_container_width=True)
    else:
        analizza = False

# ----------------------------------------------------------------------------
# ELABORAZIONE
# ----------------------------------------------------------------------------
if analizza and st.session_state.file_caricati:
    frames = [prepara(f["df"], f["gruppo"]) for f in st.session_state.file_caricati]
    data = pd.concat(frames, ignore_index=True)
    valutazioni = {f["gruppo"]: valuta_gruppo(prepara(f["df"], f["gruppo"]))
                   for f in st.session_state.file_caricati}
    st.session_state["data"] = data
    st.session_state["valutazioni"] = valutazioni

# ----------------------------------------------------------------------------
# DASHBOARD
# ----------------------------------------------------------------------------
st.title("🌿 Scheda acquisti del salone — analisi critica e valutazione")

if "data" not in st.session_state:
    st.info("👈 Carica nella sidebar i CSV esportati dai fogli Google dei gruppi "
            "(uno alla volta), poi premi **Esegui analisi completa**.")
    st.stop()

data = st.session_state["data"]
valutazioni = st.session_state["valutazioni"]
gruppi = sorted(data["Gruppo"].unique())

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["📊 Panoramica", "🧴 Prodotti", "⚖️ Confronto gruppi", "🎓 Valutazione & rubrica", "📖 Metodologia"])

# ---- TAB 1: PANORAMICA ----------------------------------------------------
with tab1:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Prodotti schedati", len(data))
    c2.metric("Gruppi", len(gruppi))
    c3.metric("Prezzo medio", f"€ {data['prezzo'].mean():.2f}")
    c4.metric("Risparmio medio potenziale", f"€ {data['risparmio'].mean():.2f}",
              help="Differenza media tra prodotto scartato e alternativa scelta, dove indicata")
    n_acq = (data["Decisione d'Acquisto"] == "Acquistare").sum()
    c5.metric("Confermati 'Acquistare'", f"{n_acq} ({n_acq/len(data)*100:.0f}%)")

    r1c1, r1c2 = st.columns(2)
    with r1c1:
        dec = data["Decisione d'Acquisto"].value_counts().reset_index()
        fig = px.pie(dec, names="Decisione d'Acquisto", values="count",
                     title="Decisioni d'acquisto (tutti i gruppi)",
                     color_discrete_sequence=px.colors.sequential.Greens_r)
        st.plotly_chart(fig, use_container_width=True)
    with r1c2:
        noc = data.groupby("Livello Nocività Salute").size().reindex(
            ["Innocuo", "Basso Rischio", "Medio Rischio", "Alto Rischio"]).fillna(0)
        fig = px.bar(x=noc.index, y=noc.values, color=noc.index,
                     title="Distribuzione nocività per la salute",
                     color_discrete_map={"Innocuo": "#2e7d32", "Basso Rischio": "#9ccc65",
                                         "Medio Rischio": "#ffb300", "Alto Rischio": "#c62828"},
                     labels={"x": "", "y": "n° prodotti"})
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("⚠️ La pubblicità vs la realtà")
    st.write("Prodotti di marca blasonata confermati ('Acquistare') ma con nocività "
             "media/alta — esattamente ciò che la pubblicità non dice:")
    critici = data[(data["Decisione d'Acquisto"] == "Acquistare") & (data["noc_salute"] >= 2)]
    if len(critici):
        st.dataframe(critici[["Gruppo", "Nome Prodotto", "Marca / Produttore",
                              "Livello Nocività Salute", "Livello Nocività Ambiente"]],
                     use_container_width=True, hide_index=True)
    else:
        st.success("Nessun caso: i gruppi sono stati coerenti nel non confermare prodotti a rischio. 👏")

    st.subheader("💶 L'alternativa sana non costa di più")
    alt = data[data["risparmio"].notna() & (data["risparmio"] >= 0)]
    if len(alt):
        fig = px.histogram(alt, x="risparmio", nbins=15,
                           title=f"Risparmio per prodotto sostituito con alternativa eco/healthy "
                                 f"(media € {alt['risparmio'].mean():.2f})",
                           labels={"risparmio": "€ risparmiati per prodotto", "count": "n° prodotti"},
                           color_discrete_sequence=["#2e7d32"])
        st.plotly_chart(fig, use_container_width=True)

# ---- TAB 2: PRODOTTI ------------------------------------------------------
with tab2:
    f1, f2, f3 = st.columns(3)
    fil_gruppo = f1.multiselect("Gruppo", gruppi, default=gruppi)
    fil_dec = f2.multiselect("Decisione", data["Decisione d'Acquisto"].dropna().unique())
    fil_noc = f3.multiselect("Nocività salute", data["Livello Nocività Salute"].dropna().unique())
    df_f = data[data["Gruppo"].isin(fil_gruppo)]
    if fil_dec: df_f = df_f[df_f["Decisione d'Acquisto"].isin(fil_dec)]
    if fil_noc: df_f = df_f[df_f["Livello Nocività Salute"].isin(fil_noc)]
    cols = ["Gruppo", "Nome Prodotto", "Marca / Produttore", "Categoria Prodotto",
            "prezzo", "Livello Nocività Salute", "Livello Nocività Ambiente",
            "Cruelty-Free / Non testato su animali", "Decisione d'Acquisto",
            "Alternativa Eco-Friendly & Healthy (Prodotto + Marca)", "prezzo_alt", "incoerente"]
    cols = [c for c in cols if c in df_f.columns]
    st.dataframe(df_f[cols].rename(columns={"prezzo": "Prezzo (€)", "prezzo_alt": "Prezzo alt. (€)"}),
                 use_container_width=True, hide_index=True)
    st.download_button("⬇️ Scarica tabella filtrata (CSV)",
                       df_f[cols].to_csv(index=False).encode("utf-8-sig"),
                       "prodotti_filtrati.csv", "text/csv")

# ---- TAB 3: CONFRONTO GRUPPI ----------------------------------------------
with tab3:
    st.subheader("Indicatori di processo per gruppo")
    righe = []
    for g in gruppi:
        m = valutazioni[g]
        righe.append({"Gruppo": g, "Prodotti": m["dettagli"]["n_prodotti"],
                      "Categorie": m["dettagli"]["categorie"],
                      "Completezza %": m["dettagli"]["completezza"],
                      "Coerenza tecnica (1-10)": round(m["scores"][3], 1),
                      "Alternativa dove serve": m["dettagli"]["alt_dove_serve"],
                      "Motivazioni": m["dettagli"]["motivazioni"],
                      "Incoerenze": m["dettagli"]["incoerenze"]})
    df_ind = pd.DataFrame(righe).set_index("Gruppo")
    st.dataframe(df_ind, use_container_width=True)

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        medio = data.groupby("Gruppo")["prezzo"].mean().reset_index()
        fig = px.bar(medio, x="Gruppo", y="prezzo", color="Gruppo",
                     title="Prezzo medio per gruppo", labels={"prezzo": "€"})
        st.plotly_chart(fig, use_container_width=True)
    with r2c2:
        dec_g = data.groupby(["Gruppo", "Decisione d'Acquisto"]).size().reset_index(name="n")
        fig = px.bar(dec_g, x="Gruppo", y="n", color="Decisione d'Acquisto",
                     title="Decisioni per gruppo", barmode="stack")
        st.plotly_chart(fig, use_container_width=True)

    # Radar dei punteggi
    st.subheader("Radar dei criteri di valutazione")
    fig = go.Figure()
    for g in gruppi:
        s = valutazioni[g]["scores"] + [valutazioni[g]["scores"][0]]
        fig.add_trace(go.Scatterpolar(r=s, theta=[r[0] for r in RUBRICA] + [RUBRICA[0][0]],
                                      fill="toself", name=g))
    fig.update_layout(polar=dict(radialaxis=dict(range=[0, 10])), height=500)
    st.plotly_chart(fig, use_container_width=True)

# ---- TAB 4: VALUTAZIONE ----------------------------------------------------
with tab4:
    st.subheader("🎓 Valutazione di processo — NON giudichiamo i prodotti scelti, "
                 "giudichiamo il metodo con cui sono stati scelti")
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
                df_v = pd.DataFrame({"Criterio": [r[0] for r in RUBRICA],
                                     "Punteggio (0-10)": [round(s, 1) for s in m["scores"]],
                                     "Peso %": [r[1] for r in RUBRICA]})
                st.dataframe(df_v, hide_index=True, use_container_width=True)
            with c3:
                st.write("**Giudizio critico automatico**")
                st.write(giudizio_testuale(m))

    st.divider()
    st.subheader("Riepilogo per il registro")
    df_reg = pd.DataFrame([{"Gruppo": g, "Voto di processo (/10)": valutazioni[g]["voto"],
                            "Prodotti": valutazioni[g]["dettagli"]["n_prodotti"],
                            "Incoerenze": valutazioni[g]["dettagli"]["incoerenze"]}
                           for g in gruppi])
    st.dataframe(df_reg, hide_index=True, use_container_width=True)
    st.download_button("⬇️ Scarica valutazioni (CSV)",
                       df_reg.to_csv(index=False).encode("utf-8-sig"),
                       "valutazioni_gruppi.csv", "text/csv")

# ---- TAB 5: METODOLOGIA ----------------------------------------------------
with tab5:
    st.markdown("""
### Perché questa valutazione è equa
Il voto **non dipende** dai prodotti scelti: un gruppo che scheda solo prodotti
"Acquistare" ma con schede complete, motivate e coerenti ottiene un buon voto;
un gruppo che ne scarta tanti ma a caso (prodotti innocui scartati senza motivo)
viene penalizzato. Si valuta il **processo**, non la fortuna della scelta.

### Criteri di elaborazione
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
Per l'assegnazione del voto individuale, la docente confronta il giudizio di gruppo
con l'attività osservata in classe durante la compilazione.
""")
