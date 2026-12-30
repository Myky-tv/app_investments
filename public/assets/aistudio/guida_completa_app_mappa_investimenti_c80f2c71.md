# Guida Completa: Creare la tua App Personale per la Mappa Finanziaria $2 \times 2$

Questa guida spiega da zero come costruire e pubblicare **gratuitamente** e in **modalità privata** una web app personale (usabile sia da computer sia da smartphone) che scarica i bilanci pubblici da Yahoo Finance, applica 4 modelli matematici usati nell'analisi fondamentale e posiziona le aziende su una mappa quadrata divisa in **Zona di Semina**, **Zona di Raccolta** e **Zone di Degrado**.

> **Nota importante:** questa app è uno strumento personale di studio e analisi. Non è un broker (non compra né vende azioni), non si collega al tuo conto bancario e non costituisce consulenza finanziaria.

---

## 1. Come funziona l'architettura (0 €, nessuna installazione sul PC)

Per evitare di dover installare programmi complessi sul computer o pagare abbonamenti mensili, il progetto si basa su quattro componenti gratuiti che lavorano insieme:

1. **GitHub (Repository Privato):** è il tuo "cassetto chiuso a chiave" online. Conterrà solo 2 file di testo (`requirements.txt` e `app.py`). Essendo privato, nessun altro su internet può vederli.
2. **Streamlit Community Cloud:** è il servizio gratuito che legge i file dal tuo GitHub e li trasforma in una vera pagina web. Il piano gratuito include **1 app privata**, accessibile solo effettuando il login con il tuo account.
3. **`yfinance`:** è una libreria Python gratuita che scarica i dati di bilancio (Conto Economico, Stato Patrimoniale, Flussi di Cassa) da Yahoo Finance senza dover registrare chiavi API.
4. **Plotly:** è la libreria che disegna la mappa quadrata interattiva (passando col mouse o toccando un puntino sullo schermo si vedono tutti i dettagli dell'azienda).

---

## 2. I 4 Modelli Matematici utilizzati dall'App

L'app valuta ogni azienda incrociando quattro pilastri della finanza fondamentale:

### A. Altman Z-Score (Termometro del rischio crisi)
Ideato dal professor Edward Altman (1968), misura la solidità strutturale e la probabilità di stress finanziario nei 2 anni successivi combinando cinque rapporti di bilancio:

$$Z = 1{,}2A + 1{,}4B + 3{,}3C + 0{,}6D + 1{,}0E$$

Dove:
* $A = \frac{\text{Capitale Circolante Netto}}{\text{Totale Attivo}}$ (liquidità a breve termine)
* $B = \frac{\text{Utili Portati a Nuovo}}{\text{Totale Attivo}}$ (riserve accumulate nel tempo)
* $C = \frac{\text{EBIT}}{\text{Totale Attivo}}$ (redditività operativa)
* $D = \frac{\text{Capitalizzazione di Borsa}}{\text{Totale Passività}}$ (peso del valore di mercato rispetto ai debiti)
* $E = \frac{\text{Ricavi}}{\text{Totale Attivo}}$ (efficienza nell'uso degli asset)

**Soglie di riferimento:**
* $Z > 2{,}99$: **Zona Sicura** (solidità elevata)
* $1{,}81 \le Z \le 2{,}99$: **Zona Grigia** (attenzione)
* $Z < 1{,}81$: **Zona di Allarme** (rischio finanziario elevato)

### B. Piotroski F-Score (Pagella da 0 a 9)
Creato da Joseph Piotroski (Stanford, 2000), assegna 1 punto per ciascuno di 9 criteri basati sul confronto tra l'ultimo anno di bilancio e quello precedente:
* **Redditività (4 punti):** Utile netto $> 0$; Flusso di cassa operativo $> 0$; ROA in crescita; Flusso operativo $>$ Utile netto (qualità degli utili).
* **Leva e Liquidità (3 punti):** Debito a lungo termine in calo; Indice di liquidità corrente (*Current Ratio*) in aumento; Nessuna emissione di nuove azioni (nessuna diluizione).
* **Efficienza Operativa (2 punti):** Margine lordo in crescita; Rotazione degli asset (Ricavi / Totale Attivo) in crescita.

**Soglie di riferimento:** $7\text{--}9$ ottimo; $4\text{--}6$ nella media; $0\text{--}3$ debole.

### C. Modello dei Flussi di Cassa di Victoria Dickinson (2011)
Classifica la fase di vita dell'azienda guardando esclusivamente il segno ($+$ o $-$) dei tre flussi di cassa reali:

| Fase aziendale | Flusso Operativo (OCF) | Flusso Investimenti (ICF) | Flusso Finanziario (FCF) | Significato nella Mappa |
| :--- | :---: | :---: | :---: | :--- |
| **Avvio / Brucia-cassa** | $-$ | $-$ | $+$ | Spende per crescere senza ancora incassare dal business |
| **Crescita (Semina)** | $+$ | $-$ | $+$ | Genera cassa e investe forte per espandersi |
| **Maturità (Raccolta)** | $+$ | $-$ | $-$ | Genera tanta cassa, copre gli impianti e ripaga debiti/dividendi |
| **Declino (Degrado)** | $-$ | $+$ | $+$ o $-$ | Il business perde cassa e vende asset per sopravvivere |
| **Ristrutturazione** | $+$ o $-$ | $+$ | $-$ | Fase di transizione o dismissione |

### D. Creazione di Valore (ROIC e Free Cash Flow)
Secondo il principio di Warren Buffett e Joel Greenblatt, reinvestire crea ricchezza solo se il rendimento sul capitale investito (**ROIC**) supera il costo del capitale (stimato in modo prudenziale attorno all'$8\%\text{--}10\%$):

$$\text{ROIC} = \frac{\text{NOPAT}}{\text{Capitale Investito}} \approx \frac{\text{EBIT} \times (1 - \text{Aliquota Fiscale})}{\text{Patrimonio Netto} + \text{Debito Totale} - \text{Liquidità}}$$

---

## 3. Come l'App calcola le coordinate X e Y della Mappa $2 \times 2$

Per posizionare ogni azienda sul quadrato, il programma trasforma i 4 modelli in due coordinate:

* **Asse Verticale $Y$ — Solidità Finanziaria (da $0$ a $100$, linea di confine a $50$):**
  * **Altman Z-Score ($35\%$):** normalizzato tra $0$ e $100$ (sotto $1{,}81$ penalizza fortemente, sopra $2{,}99$ premia).
  * **Piotroski F-Score ($30\%$):** convertito in scala $0\text{--}100$.
  * **Qualità della Cassa e ROIC ($35\%$):** premia flusso operativo positivo e $\text{ROIC} > 10\%$.
* **Asse Orizzontale $X$ — Fase del Capitale (da $-100$ a $+100$, linea di confine a $0$):**
  * Combina la **fase di Dickinson**, il **Tasso di Reinvestimento** ($\frac{|\text{CapEx}|}{\text{Flusso Operativo}}$) e il segno del **Free Cash Flow**.
  * **Valori negativi ($X < 0$, Sinistra):** azienda che reinveste pesantemente per espandersi.
  * **Valori positivi ($X > 0$, Destra):** azienda che genera cassa libera netta o non sta più investendo in espansione.

### I 4 Quadranti risultanti
1. **In Alto a Sinistra ($Y \ge 50, X < 0$) — ZONA DI SEMINA:** Azienda solida che sta reinvestendo bene per crescere.
2. **In Alto a Destra ($Y \ge 50, X \ge 0$) — ZONA DI RACCOLTA:** Azienda solida che sta incassando i frutti degli investimenti passati.
3. **In Basso a Sinistra ($Y < 50, X < 0$) — DEGRADO "BRUCIA-CASSA":** Spende molto per crescere ma ha ancora basi finanziarie fragili o flussi operativi negativi.
4. **In Basso a Destra ($Y < 50, X \ge 0$) — DEGRADO STRUTTURALE:** Carenza finanziaria accompagnata da assenza di investimenti o vendita di asset.

---

## 4. I 2 File di Codice Pronti da Copiare

Dovrai creare esattamente questi due file sul tuo GitHub. Non serve capire ogni riga: basta copiare e incollare il contenuto esattamente com'è.

### File 1: `requirements.txt`
Questo file dice a Streamlit quali librerie installare automaticamente.

```text
streamlit
yfinance
plotly
pandas
numpy
```

### File 2: `app.py`
Questo è il codice completo dell'applicazione. Include la memoria temporanea (*cache*) per evitare blocchi da Yahoo Finance, il controllo automatico per le banche/assicurazioni (dove lo Z-Score non è valido) e la gestione sicura dei dati mancanti.

```python
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go

# Configurazione pagina
st.set_page_config(
    page_title="Mappa Finanziaria 2x2",
    page_icon="📊",
    layout="wide"
)

st.title("📊 Mappa Finanziaria 2x2: Semina, Raccolta e Degrado")
st.markdown(
    "Analisi fondamentale basata su **Altman Z-Score**, **Piotroski F-Score**, "
    "**Ciclo di Cassa di Dickinson** e **ROIC** (dati da Yahoo Finance)."
)

# --- FUNZIONI DI SUPPORTO ---
def safe_get(df, keys, col_idx=0):
    """Estrae in modo sicuro un valore dal DataFrame di bilancio provando più nomi possibili."""
    if df is None or df.empty or df.shape[1] <= col_idx:
        return np.nan
    for key in keys:
        if key in df.index:
            val = df.loc[key].iloc[col_idx]
            if pd.notna(val):
                return float(val)
    return np.nan

@st.cache_data(ttl=3600, show_spinner=False)
def analyze_ticker(ticker_symbol):
    """Scarica i dati da Yahoo Finance e calcola i 4 modelli matematici."""
    try:
        tk = yf.Ticker(ticker_symbol)
        info = tk.info or {}
        name = info.get("shortName") or info.get("longName") or ticker_symbol
        sector = info.get("sector", "N/D")
        market_cap = info.get("marketCap", np.nan)
        price = info.get("currentPrice") or info.get("regularMarketPrice", np.nan)

        inc = tk.income_stmt
        bal = tk.balance_sheet
        cf = tk.cashflow

        if inc is None or inc.empty or bal is None or bal.empty or cf is None or cf.empty:
            return {"Ticker": ticker_symbol, "Errore": "Dati di bilancio non disponibili su Yahoo Finance."}

        # --- ESTRAZIONE VOCI PRINCIPALI (ANNO 0 = PIÙ RECENTE, ANNO 1 = PRECEDENTE) ---
        total_assets_0 = safe_get(bal, ["Total Assets"], 0)
        total_assets_1 = safe_get(bal, ["Total Assets"], 1)
        curr_assets_0 = safe_get(bal, ["Current Assets", "Total Current Assets"], 0)
        curr_assets_1 = safe_get(bal, ["Current Assets", "Total Current Assets"], 1)
        curr_liab_0 = safe_get(bal, ["Current Liabilities", "Total Current Liabilities"], 0)
        curr_liab_1 = safe_get(bal, ["Current Liabilities", "Total Current Liabilities"], 1)
        total_liab_0 = safe_get(bal, ["Total Liabilities Net Minority Interest", "Total Liab"], 0)
        retained_earnings_0 = safe_get(bal, ["Retained Earnings"], 0)
        equity_0 = safe_get(bal, ["Stockholders Equity", "Total Stockholder Equity", "Common Stock Equity"], 0)
        total_debt_0 = safe_get(bal, ["Total Debt"], 0)
        lt_debt_0 = safe_get(bal, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"], 0)
        lt_debt_1 = safe_get(bal, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"], 1)
        cash_0 = safe_get(bal, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"], 0)
        shares_0 = safe_get(bal, ["Ordinary Shares Number", "Share Issued"], 0)
        shares_1 = safe_get(bal, ["Ordinary Shares Number", "Share Issued"], 1)

        revenue_0 = safe_get(inc, ["Total Revenue"], 0)
        revenue_1 = safe_get(inc, ["Total Revenue"], 1)
        gross_profit_0 = safe_get(inc, ["Gross Profit"], 0)
        gross_profit_1 = safe_get(inc, ["Gross Profit"], 1)
        ebit_0 = safe_get(inc, ["EBIT", "Operating Income"], 0)
        net_income_0 = safe_get(inc, ["Net Income", "Net Income Common Stockholders"], 0)
        net_income_1 = safe_get(inc, ["Net Income", "Net Income Common Stockholders"], 1)

        ocf_0 = safe_get(cf, ["Operating Cash Flow", "Total Cash From Operating Activities"], 0)
        icf_0 = safe_get(cf, ["Investing Cash Flow", "Total Cashflows From Investing Activities"], 0)
        fcf_fin_0 = safe_get(cf, ["Financing Cash Flow", "Total Cash From Financing Activities"], 0)
        capex_0 = safe_get(cf, ["Capital Expenditure", "Capital Expenditures"], 0)
        free_cf_0 = safe_get(cf, ["Free Cash Flow"], 0)
        if np.isnan(free_cf_0) and pd.notna(ocf_0) and pd.notna(capex_0):
            free_cf_0 = ocf_0 - abs(capex_0)

        # --- 1. ALTMAN Z-SCORE ---
        z_score = np.nan
        if pd.notna(total_assets_0) and total_assets_0 > 0 and pd.notna(total_liab_0) and total_liab_0 > 0:
            wc = (curr_assets_0 - curr_liab_0) if (pd.notna(curr_assets_0) and pd.notna(curr_liab_0)) else 0
            A = wc / total_assets_0
            B = (retained_earnings_0 / total_assets_0) if pd.notna(retained_earnings_0) else 0
            C = (ebit_0 / total_assets_0) if pd.notna(ebit_0) else 0
            D = (market_cap / total_liab_0) if pd.notna(market_cap) else 0
            E = (revenue_0 / total_assets_0) if pd.notna(revenue_0) else 0
            z_score = 1.2 * A + 1.4 * B + 3.3 * C + 0.6 * D + 1.0 * E

        # --- 2. PIOTROSKI F-SCORE (0-9) ---
        f_score = 0
        if pd.notna(net_income_0) and net_income_0 > 0:
            f_score += 1
        if pd.notna(ocf_0) and ocf_0 > 0:
            f_score += 1
        if pd.notna(net_income_0) and pd.notna(total_assets_0) and pd.notna(net_income_1) and pd.notna(total_assets_1) and total_assets_0 > 0 and total_assets_1 > 0:
            if (net_income_0 / total_assets_0) > (net_income_1 / total_assets_1):
                f_score += 1
        if pd.notna(ocf_0) and pd.notna(net_income_0) and ocf_0 > net_income_0:
            f_score += 1
        if pd.notna(lt_debt_0) and pd.notna(lt_debt_1) and pd.notna(total_assets_0) and pd.notna(total_assets_1) and total_assets_0 > 0 and total_assets_1 > 0:
            if (lt_debt_0 / total_assets_0) <= (lt_debt_1 / total_assets_1):
                f_score += 1
        if pd.notna(curr_assets_0) and pd.notna(curr_liab_0) and pd.notna(curr_assets_1) and pd.notna(curr_liab_1) and curr_liab_0 > 0 and curr_liab_1 > 0:
            if (curr_assets_0 / curr_liab_0) > (curr_assets_1 / curr_liab_1):
                f_score += 1
        if pd.notna(shares_0) and pd.notna(shares_1) and shares_0 <= shares_1 * 1.01:
            f_score += 1
        if pd.notna(gross_profit_0) and pd.notna(revenue_0) and pd.notna(gross_profit_1) and pd.notna(revenue_1) and revenue_0 > 0 and revenue_1 > 0:
            if (gross_profit_0 / revenue_0) > (gross_profit_1 / revenue_1):
                f_score += 1
        if pd.notna(revenue_0) and pd.notna(total_assets_0) and pd.notna(revenue_1) and pd.notna(total_assets_1) and total_assets_0 > 0 and total_assets_1 > 0:
            if (revenue_0 / total_assets_0) > (revenue_1 / total_assets_1):
                f_score += 1

        # --- 3. ROIC (%) ---
        roic = np.nan
        invested_capital = (equity_0 if pd.notna(equity_0) else 0) + (total_debt_0 if pd.notna(total_debt_0) else 0) - (cash_0 if pd.notna(cash_0) else 0)
        if pd.notna(ebit_0) and invested_capital > 0:
            nopat = ebit_0 * 0.79  # Aliquota fiscale standard stimata 21%
            roic = (nopat / invested_capital) * 100

        # --- 4. CICLO DI CASSA DI DICKINSON ---
        if pd.notna(ocf_0) and pd.notna(icf_0) and pd.notna(fcf_fin_0):
            if ocf_0 <= 0 and icf_0 <= 0 and fcf_fin_0 > 0:
                dickinson = "Avvio (Brucia-cassa)"
            elif ocf_0 > 0 and icf_0 <= 0 and fcf_fin_0 > 0:
                dickinson = "Crescita (Semina)"
            elif ocf_0 > 0 and icf_0 <= 0 and fcf_fin_0 <= 0:
                dickinson = "Maturità (Raccolta)"
            elif ocf_0 <= 0 and icf_0 > 0:
                dickinson = "Declino (Degrado)"
            else:
                dickinson = "Transizione / Ristrutturazione"
        else:
            dickinson = "Dati incompleti"

        # --- CALCOLO COORDINATA Y (SOLIDITÀ: 0 a 100, soglia 50) ---
        # Componente Z-Score (35%)
        if pd.notna(z_score):
            z_norm = np.clip(((z_score - 0.5) / 4.0) * 100, 0, 100)
        else:
            z_norm = 50.0

        # Componente F-Score (30%)
        f_norm = (f_score / 9.0) * 100

        # Componente Cassa & ROIC (35%)
        roic_score = np.clip(((roic + 5) / 25.0) * 100, 0, 100) if pd.notna(roic) else 40.0
        ocf_bonus = 20 if (pd.notna(ocf_0) and ocf_0 > 0) else -20
        cash_quality = np.clip(roic_score + ocf_bonus, 0, 100)

        y_coord = float(np.clip(0.35 * z_norm + 0.30 * f_norm + 0.35 * cash_quality, 2, 98))

        # --- CALCOLO COORDINATA X (FASE CAPITALE: -100 a +100, soglia 0) ---
        # Base da Dickinson
        base_x_map = {
            "Avvio (Brucia-cassa)": -65,
            "Crescita (Semina)": -45,
            "Maturità (Raccolta)": 55,
            "Declino (Degrado)": 60,
            "Transizione / Ristrutturazione": 10,
            "Dati incompleti": 0
        }
        x_coord = float(base_x_map.get(dickinson, 0))

        # Aggiustamento con Tasso di Reinvestimento e Free Cash Flow
        if pd.notna(ocf_0) and ocf_0 > 0 and pd.notna(capex_0):
            reinv_ratio = abs(capex_0) / ocf_0
            if reinv_ratio > 0.7:
                x_coord -= 25
            elif reinv_ratio < 0.3:
                x_coord += 20

        if pd.notna(free_cf_0):
            if free_cf_0 > 0:
                x_coord += 15
            else:
                x_coord -= 15

        x_coord = float(np.clip(x_coord, -95, 95))

        # Determinazione Quadrante
        if y_coord >= 50 and x_coord < 0:
            quadrante = "🌱 Zona di Semina"
        elif y_coord >= 50 and x_coord >= 0:
            quadrante = "🌾 Zona di Raccolta"
        elif y_coord < 50 and x_coord < 0:
            quadrante = "🔥 Degrado Brucia-Cassa"
        else:
            quadrante = "⚠️ Degrado Strutturale"

        avviso_fin = "⚠️ Settore Finanziario (Z-Score non affidabile)" if sector == "Financial Services" else ""

        return {
            "Ticker": ticker_symbol.upper(),
            "Azienda": name,
            "Settore": sector,
            "Prezzo": round(price, 2) if pd.notna(price) else np.nan,
            "Quadrante": quadrante,
            "X": round(x_coord, 1),
            "Y": round(y_coord, 1),
            "Z-Score": round(z_score, 2) if pd.notna(z_score) else np.nan,
            "F-Score": f"{f_score}/9",
            "ROIC (%)": round(roic, 1) if pd.notna(roic) else np.nan,
            "Fase Dickinson": dickinson,
            "FCF positivo": "Sì" if (pd.notna(free_cf_0) and free_cf_0 > 0) else "No",
            "Note": avviso_fin,
            "Errore": None
        }
    except Exception as e:
        return {"Ticker": ticker_symbol, "Errore": f"Errore nel caricamento: {str(e)}"}

# --- INTERFACCIA LATERALE ---
with st.sidebar:
    st.header("🔍 Seleziona le Aziende")
    default_tickers = "MP, USAR, AAPL, MSFT, NVDA"
    tickers_input = st.text_area(
        "Inserisci i ticker separati da virgola (es. MP, AAPL, ENI.MI):",
        value=default_tickers,
        height=100
    )
    run_btn = st.button("Analizza e Disegna Mappa", type="primary", use_container_width=True)
    st.caption("Suggerimento: per le aziende italiane aggiungi `.MI` alla fine (es. `ENI.MI`, `RACE.MI`).")

# --- ESECUZIONE ---
tickers_list = [t.strip().upper() for t in tickers_input.split(",") if t.strip()]

if tickers_list:
    results = []
    errors = []
    with st.spinner("Scaricamento bilanci e calcolo modelli matematici in corso..."):
        for tk_sym in tickers_list:
            res = analyze_ticker(tk_sym)
            if res.get("Errore"):
                errors.append(f"**{tk_sym}**: {res['Errore']}")
            else:
                results.append(res)

    if errors:
        for err in errors:
            st.warning(err)

    if results:
        df_res = pd.DataFrame(results)

        # --- GRAFICO QUADRATO 2x2 CON PLOTLY ---
        fig = go.Figure()

        # Sfondi colorati dei 4 quadranti
        fig.add_shape(type="rect", x0=-100, y0=50, x1=0, y1=100, fillcolor="rgba(46, 204, 113, 0.12)", line_width=0)   # Semina
        fig.add_shape(type="rect", x0=0, y0=50, x1=100, y1=100, fillcolor="rgba(52, 152, 219, 0.12)", line_width=0)   # Raccolta
        fig.add_shape(type="rect", x0=-100, y0=0, x1=0, y1=50, fillcolor="rgba(243, 156, 18, 0.12)", line_width=0)    # Brucia-cassa
        fig.add_shape(type="rect", x0=0, y0=0, x1=100, y1=50, fillcolor="rgba(231, 76, 60, 0.12)", line_width=0)      # Degrado

        # Linee centrali
        fig.add_hline(y=50, line_dash="dash", line_color="gray", line_width=1.5)
        fig.add_vline(x=0, line_dash="dash", line_color="gray", line_width=1.5)

        # Etichette dei quadranti
        fig.add_annotation(x=-50, y=94, text="<b>🌱 ZONA DI SEMINA</b><br>(Solida + Reinveste)", showarrow=False, font=dict(color="#1e8449", size=13))
        fig.add_annotation(x=50, y=94, text="<b>🌾 ZONA DI RACCOLTA</b><br>(Solida + Genera Cassa)", showarrow=False, font=dict(color="#21618c", size=13))
        fig.add_annotation(x=-50, y=6, text="<b>🔥 DEGRADO BRUCIA-CASSA</b><br>(Fragile + Spende molto)", showarrow=False, font=dict(color="#b9770e", size=13))
        fig.add_annotation(x=50, y=6, text="<b>⚠️ DEGRADO STRUTTURALE</b><br>(Fragile + Declino)", showarrow=False, font=dict(color="#922b21", size=13))

        # Punti delle aziende
        fig.add_trace(go.Scatter(
            x=df_res["X"],
            y=df_res["Y"],
            mode="markers+text",
            text=df_res["Ticker"],
            textposition="top center",
            marker=dict(size=14, color="#2c3e50", line=dict(width=2, color="white")),
            hovertemplate=(
                "<b>%{customdata[0]} (%{text})</b><br>"
                "Quadrante: %{customdata[1]}<br>"
                "Z-Score: %{customdata[2]} | F-Score: %{customdata[3]}<br>"
                "ROIC: %{customdata[4]}% | Fase: %{customdata[5]}<extra></extra>"
            ),
            customdata=df_res[["Azienda", "Quadrante", "Z-Score", "F-Score", "ROIC (%)", "Fase Dickinson"]].values
        ))

        fig.update_layout(
            xaxis=dict(title="← Reinvestimento / Espansione   |   Cassa Libera / Maturità →", range=[-100, 100], zeroline=False),
            yaxis=dict(title="Solidità Finanziaria (0 - 100)", range=[0, 100], zeroline=False),
            height=620,
            margin=dict(l=40, r=40, t=30, b=40),
            plot_bgcolor="white"
        )

        st.plotly_chart(fig, use_container_width=True)

        # --- TABELLA DETTAGLIATA ---
        st.subheader("📋 Tabella Dettagliata degli Indicatori")
        cols_to_show = ["Ticker", "Azienda", "Quadrante", "Z-Score", "F-Score", "ROIC (%)", "Fase Dickinson", "FCF positivo", "Note"]
        st.dataframe(df_res[cols_to_show], use_container_width=True, hide_index=True)
else:
    st.info("Inserisci almeno un ticker nella barra laterale per iniziare.")
```

---

## 5. Guida Passo-Passo: Pubblicare l'App Privata (dal browser)

Non devi installare nulla sul computer. Segui questi 5 passaggi in ordine:

### Passo 1: Crea il repository privato su GitHub
1. Vai su [github.com](https://github.com) ed effettua l'accesso.
2. Clicca sul pulsante verde **New** (o sul simbolo `+` in alto a destra $\rightarrow$ **New repository**).
3. In **Repository name** scrivi `mappa-investimenti`.
4. **Fondamentale:** seleziona l'opzione **Private** (in modo che sia visibile solo a te).
5. Clicca su **Create repository**.

### Passo 2: Crea i 2 file direttamente dentro GitHub
1. Nella pagina del nuovo repository clicca sul link **creating a new file** (oppure **Add file** $\rightarrow$ **Create new file**).
2. Nel campo del nome file scrivi esattamente: `requirements.txt`.
3. Incolla le 5 righe del File 1 viste sopra.
4. Clicca il pulsante verde **Commit changes...** in alto a destra e conferma.
5. Ripeti l'operazione: clicca **Add file** $\rightarrow$ **Create new file**, chiama il file esattamente `app.py`, incolla tutto il codice del File 2 e clicca **Commit changes...**.

### Passo 3: Collega GitHub a Streamlit Community Cloud
1. Vai su [share.streamlit.io](https://share.streamlit.io).
2. Clicca **Continue to sign-in** e scegli **Continue with GitHub**.
3. Per consentire a Streamlit di vedere il tuo repository privato: clicca in alto a sinistra sul tuo nome utente $\rightarrow$ **Settings** $\rightarrow$ **Linked accounts**, poi sotto *Source control* clicca **Connect here** e autorizza l'accesso ai repository privati.

### Passo 4: Accendi l'App (e verifica che sia privata)
1. Clicca sul pulsante **Create app** (o **Deploy an app**) e scegli **Yup, I have an app**.
2. Seleziona:
   * **Repository:** `tuo-nome-utente/mappa-investimenti`
   * **Branch:** `main`
   * **Main file path:** `app.py`
3. Clicca **Deploy!**. Attendi 1–2 minuti mentre il server installa le librerie.
4. Una volta aperta l'app, clicca in alto a destra su **Share** (o **Settings** $\rightarrow$ **Sharing**) e verifica che sia selezionato **"Only specific people can view this app"**.

### Passo 5: Mettila sullo schermo del telefono
1. Apri il link della tua app (es. `https://mappa-investimenti.streamlit.app`) dal browser del telefono (Chrome su Android o Safari su iPhone).
2. Fai accesso con il tuo account GitHub.
3. Tocca il menu del browser e scegli **Aggiungi alla schermata Home**: avrai un'icona dedicata come una normale app.

---

## 6. Manutenzione, Limiti e Risoluzione Problemi

* **Come modificare l'app in futuro:** entra sul tuo GitHub, apri `app.py`, clicca sull'icona della **matita** (Edit), fai le modifiche (es. cambia i ticker predefiniti) e clicca **Commit changes**. L'app su Streamlit si aggiorna da sola in pochi secondi.
* **L'app "dorme":** sul piano gratuito, dopo 12 ore di inattività Streamlit mette l'app in pausa. Ti basta cliccare il pulsante **"Yes, get this app back up!"** e attendere circa 20–30 secondi.
* **Banche e Assicurazioni:** per istituti bancari e assicurativi (es. Intesa Sanpaolo, JPMorgan) l'Altman Z-Score non è matematicamente valido perché il debito è parte integrante del loro modello di business. L'app mostra automaticamente un avviso nella colonna *Note*.
* **Aziende appena quotate:** se un'azienda è in borsa da meno di 2 anni, alcuni indicatori del Piotroski F-Score (che confronta due anni di bilancio) potrebbero risultare incompleti.
* **Errore di troppe richieste (`HTTP 429`):** Yahoo Finance limita le richieste troppo ravvicinate. L'app usa già una cache di 1 ora per evitarlo; se dovesse comparire un errore, analizza 4–5 titoli alla volta e attendi qualche minuto.