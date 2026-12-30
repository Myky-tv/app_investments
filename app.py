import csv
import datetime
import html
import io
import math
import re
import time
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf


# =============================================================================
# COSTANTI E CONFIGURAZIONE MODELLO SCIENTIFICO
# =============================================================================

DEFAULT_TICKERS = "MP, USAR, AAPL, MSFT, NVDA"
WACC_BENCHMARK_PCT = 9.0
PE_THRESHOLD = 25.0
PE_PLOT_MAX = 80.0
MAX_RECOMMENDED_BATCH = 12

FINANCIAL_SECTORS = {"Financial Services", "Financial"}
FINANCIAL_INDUSTRY_KEYWORDS = ("bank", "insurance", "credit", "capital markets", "asset management")
MANUFACTURING_SECTORS = {
    "Industrials",
    "Basic Materials",
    "Energy",
    "Consumer Defensive",
    "Consumer Cyclical",
    "Utilities",
}

QUADRANT_STYLES = {
    "Zona di Semina": {
        "color": "#15803D",
        "bg": "rgba(21, 128, 61, 0.08)",
        "short": "Solida e in forte reinvestimento",
    },
    "Zona di Raccolta": {
        "color": "#1D4ED8",
        "bg": "rgba(29, 78, 216, 0.08)",
        "short": "Solida e generatrice di cassa",
    },
    "Degrado Brucia-Cassa": {
        "color": "#B45309",
        "bg": "rgba(180, 83, 9, 0.09)",
        "short": "Fragile mentre spende molto",
    },
    "Degrado Strutturale": {
        "color": "#B91C1C",
        "bg": "rgba(185, 28, 28, 0.09)",
        "short": "Fragile senza spinta di crescita",
    },
}


# =============================================================================
# FUNZIONI PURE DI UTILITÀ E SANITIZZAZIONE
# =============================================================================

def parse_tickers(raw_text: str) -> list[str]:
    """Pulisce, normalizza in maiuscolo e deduplica i ticker inseriti dall'utente."""
    if not raw_text:
        return []
    tokens = re.split(r"[,;\n\r\t\s]+", raw_text.strip())
    seen: set[str] = set()
    cleaned: list[str] = []
    for token in tokens:
        sym = re.sub(r"[^A-Za-z0-9.\-^=]", "", token).upper().strip(".-")
        if sym and any(ch.isalnum() for ch in sym) and sym not in seen:
            seen.add(sym)
            cleaned.append(sym)
    return cleaned


def is_valid_number(val: Any) -> bool:
    """Restituisce True solo se val è un numero finito utilizzabile nei calcoli."""
    if val is None:
        return False
    try:
        fval = float(val)
        return math.isfinite(fval)
    except (TypeError, ValueError):
        return False


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def fmt_num(val: Any, decimals: int = 2, suffix: str = "") -> str:
    if not is_valid_number(val):
        return "N/D"
    return f"{float(val):,.{decimals}f}{suffix}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_money(val: Any, currency: str = "") -> str:
    """Formatta grandi importi monetari in modo leggibile (Mld / Mln)."""
    if not is_valid_number(val):
        return "N/D"
    num = float(val)
    abs_num = abs(num)
    prefix = f"{currency} " if currency else ""
    if abs_num >= 1e12:
        return f"{prefix}{num / 1e12:.2f} Tln".replace(".", ",")
    if abs_num >= 1e9:
        return f"{prefix}{num / 1e9:.2f} Mld".replace(".", ",")
    if abs_num >= 1e6:
        return f"{prefix}{num / 1e6:.1f} Mln".replace(".", ",")
    return f"{prefix}{num:,.0f}".replace(",", ".")


def safe_get(df: pd.DataFrame | None, keys: list[str], col_idx: int = 0) -> float | None:
    """Estrae in modo sicuro un valore numerico dal DataFrame di bilancio provando più nomi."""
    if df is None or df.empty or df.shape[1] <= col_idx:
        return None
    for key in keys:
        if key in df.index:
            raw = df.loc[key]
            val = raw.iloc[col_idx] if isinstance(raw, pd.Series) else raw.iloc[0, col_idx]
            if is_valid_number(val):
                return float(val)
    return None


def extract_fiscal_year(df: pd.DataFrame | None, col_idx: int = 0) -> str:
    if df is None or df.empty or df.shape[1] <= col_idx:
        return "N/D"
    col = df.columns[col_idx]
    if hasattr(col, "strftime"):
        return col.strftime("%Y-%m-%d")
    return str(col)[:10]


def normalize_statement_df(df: pd.DataFrame | None) -> pd.DataFrame | None:
    """Rimuove colonne completamente vuote (all-NaN) e ordina i bilanci dal più recente al più vecchio."""
    if df is None or df.empty:
        return df
    cleaned = df.dropna(axis=1, how="all") if hasattr(df, "dropna") else df
    if cleaned is None or cleaned.empty or cleaned.shape[1] <= 1:
        return cleaned
    try:
        cols_with_dates = [
            (extract_fiscal_year(cleaned, i), col) for i, col in enumerate(cleaned.columns)
        ]
        if all(d != "N/D" for d, _ in cols_with_dates):
            sorted_cols = [col for _, col in sorted(cols_with_dates, key=lambda x: x[0], reverse=True)]
            if hasattr(cleaned, "__getitem__"):
                return cleaned[sorted_cols]
    except Exception:
        pass
    return cleaned


def is_financial_company(sector: str, industry: str) -> bool:
    if sector in FINANCIAL_SECTORS:
        return True
    ind_low = (industry or "").lower()
    return any(kw in ind_low for kw in FINANCIAL_INDUSTRY_KEYWORDS)


# =============================================================================
# ESTRAZIONE INPUT FINANZIARI E SERIE STORICA 3-4 ANNI
# =============================================================================

def extract_historical_series(
    inc: pd.DataFrame | None,
    cf: pd.DataFrame | None,
) -> list[dict[str, Any]]:
    """Estrae fino a 4 esercizi annuali allineando Conto Economico e Cash Flow per anno fiscale."""
    if inc is None or inc.empty:
        return []
    cf_year_to_idx: dict[str, int] = {}
    if cf is not None and not cf.empty:
        for c_idx in range(cf.shape[1]):
            yr = extract_fiscal_year(cf, c_idx)[:4]
            if yr != "N/D" and yr not in cf_year_to_idx:
                cf_year_to_idx[yr] = c_idx

    n_cols = min(4, inc.shape[1])
    rows: list[dict[str, Any]] = []
    for idx in range(n_cols):
        year_label = extract_fiscal_year(inc, idx)[:4]
        cf_idx = cf_year_to_idx.get(year_label)
        rev = safe_get(inc, ["Total Revenue", "Operating Revenue"], idx)
        net_inc = safe_get(
            inc,
            ["Net Income", "Net Income Common Stockholders", "Net Income Continuous Operations"],
            idx,
        )
        ocf = (
            safe_get(
                cf,
                ["Operating Cash Flow", "Total Cash From Operating Activities", "Cash Flow From Continuing Operating Activities"],
                cf_idx,
            )
            if cf_idx is not None
            else None
        )
        capex = (
            safe_get(cf, ["Capital Expenditure", "Capital Expenditures", "Purchase Of PPE"], cf_idx)
            if cf_idx is not None
            else None
        )
        fcf = safe_get(cf, ["Free Cash Flow"], cf_idx) if cf_idx is not None else None
        if fcf is None and ocf is not None and capex is not None:
            fcf = ocf - abs(capex)
        rows.append(
            {
                "Anno": year_label,
                "Ricavi": rev,
                "Utile_Netto": net_inc,
                "OCF": ocf,
                "Free_Cash_Flow": fcf,
            }
        )
    rows.reverse()
    return rows


def extract_financial_inputs(ticker_symbol: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Converte il payload Yahoo Finance in un dizionario puro di numeri per il motore matematico."""
    info = payload.get("info") or {}
    inc = normalize_statement_df(payload.get("income_stmt"))
    bal = normalize_statement_df(payload.get("balance_sheet"))
    cf = normalize_statement_df(payload.get("cashflow"))

    info_de = info.get("debtToEquity")
    info_de_ratio = (float(info_de) / 100.0) if is_valid_number(info_de) else None

    # Numero azioni sempre dalla STESSA fonte per Anno 0 e Anno 1 (confronto omogeneo)
    shares_0, shares_1 = None, None
    for df_src, key_group in (
        (bal, ["Ordinary Shares Number"]),
        (bal, ["Share Issued"]),
        (inc, ["Diluted Average Shares"]),
        (inc, ["Basic Average Shares"]),
    ):
        s0 = safe_get(df_src, key_group, 0)
        s1 = safe_get(df_src, key_group, 1)
        if s0 is not None and s1 is not None and s0 > 0 and s1 > 0:
            shares_0, shares_1 = s0, s1
            break
    if shares_0 is None:
        shares_0 = safe_get(bal, ["Ordinary Shares Number", "Share Issued"], 0) or safe_get(
            inc, ["Diluted Average Shares", "Basic Average Shares"], 0
        )

    reporting_currency = (info.get("financialCurrency") or info.get("currency") or "").strip().upper()
    trading_currency = (info.get("currency") or info.get("financialCurrency") or "").strip().upper()

    return {
        "ticker": ticker_symbol.upper(),
        "name": info.get("shortName") or info.get("longName") or ticker_symbol.upper(),
        "sector": info.get("sector") or "N/D",
        "industry": info.get("industry") or "N/D",
        "country": info.get("country") or "N/D",
        "currency": reporting_currency,
        "trading_currency": trading_currency,
        "price": float(info["currentPrice"]) if is_valid_number(info.get("currentPrice")) else (
            float(info["regularMarketPrice"]) if is_valid_number(info.get("regularMarketPrice")) else None
        ),
        "market_cap": float(info["marketCap"]) if is_valid_number(info.get("marketCap")) else None,
        "high_52w": float(info["fiftyTwoWeekHigh"]) if is_valid_number(info.get("fiftyTwoWeekHigh")) else None,
        "pe_trailing": float(info["trailingPE"]) if is_valid_number(info.get("trailingPE")) else None,
        "pe_forward": float(info["forwardPE"]) if is_valid_number(info.get("forwardPE")) else None,
        "ps_ratio": float(info["priceToSalesTrailing12Months"]) if is_valid_number(info.get("priceToSalesTrailing12Months")) else None,
        "info_current_ratio": float(info["currentRatio"]) if is_valid_number(info.get("currentRatio")) else None,
        "info_debt_to_equity": info_de_ratio,
        "info_roe": (float(info["returnOnEquity"]) * 100.0) if is_valid_number(info.get("returnOnEquity")) else None,
        "fiscal_year": extract_fiscal_year(inc, 0),
        "years_available": int(min(inc.shape[1], bal.shape[1], cf.shape[1])) if (
            inc is not None and bal is not None and cf is not None
        ) else 0,
        # Stato Patrimoniale (Anno 0 = più recente, Anno 1 = precedente, Anno 2 = due anni prima)
        "total_assets_0": safe_get(bal, ["Total Assets"], 0),
        "total_assets_1": safe_get(bal, ["Total Assets"], 1),
        "total_assets_2": safe_get(bal, ["Total Assets"], 2),
        "curr_assets_0": safe_get(bal, ["Current Assets", "Total Current Assets"], 0),
        "curr_assets_1": safe_get(bal, ["Current Assets", "Total Current Assets"], 1),
        "curr_liab_0": safe_get(bal, ["Current Liabilities", "Total Current Liabilities"], 0),
        "curr_liab_1": safe_get(bal, ["Current Liabilities", "Total Current Liabilities"], 1),
        "total_liab_0": safe_get(bal, ["Total Liabilities Net Minority Interest", "Total Liab"], 0),
        "total_equity_gross_mi_0": safe_get(bal, ["Total Equity Gross Minority Interest"], 0),
        "retained_earnings_0": safe_get(bal, ["Retained Earnings"], 0),
        "equity_0": safe_get(
            bal,
            ["Stockholders Equity", "Total Stockholder Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"],
            0,
        ),
        "equity_1": safe_get(
            bal,
            ["Stockholders Equity", "Total Stockholder Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"],
            1,
        ),
        "total_debt_0": safe_get(bal, ["Total Debt"], 0),
        "total_debt_1": safe_get(bal, ["Total Debt"], 1),
        "curr_debt_0": safe_get(bal, ["Current Debt", "Current Debt And Capital Lease Obligation"], 0),
        "curr_debt_1": safe_get(bal, ["Current Debt", "Current Debt And Capital Lease Obligation"], 1),
        "lt_debt_0": safe_get(bal, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"], 0),
        "lt_debt_1": safe_get(bal, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"], 1),
        "cash_0": safe_get(
            bal,
            ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents", "Cash Financial"],
            0,
        ),
        "cash_1": safe_get(
            bal,
            ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents", "Cash Financial"],
            1,
        ),
        "shares_0": shares_0,
        "shares_1": shares_1,
        # Conto Economico
        "revenue_0": safe_get(inc, ["Total Revenue", "Operating Revenue"], 0),
        "revenue_1": safe_get(inc, ["Total Revenue", "Operating Revenue"], 1),
        "cost_of_revenue_0": safe_get(inc, ["Cost Of Revenue", "Reconciled Cost Of Revenue"], 0),
        "cost_of_revenue_1": safe_get(inc, ["Cost Of Revenue", "Reconciled Cost Of Revenue"], 1),
        "gross_profit_0": safe_get(inc, ["Gross Profit"], 0),
        "gross_profit_1": safe_get(inc, ["Gross Profit"], 1),
        "ebit_0": safe_get(inc, ["EBIT", "Operating Income"], 0),
        "pretax_income_0": safe_get(inc, ["Pretax Income"], 0),
        "tax_provision_0": safe_get(inc, ["Tax Provision"], 0),
        "interest_expense_0": safe_get(
            inc,
            ["Interest Expense", "Interest Expense Non Operating"],
            0,
        ),
        "rd_0": safe_get(inc, ["Research And Development", "Research Development"], 0),
        "net_income_0": safe_get(
            inc,
            ["Net Income", "Net Income Common Stockholders", "Net Income Continuous Operations"],
            0,
        ),
        "net_income_1": safe_get(
            inc,
            ["Net Income", "Net Income Common Stockholders", "Net Income Continuous Operations"],
            1,
        ),
        # Rendiconto Finanziario
        "ocf_0": safe_get(
            cf,
            ["Operating Cash Flow", "Total Cash From Operating Activities", "Cash Flow From Continuing Operating Activities"],
            0,
        ),
        "icf_0": safe_get(
            cf,
            ["Investing Cash Flow", "Total Cashflows From Investing Activities", "Cash Flow From Continuing Investing Activities"],
            0,
        ),
        "fcf_fin_0": safe_get(
            cf,
            ["Financing Cash Flow", "Total Cash From Financing Activities", "Cash Flow From Continuing Financing Activities"],
            0,
        ),
        "capex_0": safe_get(cf, ["Capital Expenditure", "Capital Expenditures", "Purchase Of PPE"], 0),
        "free_cf_0": safe_get(cf, ["Free Cash Flow"], 0),
        "sbc_0": safe_get(cf, ["Stock Based Compensation"], 0),
        "history": extract_historical_series(inc, cf),
    }


# =============================================================================
# MOTORE MATEMATICO PURO (FONTI PEER-REVIEWED & ISTITUZIONALI)
# =============================================================================

def evaluate_revenue_stability(history: list[dict[str, Any]]) -> str:
    """Valuta la stabilità dei ricavi su 3-4 anni (principio qualità AQR / Mohanram)."""
    revs = [r["Ricavi"] for r in history if is_valid_number(r.get("Ricavi")) and float(r["Ricavi"]) > 0]
    if len(revs) < 3:
        return "Storico insufficiente (<3 anni)"
    growths = [(revs[i] - revs[i - 1]) / revs[i - 1] for i in range(1, len(revs))]
    if all(g > 0.02 for g in growths):
        return "Crescita costante"
    if revs[-1] > revs[0] * 1.05 and sum(1 for g in growths if g > 0) >= len(growths) - 1:
        return "Crescita con lievi oscillazioni"
    if all(g < -0.02 for g in growths):
        return "Calo continuativo"
    if revs[-1] < revs[0] * 0.95:
        return "Tendenza in calo"
    return "Stabile / Ciclica"


def compute_fundamental_metrics(d: dict[str, Any]) -> dict[str, Any]:
    """
    Calcola l'intero impianto fondamentale moderno su un dizionario puro di bilancio:
      - Altman adattivo (Z 1968 manifatturiero vs Z'' 1995 non manifatturiero; escluso su banche)
      - Piotroski F-Score (0-9) con conteggio dei criteri realmente valutabili
      - Novy-Marx Gross Profitability (Gross Profit / Total Assets, JFE 2013)
      - ROIC reale (tassa effettiva 10%-35%, gestione capitale investito negativo)
      - Dickinson Cash Flow Lifecycle (2011) + Reinvestimento moderno (CapEx + R&D)
      - FCF Reale al netto Stock-Based Compensation (Damodaran & Mauboussin)
      - Sloan Accrual Ratio (1996), Cash Runway, Copertura Interessi, Diluizione Azionaria
      - Check-list 5 Semafori, Red Flags automatiche, Sintesi semplice e Spunti Verifica Notizie
    """
    ticker = d["ticker"]
    name = d["name"]
    sector = d["sector"]
    industry = d["industry"]
    country = d["country"]
    currency = (d.get("currency") or "").strip().upper()
    trading_currency = (d.get("trading_currency") or currency or "").strip().upper()
    currency_mismatch = bool(currency and trading_currency and currency != trading_currency)
    price = d.get("price")
    market_cap = d.get("market_cap")
    high_52w = d.get("high_52w")
    fiscal_year = d.get("fiscal_year", "N/D")
    years_available = int(d.get("years_available") or 0)
    history = d.get("history") or []

    ta_0, ta_1, ta_2 = d.get("total_assets_0"), d.get("total_assets_1"), d.get("total_assets_2")
    ca_0, ca_1 = d.get("curr_assets_0"), d.get("curr_assets_1")
    cl_0, cl_1 = d.get("curr_liab_0"), d.get("curr_liab_1")
    tl_0 = d.get("total_liab_0")
    re_0 = d.get("retained_earnings_0")
    eq_0, eq_1 = d.get("equity_0"), d.get("equity_1")
    total_eq_gross_mi_0 = d.get("total_equity_gross_mi_0")
    # Identità contabile fondamentale (Attivo = Passivo + Patrimonio) come fallback se Yahoo omette Total Liabilities (es. IFRS)
    if tl_0 is None and ta_0 is not None and ta_0 > 0:
        eq_for_tl = total_eq_gross_mi_0 if total_eq_gross_mi_0 is not None else eq_0
        if eq_for_tl is not None and (ta_0 - eq_for_tl) > 0:
            tl_0 = ta_0 - eq_for_tl
    lt_debt_0, lt_debt_1 = d.get("lt_debt_0"), d.get("lt_debt_1")
    curr_debt_0, curr_debt_1 = d.get("curr_debt_0"), d.get("curr_debt_1")
    debt_0 = d.get("total_debt_0")
    if debt_0 is None and (lt_debt_0 is not None or curr_debt_0 is not None):
        debt_0 = (lt_debt_0 or 0.0) + (curr_debt_0 or 0.0)
    debt_1 = d.get("total_debt_1")
    if debt_1 is None and (lt_debt_1 is not None or curr_debt_1 is not None):
        debt_1 = (lt_debt_1 or 0.0) + (curr_debt_1 or 0.0)
    cash_0, cash_1 = d.get("cash_0"), d.get("cash_1")
    sh_0, sh_1 = d.get("shares_0"), d.get("shares_1")

    rev_0, rev_1 = d.get("revenue_0"), d.get("revenue_1")
    cogs_0, cogs_1 = d.get("cost_of_revenue_0"), d.get("cost_of_revenue_1")
    gp_0 = d.get("gross_profit_0")
    if gp_0 is None and rev_0 is not None and cogs_0 is not None:
        gp_0 = rev_0 - abs(cogs_0)
    gp_1 = d.get("gross_profit_1")
    if gp_1 is None and rev_1 is not None and cogs_1 is not None:
        gp_1 = rev_1 - abs(cogs_1)
    ebit_0 = d.get("ebit_0")
    pretax_0 = d.get("pretax_income_0")
    tax_0 = d.get("tax_provision_0")
    int_exp_0 = d.get("interest_expense_0")
    rd_0 = d.get("rd_0")
    ni_0, ni_1 = d.get("net_income_0"), d.get("net_income_1")

    ocf_0 = d.get("ocf_0")
    icf_0 = d.get("icf_0")
    fcf_fin_0 = d.get("fcf_fin_0")
    capex_0 = d.get("capex_0")
    free_cf_0 = d.get("free_cf_0")
    sbc_raw = d.get("sbc_0")

    if free_cf_0 is None and ocf_0 is not None and capex_0 is not None:
        free_cf_0 = ocf_0 - abs(capex_0)

    # Stock-Based Compensation e Free Cash Flow Reale (Damodaran & Mauboussin)
    # Considera solo oneri SBC positivi (ignora eventuali storni contabili negativi)
    sbc_reported = sbc_raw is not None and sbc_raw > 0
    sbc_val = float(sbc_raw) if sbc_reported else 0.0
    fcf_real = (free_cf_0 - sbc_val) if free_cf_0 is not None else None

    is_fin = is_financial_company(sector, industry)
    is_reit = (sector == "Real Estate") or ("reit" in (industry or "").lower())
    notes: list[str] = []
    if is_fin:
        notes.append(
            "Settore finanziario: Altman Z-Score e ROIC industriale esclusi automaticamente "
            "(per banche/assicurazioni la redditività usa il ROE)."
        )
    if is_reit:
        notes.append(
            "Settore Immobiliare (REIT): i REIT hanno ammortamenti elevati e distribuiscono gran parte degli utili per legge; "
            "affiancare sempre il FFO (Funds From Operations) al P/E tradizionale."
        )
    if currency_mismatch:
        notes.append(
            f"Valuta di borsa ({trading_currency}) diversa dalla valuta di bilancio ({currency}): "
            "per evitare errori di cambio, i rapporti misti tra prezzo di borsa e voci di bilancio "
            "(es. FCF Yield) non vengono mescolati senza conversione valutaria."
        )

    # Controllo freschezza dati di bilancio (> 18 mesi = ~550 giorni)
    stale_statement = False
    if fiscal_year and fiscal_year != "N/D":
        try:
            fy_date = datetime.date.fromisoformat(str(fiscal_year)[:10])
            if (datetime.date.today() - fy_date).days > 550:
                stale_statement = True
                notes.append(
                    f"Bilancio annuale datato ({fiscal_year}): i dati su Yahoo Finance potrebbero non includere l'ultimo esercizio chiuso."
                )
        except ValueError:
            pass

    # --- 1. ALTMAN ADATTIVO (Z 1968 MANIFATTURIERO vs Z'' 1995 NON MANIFATTURIERO) ---
    altman_score: float | None = None
    altman_norm: float | None = None
    altman_model: str
    altman_band: str

    if is_fin:
        altman_model = "Escluso (Settore Finanziario)"
        altman_band = "N/A (Finanziario)"
    elif (
        ta_0 is not None
        and ta_0 > 0
        and tl_0 is not None
        and tl_0 > 0
        and ca_0 is not None
        and cl_0 is not None
        and ebit_0 is not None
    ):
        wc = ca_0 - cl_0
        a_ratio = wc / ta_0
        b_ratio = (re_0 / ta_0) if re_0 is not None else 0.0
        c_ratio = ebit_0 / ta_0

        if sector in MANUFACTURING_SECTORS:
            can_use_mcap = (market_cap is not None and market_cap > 0 and not currency_mismatch)
            if rev_0 is not None and (can_use_mcap or eq_0 is not None):
                altman_model = "Altman Z (1968 Manifatturiero)"
                d_ratio = (market_cap / tl_0) if can_use_mcap else (eq_0 / tl_0)
                e_ratio = rev_0 / ta_0
                altman_score = 1.2 * a_ratio + 1.4 * b_ratio + 3.3 * c_ratio + 0.6 * d_ratio + 1.0 * e_ratio
                if altman_score > 2.99:
                    altman_band = "Zona Sicura"
                elif altman_score >= 1.81:
                    altman_band = "Zona Grigia"
                else:
                    altman_band = "Zona di Allarme"
                altman_norm = clamp(((altman_score - 0.5) / 4.0) * 100.0, 0.0, 100.0)
            else:
                altman_model = "Dati insufficienti"
                altman_band = "N/D"
        else:
            if eq_0 is not None:
                altman_model = "Altman Z'' (1995 Non Manifatturiero)"
                d_book = eq_0 / tl_0
                altman_score = 6.56 * a_ratio + 3.26 * b_ratio + 6.72 * c_ratio + 1.05 * d_book
                if altman_score > 2.60:
                    altman_band = "Zona Sicura"
                elif altman_score >= 1.10:
                    altman_band = "Zona Grigia"
                else:
                    altman_band = "Zona di Allarme"
                altman_norm = clamp(((altman_score + 0.5) / 5.5) * 100.0, 0.0, 100.0)
            else:
                altman_model = "Dati insufficienti"
                altman_band = "N/D"
    else:
        altman_model = "Dati insufficienti"
        altman_band = "N/D"

    # --- 2. PIOTROSKI F-SCORE (2000, 0-9) FEDELE AL PAPER ORIGINALE ---
    # Quando sono disponibili 3 anni di Totale Attivo (ta_0, ta_1, ta_2), usa Beginning Total Assets
    # per ROA/ATO e Average Total Assets per ΔLEV come nel paper Piotroski (2000); altrimenti fallback a 2 anni.
    f_score = 0
    f_evaluable = 0

    # 1) ROA > 0
    if ni_0 is not None:
        f_evaluable += 1
        if ni_0 > 0:
            f_score += 1
    # 2) CFO > 0
    if ocf_0 is not None:
        f_evaluable += 1
        if ocf_0 > 0:
            f_score += 1
    # 3) ΔROA > 0
    if ni_0 is not None and ni_1 is not None:
        if ta_1 and ta_1 > 0 and ta_2 and ta_2 > 0:
            f_evaluable += 1
            if (ni_0 / ta_1) > (ni_1 / ta_2):
                f_score += 1
        elif ta_0 and ta_0 > 0 and ta_1 and ta_1 > 0:
            f_evaluable += 1
            if (ni_0 / ta_0) > (ni_1 / ta_1):
                f_score += 1
    # 4) Qualità utili (CFO > Net Income)
    if ocf_0 is not None and ni_0 is not None:
        f_evaluable += 1
        if ocf_0 > ni_0:
            f_score += 1
    # 5) ΔLEV <= 0 (debito a lungo termine / attivo medio in calo o invariato)
    lt_0_eff = lt_debt_0 if lt_debt_0 is not None else (0.0 if (debt_0 is not None and debt_0 == 0) else None)
    lt_1_eff = lt_debt_1 if lt_debt_1 is not None else (0.0 if (debt_1 is not None and debt_1 == 0) else None)
    if lt_0_eff is not None and lt_1_eff is not None:
        if ta_0 and ta_0 > 0 and ta_1 and ta_1 > 0 and ta_2 and ta_2 > 0:
            avg_ta_0 = (ta_0 + ta_1) / 2.0
            avg_ta_1 = (ta_1 + ta_2) / 2.0
            f_evaluable += 1
            if (lt_0_eff / avg_ta_0) <= (lt_1_eff / avg_ta_1):
                f_score += 1
        elif ta_0 and ta_0 > 0 and ta_1 and ta_1 > 0:
            f_evaluable += 1
            if (lt_0_eff / ta_0) <= (lt_1_eff / ta_1):
                f_score += 1
    # 6) ΔLIQ > 0 (Current Ratio in aumento)
    if ca_0 is not None and cl_0 and cl_0 > 0 and ca_1 is not None and cl_1 and cl_1 > 0:
        f_evaluable += 1
        if (ca_0 / cl_0) > (ca_1 / cl_1):
            f_score += 1
    # 7) Nessuna emissione di nuove azioni (tolleranza tecnica 0.2% per arrotondamenti)
    if sh_0 is not None and sh_1 is not None and sh_1 > 0:
        f_evaluable += 1
        if sh_0 <= sh_1 * 1.002:
            f_score += 1
    # 8) ΔGM > 0 (Margine Lordo in aumento)
    if gp_0 is not None and rev_0 and rev_0 > 0 and gp_1 is not None and rev_1 and rev_1 > 0:
        f_evaluable += 1
        if (gp_0 / rev_0) > (gp_1 / rev_1):
            f_score += 1
    # 9) ΔATO > 0 (Rotazione Asset in aumento)
    if rev_0 is not None and rev_1 is not None:
        if ta_1 and ta_1 > 0 and ta_2 and ta_2 > 0:
            f_evaluable += 1
            if (rev_0 / ta_1) > (rev_1 / ta_2):
                f_score += 1
        elif ta_0 and ta_0 > 0 and ta_1 and ta_1 > 0:
            f_evaluable += 1
            if (rev_0 / ta_0) > (rev_1 / ta_1):
                f_score += 1

    f_norm = ((f_score / f_evaluable) * 100.0) if f_evaluable > 0 else None

    if years_available < 2 or f_evaluable < 6:
        data_completeness = f"Parziale ({f_evaluable}/9 criteri F valutabili)"
        notes.append("Storico di bilancio parziale (<2 anni completi): alcuni confronti anno su anno non sono disponibili.")
    else:
        data_completeness = "Completa"

    # --- 3. NOVY-MARX GROSS PROFITABILITY (JFE 2013) ---
    gpa_pct: float | None = None
    gpa_norm: float | None = None
    if not is_fin and gp_0 is not None and ta_0 is not None and ta_0 > 0:
        gpa_pct = (gp_0 / ta_0) * 100.0
        gpa_norm = clamp((gpa_pct / 45.0) * 100.0, 0.0, 100.0)

    # --- 4. ROIC REALE (MAUBOUSSIN / DAMODARAN: TASSA EFFETTIVA + CAPITALE INVESTITO MEDIO) ---
    if tax_0 is not None and pretax_0 is not None and pretax_0 > 0:
        eff_tax_rate = clamp(tax_0 / pretax_0, 0.10, 0.35)
    else:
        eff_tax_rate = 0.21

    nopat = (ebit_0 * (1.0 - eff_tax_rate)) if ebit_0 is not None else None
    ic_0 = (eq_0 + (debt_0 or 0.0) - (cash_0 or 0.0)) if eq_0 is not None else None
    ic_1 = (eq_1 + (debt_1 or 0.0) - (cash_1 or 0.0)) if eq_1 is not None else None

    if ic_0 is not None and ic_1 is not None and ic_0 > 0 and ic_1 > 0:
        invested_capital: float | None = (ic_0 + ic_1) / 2.0
    else:
        invested_capital = ic_0

    interest_coverage: float | None = None
    if ebit_0 is not None and int_exp_0 is not None and abs(int_exp_0) > 0:
        interest_coverage = ebit_0 / abs(int_exp_0)

    net_debt: float | None = None
    if debt_0 is not None or cash_0 is not None:
        net_debt = (debt_0 or 0.0) - (cash_0 or 0.0)

    roic_pct: float | None = None
    roic_spread_pct: float | None = None
    roic_norm: float | None = None
    neg_ic_strength = False
    distressed_neg_equity = False
    healthy_buyback_neg_equity = bool(
        eq_0 is not None
        and eq_0 <= 0
        and fcf_real is not None
        and fcf_real > 0
        and interest_coverage is not None
        and interest_coverage >= 5.0
        and altman_band != "Zona di Allarme"
    )
    if not is_fin and eq_0 is not None and eq_0 <= 0:
        if healthy_buyback_neg_equity:
            notes.append(
                "Patrimonio netto contabile negativo ma sostenuto da forte cassa libera e copertura interessi elevata "
                "(tipico di aziende mature con forti buyback azionari)."
            )
        else:
            distressed_neg_equity = True
            notes.append(
                "Patrimonio netto negativo: le passività superano le attività contabili (segnale di tensione patrimoniale)."
            )

    avg_eq = ((eq_0 + eq_1) / 2.0) if (eq_0 and eq_0 > 0 and eq_1 and eq_1 > 0) else eq_0
    roe_pct = ((ni_0 / avg_eq) * 100.0) if (ni_0 is not None and avg_eq and avg_eq > 0) else d.get("info_roe")

    if is_fin:
        # Per banche e assicurazioni il debito è parte del modello di business: usa ROE come misura di redditività
        if roe_pct is not None:
            roic_norm = clamp(((roe_pct + 2.0) / 18.0) * 100.0, 0.0, 100.0)
    elif nopat is not None and invested_capital is not None:
        if invested_capital > 0:
            raw_roic = (nopat / invested_capital) * 100.0
            if (
                rev_0
                and rev_0 > 0
                and invested_capital < 0.02 * rev_0
                and nopat > 0
                and not distressed_neg_equity
                and ((eq_0 is not None and eq_0 > 0) or healthy_buyback_neg_equity)
            ):
                neg_ic_strength = True
                roic_pct = clamp(raw_roic, -100.0, 150.0)
                roic_spread_pct = roic_pct - WACC_BENCHMARK_PCT
                roic_norm = 95.0
                notes.append("Cassa netta molto elevata: il capitale investito netto è minimo (modello ad alta efficienza di cassa).")
            elif distressed_neg_equity:
                # Patrimonio negativo da perdite con piccolo residuo positivo di capitale investito: non falsare il ROIC
                roic_norm = 15.0 if nopat > 0 else 5.0
            else:
                roic_pct = clamp(raw_roic, -150.0, 200.0)
                roic_spread_pct = roic_pct - WACC_BENCHMARK_PCT
                roic_norm = clamp(((roic_pct + 5.0) / 25.0) * 100.0, 0.0, 100.0)
        else:
            if (
                nopat > 0
                and (ocf_0 is not None and ocf_0 > 0)
                and not distressed_neg_equity
                and ((eq_0 is not None and eq_0 > 0) or healthy_buyback_neg_equity)
            ):
                neg_ic_strength = True
                roic_norm = 90.0
                notes.append("Capitale investito negativo con utili e cassa positivi: l'azienda si finanzia con la propria cassa/clienti (segno di grande forza).")
            elif distressed_neg_equity:
                roic_norm = 15.0 if nopat > 0 else 5.0
            else:
                roic_norm = 10.0

    # --- 5. SCUDI ANTI-TRAPPOLA: SLOAN ACCRUAL (1996), CASH RUNWAY FISICA, INTERESSI, DILUIZIONE ---
    avg_assets_sloan = ((ta_0 + ta_1) / 2.0) if (ta_0 and ta_0 > 0 and ta_1 and ta_1 > 0) else ta_0
    sloan_accrual_pct: float | None = None
    if ni_0 is not None and ocf_0 is not None and avg_assets_sloan is not None and avg_assets_sloan > 0:
        sloan_accrual_pct = ((ni_0 - ocf_0) / avg_assets_sloan) * 100.0

    cash_conversion: float | None = None
    if ni_0 is not None and ni_0 > 0 and ocf_0 is not None:
        cash_conversion = ocf_0 / ni_0

    # Cash Runway misura il consumo REALE di liquidità in banca (solo se FCF contabile < 0, non per SBC non monetaria)
    cash_runway_years: float | None = None
    if free_cf_0 is not None and free_cf_0 < 0 and cash_0 is not None and cash_0 >= 0:
        cash_runway_years = cash_0 / abs(free_cf_0)

    dilution_yoy_pct: float | None = None
    if sh_0 is not None and sh_1 is not None and sh_1 > 0:
        dilution_yoy_pct = ((sh_0 - sh_1) / sh_1) * 100.0
        if dilution_yoy_pct > 100.0 or dilution_yoy_pct < -50.0:
            notes.append(
                f"Variazione anomala del numero azioni ({fmt_num(dilution_yoy_pct, 1)}%): verificare se dovuta a stock split / raggruppamento non rettificato su Yahoo o a un'operazione straordinaria."
            )

    current_ratio: float | None = None
    if ca_0 is not None and cl_0 is not None and cl_0 > 0:
        current_ratio = ca_0 / cl_0
    elif d.get("info_current_ratio") is not None:
        current_ratio = d["info_current_ratio"]

    debt_to_equity: float | None = None
    if debt_0 is not None and eq_0 is not None and eq_0 > 0:
        debt_to_equity = debt_0 / eq_0
    elif (eq_0 is None or eq_0 > 0) and d.get("info_debt_to_equity") is not None:
        debt_to_equity = d["info_debt_to_equity"]

    # --- 6. CRESCITA, MARGINI E VALUTAZIONE ---
    rev_growth_yoy_pct: float | None = None
    if rev_0 is not None and rev_1 is not None and abs(rev_1) > 0:
        rev_growth_yoy_pct = ((rev_0 - rev_1) / abs(rev_1)) * 100.0

    gross_margin_pct = ((gp_0 / rev_0) * 100.0) if (gp_0 is not None and rev_0 and rev_0 > 0) else None
    operating_margin_pct = ((ebit_0 / rev_0) * 100.0) if (ebit_0 is not None and rev_0 and rev_0 > 0) else None
    net_margin_pct = ((ni_0 / rev_0) * 100.0) if (ni_0 is not None and rev_0 and rev_0 > 0) else None

    rd_abs = abs(rd_0) if rd_0 is not None else 0.0
    capex_abs = abs(capex_0) if capex_0 is not None else 0.0
    rd_to_rev_pct = ((rd_abs / rev_0) * 100.0) if (rd_0 is not None and rev_0 and rev_0 > 0) else None
    reinv_total_pct = (((capex_abs + rd_abs) / ocf_0) * 100.0) if (ocf_0 is not None and ocf_0 > 0) else None

    fcf_yield_real_pct = (
        ((fcf_real / market_cap) * 100.0)
        if (not currency_mismatch and fcf_real is not None and market_cap and market_cap > 0)
        else None
    )
    pct_from_52w_high = (
        ((price - high_52w) / high_52w) * 100.0
        if (price is not None and high_52w is not None and high_52w > 0)
        else None
    )

    pe_trailing = d.get("pe_trailing")
    pe_forward = d.get("pe_forward")
    ps_ratio = d.get("ps_ratio")
    if ps_ratio is None and not currency_mismatch and market_cap and rev_0 and rev_0 > 0:
        ps_ratio = market_cap / rev_0
    if pe_trailing is None and not currency_mismatch and market_cap and ni_0 and ni_0 > 0:
        pe_trailing = market_cap / ni_0

    pe_ref = pe_forward if (pe_forward is not None and pe_forward > 0) else (
        pe_trailing if (pe_trailing is not None and pe_trailing > 0) else None
    )

    rev_stability = evaluate_revenue_stability(history)

    # --- 7. CICLO DI CASSA DI VICTORIA DICKINSON (2011) ---
    if ocf_0 is not None and icf_0 is not None and fcf_fin_0 is not None:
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

    # --- 8. COORDINATA Y — SOLIDITÀ MODERNA (0-100, SOGLIA 50) ---
    # Pilastro 3: Forza Economica Moderna (ROIC + Novy-Marx GPA)
    econ_parts = [v for v in (roic_norm, gpa_norm) if v is not None]
    econ_power_norm = (sum(econ_parts) / len(econ_parts)) if econ_parts else None

    # Pilastro 4: Qualità della Cassa Reale (OCF, FCF Reale netto SBC, Sloan Accrual, Debito/Interessi)
    cash_quality_score = 0.0
    cash_quality_weight = 0.0
    if ocf_0 is not None:
        cash_quality_weight += 35.0
        cash_quality_score += 35.0 if ocf_0 > 0 else 0.0
    if fcf_real is not None:
        cash_quality_weight += 25.0
        cash_quality_score += 25.0 if fcf_real > 0 else (8.0 if (free_cf_0 is not None and free_cf_0 > 0) else 0.0)
    if sloan_accrual_pct is not None:
        cash_quality_weight += 25.0
        # Sloan (1996): bassi accrual sono un segnale positivo solo se l'azienda genera cassa operativa
        if ocf_0 is not None and ocf_0 <= 0:
            cash_quality_score += 8.0 if sloan_accrual_pct <= 5.0 else 2.0
        elif sloan_accrual_pct <= 3.0:
            cash_quality_score += 25.0
        elif sloan_accrual_pct <= 8.0:
            cash_quality_score += 15.0
        else:
            cash_quality_score += 3.0
    if not is_fin:
        if (net_debt is not None and net_debt <= 0) or (interest_coverage is not None and interest_coverage >= 5.0):
            cash_quality_weight += 15.0
            cash_quality_score += 15.0
        elif (interest_coverage is not None and interest_coverage >= 2.5) or (
            interest_coverage is None and debt_to_equity is not None and debt_to_equity <= 0.6
        ):
            cash_quality_weight += 15.0
            cash_quality_score += 10.0
        elif interest_coverage is not None or (debt_to_equity is not None and debt_to_equity > 1.5) or (
            distressed_neg_equity and net_debt is not None and net_debt > 0
        ):
            cash_quality_weight += 15.0
            cash_quality_score += 2.0

    cash_quality_norm = ((cash_quality_score / cash_quality_weight) * 100.0) if cash_quality_weight > 0 else None

    y_components: list[tuple[float, float]] = []
    if altman_norm is not None:
        y_components.append((0.25, altman_norm))
    if f_norm is not None:
        y_components.append((0.25, f_norm))
    if econ_power_norm is not None:
        y_components.append((0.30, econ_power_norm))
    if cash_quality_norm is not None:
        y_components.append((0.20, cash_quality_norm))

    if len(y_components) < 2:
        data_completeness = f"Molto parziale ({len(y_components)}/4 pilastri valutabili)"
        notes.append("Dati di bilancio troppo frammentari su Yahoo Finance: il punteggio di solidità è puramente indicativo.")

    if y_components:
        total_w = sum(w for w, _ in y_components)
        y_coord = clamp(sum(w * v for w, v in y_components) / total_w, 2.0, 98.0)
    else:
        y_coord = 50.0

    # --- SURVIVAL GATE (CAP DI SOLVIBILITÀ: UN'AZIENDA IN CRISI ACUTA NON PUÒ RISULTARE "SOLIDA >= 50") ---
    if cash_runway_years is not None and cash_runway_years < 1.0:
        if y_coord > 38.0:
            y_coord = 38.0
            notes.append(
                f"Limite prudenziale di sopravvivenza applicato: autonomia di cassa inferiore a 1 anno ({fmt_num(cash_runway_years, 1)} anni)."
            )
    elif (
        not is_fin
        and altman_band == "Zona di Allarme"
        and ((interest_coverage is not None and interest_coverage < 1.5) or (ocf_0 is not None and ocf_0 <= 0))
    ):
        if y_coord > 44.0:
            y_coord = 44.0
            notes.append(
                "Limite prudenziale di solvibilità applicato: Altman in Zona di Allarme accompagnato da tensione sugli interessi o cassa operativa negativa."
            )

    # --- 9. COORDINATA X — FASE DEL CAPITALE (-100 a +100, SOGLIA 0) ---
    base_x_map = {
        "Avvio (Brucia-cassa)": -65.0,
        "Crescita (Semina)": -45.0,
        "Maturità (Raccolta)": 55.0,
        "Declino (Degrado)": 60.0,
        "Transizione / Ristrutturazione": 10.0,
        "Dati incompleti": 0.0,
    }
    x_coord = base_x_map.get(dickinson, 0.0)

    # Reinvestimento moderno: include sia CapEx (impianti) sia R&D (innovazione)
    if reinv_total_pct is not None:
        if reinv_total_pct > 75.0:
            x_coord -= 30.0
        elif reinv_total_pct > 45.0:
            x_coord -= 15.0
        elif reinv_total_pct < 25.0:
            x_coord += 15.0

    if fcf_real is not None:
        x_coord += 15.0 if fcf_real > 0 else -15.0

    # Forte spinta R&D (>15% dei ricavi) con crescita ricavi positiva segnala semina attiva anche in aziende mature
    if rd_to_rev_pct is not None and rd_to_rev_pct >= 15.0 and (rev_growth_yoy_pct is not None and rev_growth_yoy_pct >= 10.0):
        x_coord -= 25.0

    x_coord = clamp(x_coord, -95.0, 95.0)

    # --- 10. QUADRANTE ---
    if y_coord >= 50.0 and x_coord < 0.0:
        quadrante = "Zona di Semina"
    elif y_coord >= 50.0 and x_coord >= 0.0:
        quadrante = "Zona di Raccolta"
    elif y_coord < 50.0 and x_coord < 0.0:
        quadrante = "Degrado Brucia-Cassa"
    else:
        quadrante = "Degrado Strutturale"

    # --- 11. CHECK-LIST DEI 5 SEMAFORI PER NON ESPERTI ---
    semaphores: list[dict[str, str]] = []

    # Semaforo 1: Salute e Sopravvivenza
    if is_fin:
        if f_norm is not None and f_norm >= 60.0:
            s1_state, s1_msg = "Positivo", "Settore finanziario con trend di bilancio in miglioramento (Z-Score non applicabile)."
        else:
            s1_state, s1_msg = "Da monitorare", "Settore finanziario: valutare solidità patrimoniale specifica (es. CET1) nelle relazioni ufficiali."
    elif cash_runway_years is not None and cash_runway_years < 1.5:
        s1_state, s1_msg = "Allarme", f"Brucia cassa con soli {fmt_num(cash_runway_years, 1)} anni di autonomia: alto rischio di debiti o emissione di azioni."
    elif altman_band == "Zona Sicura" and (interest_coverage is None or interest_coverage >= 4.0):
        s1_state, s1_msg = "Positivo", f"Basi finanziarie solide ({altman_band} su {altman_model}) e debito sotto controllo."
    elif altman_band == "Zona di Allarme" or (interest_coverage is not None and interest_coverage < 2.0):
        s1_state, s1_msg = "Allarme", "Segnali di tensione finanziaria o debito pesante rispetto agli utili operativi."
    else:
        s1_state, s1_msg = "Da monitorare", f"Solidità intermedia ({altman_band}): tenere d'occhio liquidità e scadenze del debito."
    semaphores.append({"Pilastro": "1. Salute e Sopravvivenza", "Esito": s1_state, "Spiegazione": s1_msg})

    # Semaforo 2: Qualità degli Utili e Cassa Reale (al netto SBC)
    if ocf_0 is not None and ocf_0 > 0 and fcf_real is not None and fcf_real > 0 and (sloan_accrual_pct is None or sloan_accrual_pct <= 5.0):
        s2_state, s2_msg = "Positivo", "Gli utili diventano cassa vera in banca anche togliendo i compensi in azioni (SBC)."
    elif free_cf_0 is not None and free_cf_0 > 0 and fcf_real is not None and fcf_real <= 0:
        s2_state, s2_msg = "Allarme", "La cassa libera sembra positiva ma svanisce se si sottraggono le azioni date come compenso (SBC)."
    elif ocf_0 is not None and ocf_0 <= 0:
        s2_state, s2_msg = "Allarme", "L'attività principale sta ancora consumando cassa invece di produrla."
    elif sloan_accrual_pct is not None and sloan_accrual_pct > 8.0:
        s2_state, s2_msg = "Da monitorare", "Gli utili dichiarati sono molto più alti della cassa effettivamente incassata (Sloan Accrual elevato)."
    else:
        s2_state, s2_msg = "Da monitorare", "Genera cassa operativa, ma la cassa libera reale è negativa o ridotta dagli investimenti."
    semaphores.append({"Pilastro": "2. Utili Veri e Cassa Reale", "Esito": s2_state, "Spiegazione": s2_msg})

    # Semaforo 3: Forza Economica e Creazione di Valore (ROIC & Novy-Marx GPA; ROE per banche/assicurazioni)
    if is_fin:
        if roe_pct is not None and roe_pct >= 12.0:
            s3_state, s3_msg = "Positivo", f"Buona redditività per il settore finanziario (ROE {fmt_num(roe_pct, 1)}%, ROIC non applicabile alle banche)."
        elif roe_pct is not None and roe_pct >= 8.0:
            s3_state, s3_msg = "Da monitorare", f"Redditività nella media per il settore finanziario (ROE {fmt_num(roe_pct, 1)}%)."
        elif roe_pct is not None:
            s3_state, s3_msg = "Allarme", f"Redditività bassa per un istituto finanziario (ROE {fmt_num(roe_pct, 1)}%)."
        else:
            s3_state, s3_msg = "Da monitorare", "ROE non disponibile per valutare la redditività del settore finanziario."
    elif neg_ic_strength or ((roic_pct is not None and roic_pct >= 12.0) and (gpa_pct is None or gpa_pct >= 18.0)):
        s3_state, s3_msg = "Positivo", "Business molto redditizio: crea vera ricchezza ben sopra la soglia prudenziale del 9%."
    elif roic_pct is not None and roic_pct >= WACC_BENCHMARK_PCT:
        s3_state, s3_msg = "Positivo", "Il capitale investito rende più del costo del denaro (crea valore per gli azionisti)."
    elif roic_pct is None and gpa_pct is not None and gpa_pct >= 30.0:
        s3_state, s3_msg = "Positivo", "Elevata redditività lorda sugli asset (Novy-Marx GPA): forte generazione economica di base."
    elif roic_pct is not None and roic_pct < 5.0:
        s3_state, s3_msg = "Allarme", "Rendimento del capitale molto basso: anche crescendo, l'azienda fatica a creare valore."
    else:
        s3_state, s3_msg = "Da monitorare", "Redditività economica moderata: verificare se i nuovi investimenti miglioreranno i margini."
    semaphores.append({"Pilastro": "3. Forza del Business e Valore", "Esito": s3_state, "Spiegazione": s3_msg})

    # Semaforo 4: Prezzo di Borsa (Valutazione + Scudo Value Trap / Utili Straordinari)
    if pe_ref is not None:
        if pe_ref < 3.0:
            s4_state, s4_msg = "Da monitorare", f"P/E anomalamente basso ({fmt_num(pe_ref, 1)}x): spesso segnala un utile straordinario non ripetibile o un atteso crollo degli utili."
        elif pe_ref <= 18.0 and y_coord < 50.0:
            s4_state, s4_msg = "Da monitorare", f"Prezzo basso rispetto agli utili (P/E ~{fmt_num(pe_ref, 1)}x), ma la solidità finanziaria è debole: possibile trappola di valore."
        elif pe_ref <= 18.0 and (fcf_yield_real_pct is None or fcf_yield_real_pct >= 4.0):
            s4_state, s4_msg = "Positivo", f"Prezzo contenuto rispetto agli utili (P/E ~{fmt_num(pe_ref, 1)}x) con buon rendimento di cassa."
        elif pe_ref <= 28.0:
            s4_state, s4_msg = "Da monitorare", f"Prezzo nella media di mercato (P/E ~{fmt_num(pe_ref, 1)}x): coerente se l'azienda continua a crescere."
        else:
            s4_state, s4_msg = "Allarme", f"Prezzo elevato (P/E ~{fmt_num(pe_ref, 1)}x): il mercato sconta aspettative molto alte e lascia poco margine d'errore."
    elif ps_ratio is not None:
        if ps_ratio > 10.0:
            s4_state, s4_msg = "Allarme", f"Senza utili positivi e con prezzo alto rispetto alle vendite (P/S {fmt_num(ps_ratio, 1)}x): titolo molto speculativo."
        else:
            s4_state, s4_msg = "Da monitorare", f"Senza utili positivi al momento (P/S {fmt_num(ps_ratio, 1)}x): valutare in base a crescita e autonomia di cassa."
    else:
        s4_state, s4_msg = "Da monitorare", "Multipli di valutazione non disponibili su Yahoo Finance."
    semaphores.append({"Pilastro": "4. Prezzo di Borsa", "Esito": s4_state, "Spiegazione": s4_msg})

    # Semaforo 5: Rispetto dell'Azionista (Diluizione & Buyback)
    if dilution_yoy_pct is None:
        s5_state, s5_msg = "Da monitorare", "Dati storici sul numero di azioni non disponibili per verificare la diluizione."
    elif dilution_yoy_pct <= 0.5:
        s5_state, s5_msg = "Positivo", f"Nessuna diluizione ({fmt_num(dilution_yoy_pct, 1)}% azioni nell'ultimo anno): la tua quota dell'azienda resta protetta o cresce."
    elif dilution_yoy_pct <= 4.0:
        s5_state, s5_msg = "Da monitorare", f"Lieve aumento delle azioni in circolazione (+{fmt_num(dilution_yoy_pct, 1)}%): controllare il peso dei piani in azioni."
    else:
        s5_state, s5_msg = "Allarme", f"Forte diluizione (+{fmt_num(dilution_yoy_pct, 1)}% nuove azioni in un anno): la fetta di azienda di chi già possiede il titolo si riduce."
    semaphores.append({"Pilastro": "5. Rispetto dell'Azionista", "Esito": s5_state, "Spiegazione": s5_msg})

    # --- 12. CAMPANELLI D'ALLARME (RED FLAGS) E SPUNTI PER RICERCA NOTIZIE IA ---
    red_flags: list[str] = []
    news_prompts: list[str] = []

    if stale_statement:
        red_flags.append(f"Bilancio datato ({fiscal_year}): verificare l'ultima relazione annuale ufficiale prima di decidere.")
        news_prompts.append("Verifica se l'azienda ha pubblicato bilanci più recenti, ha cambiato quotazione o ha ritardi nelle comunicazioni.")

    if distressed_neg_equity:
        red_flags.append("Patrimonio netto negativo: i debiti e le passività superano il valore contabile degli asset aziendali.")
        news_prompts.append("Verifica i piani di ristrutturazione del debito, eventuali aumenti di capitale o la tenuta della liquidità.")

    if cash_runway_years is not None and cash_runway_years < 1.5:
        red_flags.append(f"Autonomia di cassa ridotta ({fmt_num(cash_runway_years, 1)} anni): possibile necessità di nuovi prestiti o aumenti di capitale.")
        news_prompts.append("Verifica se sono annunciati finanziamenti, sovvenzioni governative o aumenti di capitale per sostenere la cassa.")

    if free_cf_0 is not None and free_cf_0 > 0 and fcf_real is not None and fcf_real <= 0:
        red_flags.append("Free Cash Flow positivo solo sulla carta: i compensi in azioni (SBC) assorbono l'intera cassa libera.")
        news_prompts.append("Verifica le critiche degli analisti su Stock-Based Compensation e reale redditività per azione.")

    if sloan_accrual_pct is not None and sloan_accrual_pct > 8.0:
        red_flags.append(f"Sloan Accrual Ratio elevato ({fmt_num(sloan_accrual_pct, 1)}%): gli utili contabili superano nettamente la cassa incassata.")
        news_prompts.append("Verifica se ci sono ritardi negli incassi, aumento anomalo delle scorte o revisioni contabili.")

    if pe_ref is not None and pe_ref < 3.0:
        red_flags.append(f"P/E anomalamente basso ({fmt_num(pe_ref, 1)}x): possibile utile straordinario non ripetibile o rischio trappola di valore.")
        news_prompts.append("Verifica se l'utile dell'ultimo anno include vendite di asset, crediti fiscali straordinari o se gli analisti prevedono un crollo degli utili.")

    if quadrante == "Zona di Semina" and roic_pct is not None and roic_pct < WACC_BENCHMARK_PCT and not neg_ic_strength:
        red_flags.append(f"Semina a basso rendimento (ROIC {fmt_num(roic_pct, 1)}% < 9%): i capitali reinvestiti rendono ancora poco.")
        news_prompts.append("Verifica su quali progetti o stabilimenti l'azienda sta investendo e quando è atteso il ritorno economico.")

    if quadrante == "Zona di Semina" and rev_growth_yoy_pct is not None and rev_growth_yoy_pct <= -5.0:
        red_flags.append(f"Semina con ricavi in calo ({fmt_num(rev_growth_yoy_pct, 1)}% YoY): verificare se gli investimenti sono difensivi e non di vera crescita.")
        news_prompts.append("Verifica se gli elevati investimenti stanno finanziando nuova crescita o solo la manutenzione di un business in contrazione.")

    if dilution_yoy_pct is not None and dilution_yoy_pct > 5.0:
        red_flags.append(f"Forte diluizione azionaria (+{fmt_num(dilution_yoy_pct, 1)}% in un anno).")
        news_prompts.append("Verifica i motivi dell'emissione di nuove azioni (acquisizioni, raccolta fondi o piani dipendenti).")

    if interest_coverage is not None and interest_coverage < 2.0:
        if interest_coverage < 0:
            red_flags.append("Utile operativo negativo: al momento l'attività operativa non copre gli interessi sul debito.")
        else:
            red_flags.append(f"Copertura interessi debole ({fmt_num(interest_coverage, 1)}x): il peso degli interessi incide fortemente sul margine operativo.")
        news_prompts.append("Verifica scadenze del debito, rifinanziamenti o rating di credito recenti.")

    if pct_from_52w_high is not None and pct_from_52w_high <= -30.0:
        red_flags.append(f"Titolo in calo del {fmt_num(abs(pct_from_52w_high), 1)}% rispetto al massimo dell'ultimo anno.")
        news_prompts.append("Verifica la causa principale del forte ribasso di borsa dell'ultimo anno (trimestrali, concorrenza, regolamentazione o ciclo di settore).")

    if rev_growth_yoy_pct is not None and rev_growth_yoy_pct <= -10.0:
        red_flags.append(f"Ricavi in contrazione significativa ({fmt_num(rev_growth_yoy_pct, 1)}% anno su anno).")
        news_prompts.append("Verifica se il calo delle vendite dipende da perdita di clienti, prezzi delle materie prime o ristrutturazioni.")

    # Spunti positivi/strategici per la ricerca notizie in base alla fase
    if quadrante == "Zona di Semina":
        news_prompts.append("L'azienda è in Zona di Semina: cerca notizie attendibili su nuovi stabilimenti, contratti pluriennali, lanci di prodotto o investimenti R&D che confermino l'espansione.")
    elif quadrante == "Zona di Raccolta":
        news_prompts.append("L'azienda è in Zona di Raccolta: verifica la tenuta del vantaggio competitivo, nuovi concorrenti, piani di dividendi/buyback e se la crescita dei ricavi sta rallentando.")
    elif quadrante == "Degrado Brucia-Cassa":
        news_prompts.append("L'azienda è in fase Brucia-Cassa: cerca aggiornamenti su tempi di messa a regime degli impianti, accordi commerciali vincolanti e traguardi verso il pareggio di cassa.")
    else:
        news_prompts.append("L'azienda è in Degrado Strutturale: verifica se esiste un piano di rilancio credibile, cambio management o dismissioni di rami d'azienda.")

    # --- 13. SINTESI AUTOMATICA IN ITALIANO SEMPLICE ---
    pos_count = sum(1 for s in semaphores if s["Esito"] == "Positivo")
    summary_parts = [
        f"{name} ({ticker}) si trova in {quadrante} (Solidità {fmt_num(y_coord, 0)}/100, fase di cassa: {dickinson})."
    ]
    if is_fin and roe_pct is not None:
        summary_parts.append(f"Nel settore finanziario mostra un ROE del {fmt_num(roe_pct, 1)}%.")
    elif neg_ic_strength:
        summary_parts.append("Opera con capitale investito negativo e cassa positiva, segno di un modello di business molto efficiente.")
    elif roic_pct is not None:
        if roic_pct >= 12.0:
            summary_parts.append(f"Il capitale investito rende molto bene (ROIC {fmt_num(roic_pct, 1)}%).")
        elif roic_pct < WACC_BENCHMARK_PCT:
            summary_parts.append(f"Il rendimento sul capitale è ancora sotto la soglia prudenziale del 9% (ROIC {fmt_num(roic_pct, 1)}%).")
    if cash_runway_years is not None:
        summary_parts.append(f"Al ritmo attuale di spesa ha circa {fmt_num(cash_runway_years, 1)} anni di autonomia di cassa.")
    elif fcf_real is not None and fcf_real > 0:
        summary_parts.append("Produce cassa libera reale anche al netto dei compensi in azioni (SBC).")
    if pe_ref is not None and pe_ref > 30.0:
        summary_parts.append(f"Attenzione al prezzo di borsa elevato (P/E ~{fmt_num(pe_ref, 1)}x).")
    simple_summary = " ".join(summary_parts)

    semaphores_summary = " | ".join(f"{s['Pilastro']}: {s['Esito']}" for s in semaphores)

    return {
        # Identità
        "Ticker": ticker,
        "Azienda": name,
        "Settore": sector,
        "Industria": industry,
        "Paese": country,
        "Valuta": currency,
        "Valuta_Borsa": trading_currency,
        "Prezzo": round(price, 2) if price is not None else None,
        "Capitalizzazione": market_cap,
        "Anno_Bilancio": fiscal_year,
        "Completezza_Dati": data_completeness,
        "Data_Analisi": datetime.date.today().isoformat(),
        # Mappa 2x2 & Ciclo
        "Quadrante": quadrante,
        "X_Fase_Capitale": round(x_coord, 1),
        "Y_Solidita": round(y_coord, 1),
        "Fase_Dickinson": dickinson,
        "Sintesi_Semplice": simple_summary,
        # Modelli Peer-Reviewed
        "Modello_Altman_Usato": altman_model,
        "Altman_Score": round(altman_score, 2) if altman_score is not None else None,
        "Fascia_Altman": altman_band,
        "Piotroski_F_Score": f"{f_score}/{f_evaluable}" if f_evaluable > 0 else "N/D",
        "Piotroski_Punti": f_score,
        "Piotroski_Criteri_Valutati": f_evaluable,
        "NovyMarx_Gross_Profitability_Pct": round(gpa_pct, 1) if gpa_pct is not None else None,
        "ROIC_Pct": round(roic_pct, 1) if roic_pct is not None else None,
        "Capitale_Investito_Negativo_Forza": neg_ic_strength,
        "Spread_Valore_ROIC_vs_9Pct": round(roic_spread_pct, 1) if roic_spread_pct is not None else None,
        "Reinvestimento_CapEx_RD_su_OCF_Pct": round(reinv_total_pct, 1) if reinv_total_pct is not None else None,
        "RD_su_Ricavi_Pct": round(rd_to_rev_pct, 1) if rd_to_rev_pct is not None else None,
        # Cassa Reale, Scudi & Debito
        "FCF_Contabile": free_cf_0,
        "Stock_Based_Compensation": sbc_val if sbc_reported else None,
        "FCF_Reale_Netto_SBC": fcf_real,
        "FCF_Reale_Positivo": "Sì" if (fcf_real is not None and fcf_real > 0) else ("No" if fcf_real is not None else "N/D"),
        "Sloan_Accrual_Ratio_Pct": round(sloan_accrual_pct, 1) if sloan_accrual_pct is not None else None,
        "Conversione_Utile_Cassa": round(cash_conversion, 2) if cash_conversion is not None else None,
        "Cash_Runway_Anni": round(cash_runway_years, 1) if cash_runway_years is not None else None,
        "Copertura_Interessi": round(interest_coverage, 1) if interest_coverage is not None else None,
        "Diluizione_Azioni_YoY_Pct": round(dilution_yoy_pct, 1) if dilution_yoy_pct is not None else None,
        "Current_Ratio": round(current_ratio, 2) if current_ratio is not None else None,
        "Debito_Totale": debt_0,
        "Liquidita": cash_0,
        "Debito_Netto": net_debt,
        "Debito_su_Patrimonio": round(debt_to_equity, 2) if debt_to_equity is not None else None,
        # Valutazione & Crescita
        "PE_Trailing": round(pe_trailing, 1) if pe_trailing is not None else None,
        "PE_Forward": round(pe_forward, 1) if pe_forward is not None else None,
        "PE_Riferimento": round(pe_ref, 1) if pe_ref is not None else None,
        "PS_Prezzo_Ricavi": round(ps_ratio, 2) if ps_ratio is not None else None,
        "FCF_Yield_Reale_Pct": round(fcf_yield_real_pct, 2) if fcf_yield_real_pct is not None else None,
        "Distanza_Max_52Sett_Pct": round(pct_from_52w_high, 1) if pct_from_52w_high is not None else None,
        "Crescita_Ricavi_YoY_Pct": round(rev_growth_yoy_pct, 1) if rev_growth_yoy_pct is not None else None,
        "Stabilita_Ricavi_3_4Anni": rev_stability,
        "Margine_Lordo_Pct": round(gross_margin_pct, 1) if gross_margin_pct is not None else None,
        "Margine_Operativo_Pct": round(operating_margin_pct, 1) if operating_margin_pct is not None else None,
        "Margine_Netto_Pct": round(net_margin_pct, 1) if net_margin_pct is not None else None,
        "ROE_Pct": round(roe_pct, 1) if roe_pct is not None else None,
        # Flussi Grezzi & Output IA
        "Ricavi": rev_0,
        "Utile_Netto": ni_0,
        "OCF": ocf_0,
        "ICF": icf_0,
        "FCF_Finanziario": fcf_fin_0,
        "CapEx": capex_0,
        "Spese_RD": rd_0,
        "Semafori_Positivi": f"{pos_count}/5",
        "Semafori_5_Pilastri": semaphores_summary,
        "Campanelli_Allarme": " | ".join(red_flags) if red_flags else "Nessuno critico rilevato",
        "Spunti_Verifica_Notizie": " | ".join(dict.fromkeys(news_prompts)),
        "Note": " ".join(notes),
        # Oggetti ricchi solo per UI (esclusi dal CSV)
        "_semaphores": semaphores,
        "_red_flags": red_flags,
        "_history": history,
    }


# =============================================================================
# FETCH RESILIENTE YAHOO FINANCE (CACHE SOLO SUI SUCCESSI, RETRY SU HTTP 429)
# =============================================================================

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_yahoo_payload_cached(ticker_symbol: str) -> dict[str, Any]:
    """
    Scarica info e bilanci da Yahoo Finance sfruttando la sessione nativa (curl_cffi).
    Solleva eccezione in caso di errore 429 o rete così la cache NON salva mai errori temporanei.
    """
    rate_limit_cls = getattr(getattr(yf, "exceptions", None), "YFRateLimitError", None)
    last_error: Exception | None = None

    for attempt in range(3):
        try:
            tk = yf.Ticker(ticker_symbol)
            info = tk.info or {}
            inc = tk.income_stmt
            bal = tk.balance_sheet
            cf = tk.cashflow

            if inc is None or inc.empty or bal is None or bal.empty or cf is None or cf.empty:
                raise ValueError("Dati di bilancio annuali non disponibili su Yahoo Finance per questo ticker.")

            return {
                "info": dict(info),
                "income_stmt": inc.copy(),
                "balance_sheet": bal.copy(),
                "cashflow": cf.copy(),
            }
        except ValueError:
            raise
        except Exception as exc:
            last_error = exc
            msg = str(exc).lower()
            is_rate_limit = (
                (rate_limit_cls is not None and isinstance(exc, rate_limit_cls))
                or "429" in msg
                or "too many requests" in msg
                or "rate limit" in msg
            )
            if is_rate_limit and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            if is_rate_limit:
                raise RuntimeError(
                    "Limite temporaneo richieste Yahoo Finance (HTTP 429): attendi 1-2 minuti e riprova con meno titoli."
                ) from exc
            if attempt < 1:
                time.sleep(1.0)
                continue
            raise RuntimeError(f"Errore di connessione o dati non leggibili: {exc}") from exc

    raise RuntimeError(f"Impossibile scaricare i dati: {last_error}")


def analyze_ticker_safe(ticker_symbol: str) -> tuple[dict[str, Any] | None, str | None]:
    """Wrapper sicuro per singolo ticker: restituisce (record, None) oppure (None, messaggio_errore)."""
    try:
        payload = fetch_yahoo_payload_cached(ticker_symbol)
        inputs = extract_financial_inputs(ticker_symbol, payload)
        record = compute_fundamental_metrics(inputs)
        return record, None
    except ValueError as exc:
        return None, str(exc)
    except RuntimeError as exc:
        return None, str(exc)
    except Exception as exc:
        return None, f"Errore imprevisto durante l'analisi: {exc}"


# =============================================================================
# COSTRUZIONE CSV AI-READY E PROMPT PRONTO PER RICERCA NOTIZIE
# =============================================================================

CSV_COLUMNS = [
    "Ticker", "Azienda", "Settore", "Industria", "Paese", "Valuta", "Valuta_Borsa", "Prezzo",
    "Capitalizzazione", "Anno_Bilancio", "Completezza_Dati", "Data_Analisi",
    "Quadrante", "X_Fase_Capitale", "Y_Solidita", "Fase_Dickinson", "Sintesi_Semplice",
    "Modello_Altman_Usato", "Altman_Score", "Fascia_Altman",
    "Piotroski_F_Score", "Piotroski_Criteri_Valutati",
    "NovyMarx_Gross_Profitability_Pct", "ROIC_Pct", "Capitale_Investito_Negativo_Forza",
    "Spread_Valore_ROIC_vs_9Pct",
    "Reinvestimento_CapEx_RD_su_OCF_Pct", "RD_su_Ricavi_Pct",
    "FCF_Contabile", "Stock_Based_Compensation", "FCF_Reale_Netto_SBC", "FCF_Reale_Positivo",
    "Sloan_Accrual_Ratio_Pct", "Conversione_Utile_Cassa", "Cash_Runway_Anni",
    "Copertura_Interessi", "Diluizione_Azioni_YoY_Pct", "Current_Ratio",
    "Debito_Totale", "Liquidita", "Debito_Netto", "Debito_su_Patrimonio",
    "PE_Trailing", "PE_Forward", "PE_Riferimento", "PS_Prezzo_Ricavi", "FCF_Yield_Reale_Pct",
    "Distanza_Max_52Sett_Pct", "Crescita_Ricavi_YoY_Pct", "Stabilita_Ricavi_3_4Anni",
    "Margine_Lordo_Pct", "Margine_Operativo_Pct", "Margine_Netto_Pct", "ROE_Pct",
    "Ricavi", "Utile_Netto", "OCF", "ICF", "FCF_Finanziario", "CapEx", "Spese_RD",
    "Semafori_Positivi", "Semafori_5_Pilastri", "Campanelli_Allarme",
    "Spunti_Verifica_Notizie", "Note",
]

_CSV_FORMULA_PREFIXES = ("=", "+", "@", "\t", "\r")


def sanitize_csv_cell(val: Any) -> Any:
    """
    Sanitizza una cella CSV secondo OWASP CSV Injection (CWE-1236) e RFC 4180:
    - Mantiene intatti numeri puri e booleani.
    - Collassa newline interni nelle stringhe così ogni azienda occupa esattamente 1 riga.
    - Neutralizza prefissi formula pericolosi (=, +, @, tab, cr, oppure '-' non numerico).
    """
    if val is None:
        return ""
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val if math.isfinite(float(val)) else ""
    text = re.sub(r"[\r\n]+", " ", str(val)).strip()
    if not text:
        return ""
    if text.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    if text.startswith("-"):
        # Mantieni stringhe puramente numeriche negative (se presenti), neutralizza formule tipo '-cmd|...'
        try:
            float(text.replace(",", "."))
        except ValueError:
            return f"'{text}"
    return text


def build_ai_csv_bytes(records: list[dict[str, Any]]) -> bytes:
    """Genera il CSV completo RFC 4180 in UTF-8 con BOM compatibile con Excel italiano e qualsiasi IA."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=",", quotechar='"', quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for rec in records:
        writer.writerow([sanitize_csv_cell(rec.get(col)) for col in CSV_COLUMNS])
    return buffer.getvalue().encode("utf-8-sig")


def build_ai_news_prompt(records: list[dict[str, Any]]) -> str:
    """Prepara un prompt pronto da copiare e incollare insieme al CSV su un'IA esterna."""
    lines = [
        "Ti allego il file CSV con l'analisi fondamentale di bilancio (Mappa 2x2 Semina/Raccolta, Altman, Piotroski, Novy-Marx, ROIC, FCF reale al netto della SBC, debiti e segnali di rischio) delle seguenti aziende:",
    ]
    for r in records:
        lines.append(
            f"- {r['Azienda']} ({r['Ticker']}): {r['Quadrante']} | Solidità {r['Y_Solidita']}/100 | Fase: {r['Fase_Dickinson']}"
        )
    lines.extend(
        [
            "",
            "Per ciascuna azienda fai una ricerca aggiornata su notizie attendibili (comunicati ufficiali, trimestrali recenti, testate finanziarie primarie, atti regolatori) e rispondi in italiano semplice rispondendo a 4 punti:",
            "1. Le notizie recenti confermano la fase che emerge dai bilanci (es. nuovi stabilimenti/contratti se sta seminando, oppure rallentamenti/criticità se è in degrado)?",
            "2. Ci sono conferme o smentite sui 'Campanelli_Allarme' e sugli 'Spunti_Verifica_Notizie' indicati nel CSV?",
            "3. Quali sono i 2 principali catalizzatori positivi e i 2 principali rischi concreti nei prossimi 12-24 mesi?",
            "4. Indica chiaramente se le fonti trovate sono ufficiali/attendibili o solo indiscrezioni non confermate.",
        ]
    )
    return "\n".join(lines)


# =============================================================================
# GRAFICI PLOTLY (MAPPA 2x2 SEMINA/RACCOLTA, QUALITÀ VS PREZZO, STORICO 3-4 ANNI)
# =============================================================================

def build_semina_raccolta_chart(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()

    # Sfondi morbidi dei 4 quadranti
    fig.add_shape(type="rect", x0=-100, y0=50, x1=0, y1=100, fillcolor=QUADRANT_STYLES["Zona di Semina"]["bg"], line_width=0)
    fig.add_shape(type="rect", x0=0, y0=50, x1=100, y1=100, fillcolor=QUADRANT_STYLES["Zona di Raccolta"]["bg"], line_width=0)
    fig.add_shape(type="rect", x0=-100, y0=0, x1=0, y1=50, fillcolor=QUADRANT_STYLES["Degrado Brucia-Cassa"]["bg"], line_width=0)
    fig.add_shape(type="rect", x0=0, y0=0, x1=100, y1=50, fillcolor=QUADRANT_STYLES["Degrado Strutturale"]["bg"], line_width=0)

    fig.add_hline(y=50, line_dash="dash", line_color="#64748B", line_width=1.4)
    fig.add_vline(x=0, line_dash="dash", line_color="#64748B", line_width=1.4)

    # Etichette chiare ad alto contrasto
    fig.add_annotation(x=-50, y=94, text="<b>ZONA DI SEMINA</b><br>Solida · Reinveste per crescere", showarrow=False, font=dict(color="#15803D", size=12))
    fig.add_annotation(x=50, y=94, text="<b>ZONA DI RACCOLTA</b><br>Solida · Genera cassa libera", showarrow=False, font=dict(color="#1D4ED8", size=12))
    fig.add_annotation(x=-50, y=6, text="<b>DEGRADO BRUCIA-CASSA</b><br>Fragile · Spende più di quanto incassa", showarrow=False, font=dict(color="#B45309", size=12))
    fig.add_annotation(x=50, y=6, text="<b>DEGRADO STRUTTURALE</b><br>Fragile · Pochi investimenti o declino", showarrow=False, font=dict(color="#B91C1C", size=12))

    colors = [QUADRANT_STYLES[q]["color"] for q in df["Quadrante"]]
    hover_rows = []
    for _, r in df.iterrows():
        roic_txt = "Cap. inv. negativo (forza)" if r["Capitale_Investito_Negativo_Forza"] else fmt_num(r["ROIC_Pct"], 1, "%")
        hover_rows.append(
            f"<b>{html.escape(str(r['Azienda']))} ({html.escape(str(r['Ticker']))})</b><br>"
            f"Quadrante: {r['Quadrante']}<br>"
            f"Solidità Y: {fmt_num(r['Y_Solidita'], 1)}/100 · Fase X: {fmt_num(r['X_Fase_Capitale'], 1)}<br>"
            f"Altman: {fmt_num(r['Altman_Score'], 2)} ({r['Fascia_Altman']}) · Piotroski: {r['Piotroski_F_Score']}<br>"
            f"ROIC: {roic_txt} · Novy-Marx GPA: {fmt_num(r['NovyMarx_Gross_Profitability_Pct'], 1, '%')}<br>"
            f"FCF Reale (netto SBC): {r['FCF_Reale_Positivo']} · Bilancio: {r['Anno_Bilancio']}"
        )

    fig.add_trace(
        go.Scatter(
            x=df["X_Fase_Capitale"],
            y=df["Y_Solidita"],
            mode="markers+text",
            text=df["Ticker"],
            textposition="top center",
            textfont=dict(size=12, color="#0F172A", family="Plus Jakarta Sans, sans-serif"),
            marker=dict(size=15, color=colors, line=dict(width=2.5, color="#FFFFFF")),
            hovertext=hover_rows,
            hovertemplate="%{hovertext}<extra></extra>",
        )
    )

    fig.update_layout(
        xaxis=dict(
            title="← Reinvestimento / Espansione (CapEx + R&D)   |   Cassa Libera / Maturità →",
            range=[-100, 100],
            zeroline=False,
            gridcolor="#F1F5F9",
            tickfont=dict(color="#475569"),
        ),
        yaxis=dict(
            title="Solidità Finanziaria Moderna (0 - 100)",
            range=[0, 100],
            zeroline=False,
            gridcolor="#F1F5F9",
            tickfont=dict(color="#475569"),
        ),
        height=560,
        margin=dict(l=40, r=24, t=24, b=48),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Plus Jakarta Sans, sans-serif", color="#0F172A"),
    )
    return fig


def build_quality_vs_price_chart(df_priced: pd.DataFrame) -> go.Figure:
    fig = go.Figure()

    fig.add_shape(type="rect", x0=0, y0=50, x1=PE_THRESHOLD, y1=100, fillcolor="rgba(21, 128, 61, 0.08)", line_width=0)
    fig.add_shape(type="rect", x0=PE_THRESHOLD, y0=50, x1=PE_PLOT_MAX, y1=100, fillcolor="rgba(29, 78, 216, 0.07)", line_width=0)
    fig.add_shape(type="rect", x0=0, y0=0, x1=PE_THRESHOLD, y1=50, fillcolor="rgba(180, 83, 9, 0.09)", line_width=0)
    fig.add_shape(type="rect", x0=PE_THRESHOLD, y0=0, x1=PE_PLOT_MAX, y1=50, fillcolor="rgba(185, 28, 28, 0.09)", line_width=0)

    fig.add_hline(y=50, line_dash="dash", line_color="#64748B", line_width=1.4)
    fig.add_vline(x=PE_THRESHOLD, line_dash="dash", line_color="#64748B", line_width=1.4)

    fig.add_annotation(x=12.5, y=94, text="<b>ALTA QUALITÀ · PREZZO CONTENUTO</b><br>Area più interessante", showarrow=False, font=dict(color="#15803D", size=11))
    fig.add_annotation(x=52.5, y=94, text="<b>ALTA QUALITÀ · PREZZO ELEVATO</b><br>Ottima azienda, ma già cara", showarrow=False, font=dict(color="#1D4ED8", size=11))
    fig.add_annotation(x=12.5, y=6, text="<b>FRAGILE · PREZZO BASSO</b><br>Possibile trappola di valore", showarrow=False, font=dict(color="#B45309", size=11))
    fig.add_annotation(x=52.5, y=6, text="<b>FRAGILE · PREZZO ELEVATO</b><br>Rischio doppio", showarrow=False, font=dict(color="#B91C1C", size=11))

    x_vals = [min(float(v), PE_PLOT_MAX - 2.0) for v in df_priced["PE_Riferimento"]]
    colors = [QUADRANT_STYLES[q]["color"] for q in df_priced["Quadrante"]]
    hover_rows = []
    for _, r in df_priced.iterrows():
        capped_note = " (fuori scala >80x)" if float(r["PE_Riferimento"]) > PE_PLOT_MAX else ""
        hover_rows.append(
            f"<b>{html.escape(str(r['Azienda']))} ({html.escape(str(r['Ticker']))})</b><br>"
            f"P/E Riferimento: {fmt_num(r['PE_Riferimento'], 1)}x{capped_note}<br>"
            f"Solidità Y: {fmt_num(r['Y_Solidita'], 1)}/100<br>"
            f"FCF Yield Reale: {fmt_num(r['FCF_Yield_Reale_Pct'], 2, '%')}<br>"
            f"Distanza Max 52 sett.: {fmt_num(r['Distanza_Max_52Sett_Pct'], 1, '%')} · Semafori: {r['Semafori_Positivi']}"
        )

    fig.add_trace(
        go.Scatter(
            x=x_vals,
            y=df_priced["Y_Solidita"],
            mode="markers+text",
            text=df_priced["Ticker"],
            textposition="top center",
            textfont=dict(size=12, color="#0F172A"),
            marker=dict(size=15, color=colors, line=dict(width=2.5, color="#FFFFFF")),
            hovertext=hover_rows,
            hovertemplate="%{hovertext}<extra></extra>",
        )
    )

    fig.update_layout(
        xaxis=dict(
            title="← Costa meno (P/E basso)   |   Costa di più (P/E alto, soglia orientativa 25x) →",
            range=[0, PE_PLOT_MAX],
            zeroline=False,
            gridcolor="#F1F5F9",
            tickfont=dict(color="#475569"),
        ),
        yaxis=dict(
            title="Solidità Finanziaria Moderna (0 - 100)",
            range=[0, 100],
            zeroline=False,
            gridcolor="#F1F5F9",
            tickfont=dict(color="#475569"),
        ),
        height=500,
        margin=dict(l=40, r=24, t=24, b=48),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Plus Jakarta Sans, sans-serif", color="#0F172A"),
    )
    return fig


def build_historical_chart(history: list[dict[str, Any]], currency: str) -> go.Figure | None:
    if not history:
        return None
    all_vals = [
        abs(float(r[k]))
        for r in history
        for k in ("Ricavi", "Utile_Netto", "Free_Cash_Flow")
        if is_valid_number(r.get(k))
    ]
    if not all_vals:
        return None

    max_val = max(all_vals)
    if max_val >= 1e9:
        divisor, unit = 1e9, f"Mld {currency}".strip()
    elif max_val >= 1e6:
        divisor, unit = 1e6, f"Mln {currency}".strip()
    else:
        divisor, unit = 1.0, currency

    years = [r["Anno"] for r in history]
    rev_vals = [round(r["Ricavi"] / divisor, 2) if is_valid_number(r.get("Ricavi")) else None for r in history]
    ni_vals = [round(r["Utile_Netto"] / divisor, 2) if is_valid_number(r.get("Utile_Netto")) else None for r in history]
    fcf_vals = [round(r["Free_Cash_Flow"] / divisor, 2) if is_valid_number(r.get("Free_Cash_Flow")) else None for r in history]

    fig = go.Figure()
    fig.add_trace(go.Bar(name="Ricavi (Vendite)", x=years, y=rev_vals, marker_color="#334155"))
    fig.add_trace(go.Bar(name="Utile Netto", x=years, y=ni_vals, marker_color="#1D4ED8"))
    fig.add_trace(go.Bar(name="Cassa Libera (FCF)", x=years, y=fcf_vals, marker_color="#15803D"))

    fig.update_layout(
        barmode="group",
        yaxis=dict(title=f"Importo ({unit})", gridcolor="#F1F5F9", zeroline=True, zerolinecolor="#94A3B8"),
        xaxis=dict(title="Anno di bilancio"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        height=340,
        margin=dict(l=40, r=16, t=42, b=36),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Plus Jakarta Sans, sans-serif", color="#0F172A"),
    )
    return fig


def build_plain_language_glossary_rows(r: dict[str, Any]) -> pd.DataFrame:
    """Costruisce la tabella 'Cosa significa ogni dato' in italiano semplice per la scheda singola."""
    cur = r["Valuta"]
    roic_val = "Cap. inv. negativo (forza)" if r["Capitale_Investito_Negativo_Forza"] else fmt_num(r["ROIC_Pct"], 1, "%")
    roic_judge = (
        "Ottimo"
        if r["Capitale_Investito_Negativo_Forza"] or (is_valid_number(r["ROIC_Pct"]) and r["ROIC_Pct"] >= 12)
        else ("Buono" if is_valid_number(r["ROIC_Pct"]) and r["ROIC_Pct"] >= 9 else ("Attenzione" if is_valid_number(r["ROIC_Pct"]) else "N/D"))
    )

    gpa = r["NovyMarx_Gross_Profitability_Pct"]
    gpa_judge = "Ottimo" if (is_valid_number(gpa) and gpa >= 33) else ("Buono" if (is_valid_number(gpa) and gpa >= 18) else ("Basso" if is_valid_number(gpa) else "N/D"))

    cr = r["Current_Ratio"]
    cr_judge = "Solido" if (is_valid_number(cr) and cr >= 1.5) else ("Nella media" if (is_valid_number(cr) and cr >= 1.0) else ("Attenzione" if is_valid_number(cr) else "N/D"))

    sloan = r["Sloan_Accrual_Ratio_Pct"]
    if not is_valid_number(sloan):
        sloan_judge = "N/D"
    elif is_valid_number(r.get("OCF")) and r["OCF"] <= 0:
        sloan_judge = "Cassa operativa negativa"
    elif sloan <= 3:
        sloan_judge = "Ottimo"
    elif sloan <= 8:
        sloan_judge = "Nella media"
    else:
        sloan_judge = "Attenzione"

    dil = r["Diluizione_Azioni_YoY_Pct"]
    dil_judge = "Ottimo" if (is_valid_number(dil) and dil <= 0.5) else ("Da monitorare" if (is_valid_number(dil) and dil <= 4.0) else ("Attenzione" if is_valid_number(dil) else "N/D"))

    icov = r["Copertura_Interessi"]
    icov_val = "Negativa (EBIT < 0)" if (is_valid_number(icov) and icov < 0) else fmt_num(icov, 1, "x")
    icov_judge = "Ottimo" if (is_valid_number(icov) and icov >= 5) else ("Nella media" if (is_valid_number(icov) and icov >= 2.5) else ("Attenzione" if is_valid_number(icov) else "N/D"))

    pe = r["PE_Riferimento"]
    pe_judge = "Contenuto" if (is_valid_number(pe) and pe <= 18) else ("Nella media" if (is_valid_number(pe) and pe <= 28) else ("Elevato" if is_valid_number(pe) else "N/D"))

    fcf_y = r["FCF_Yield_Reale_Pct"]
    fcf_y_judge = "Buono" if (is_valid_number(fcf_y) and fcf_y >= 4) else ("Basso" if (is_valid_number(fcf_y) and fcf_y > 0) else ("Negativo" if is_valid_number(fcf_y) else "N/D"))

    runway = r["Cash_Runway_Anni"]
    runway_val = "Autosufficiente" if (is_valid_number(r["FCF_Contabile"]) and r["FCF_Contabile"] >= 0) else (f"{fmt_num(runway, 1)} anni" if is_valid_number(runway) else "N/D")
    runway_judge = "Ottimo" if (is_valid_number(r["FCF_Contabile"]) and r["FCF_Contabile"] >= 0) else ("Attenzione" if (is_valid_number(runway) and runway < 2) else ("Discreta" if is_valid_number(runway) else "N/D"))

    pio_judge = (
        "N/D"
        if not r["Piotroski_Criteri_Valutati"]
        else ("Ottimo" if (r["Piotroski_Punti"] / r["Piotroski_Criteri_Valutati"]) >= 0.75 else "Nella media / Debole")
    )
    net_debt_judge = (
        "N/D"
        if not is_valid_number(r["Debito_Netto"])
        else ("Cassa netta positiva" if r["Debito_Netto"] <= 0 else "Debito presente")
    )
    op_m_judge = (
        "N/D"
        if not is_valid_number(r["Margine_Operativo_Pct"])
        else ("Alto" if r["Margine_Operativo_Pct"] >= 18 else "Moderato / Basso")
    )
    roe = r["ROE_Pct"]
    roe_judge = (
        "N/D"
        if not is_valid_number(roe)
        else ("Ottimo" if roe >= 15 else ("Buono" if roe >= 10 else "Basso / Negativo"))
    )
    fcf_real_judge = (
        "Positiva"
        if r["FCF_Reale_Positivo"] == "Sì"
        else ("Negativa" if r["FCF_Reale_Positivo"] == "No" else "N/D")
    )
    rev_g_judge = (
        "N/D"
        if not is_valid_number(r["Crescita_Ricavi_YoY_Pct"])
        else ("In crescita" if r["Crescita_Ricavi_YoY_Pct"] > 5 else "Stabile / In calo")
    )
    reinv_judge = (
        "N/D"
        if not is_valid_number(r["Reinvestimento_CapEx_RD_su_OCF_Pct"])
        else ("Forte semina" if r["Reinvestimento_CapEx_RD_su_OCF_Pct"] > 50 else "Contenuto")
    )
    dist_52w_judge = (
        "N/D"
        if not is_valid_number(r["Distanza_Max_52Sett_Pct"])
        else ("Vicino ai massimi" if r["Distanza_Max_52Sett_Pct"] > -10 else "Sotto i massimi")
    )

    rows = [
        # Solidità e Debito
        ("Solidità", f"Rischio Crisi ({r['Modello_Altman_Usato']})", fmt_num(r["Altman_Score"], 2), r["Fascia_Altman"],
         "Misura la distanza da una crisi finanziaria combinando liquidità, riserve, redditività e debiti."),
        ("Solidità", "Pagella Miglioramento (Piotroski F-Score)", r["Piotroski_F_Score"], pio_judge,
         "Controlla fino a 9 segnali oggettivi per capire se conti, debiti ed efficienza stanno migliorando rispetto all'anno scorso."),
        ("Solidità", "Liquidità a breve (Current Ratio)", fmt_num(cr, 2, "x"), cr_judge,
         "Indica quanti euro di risorse pronte ha l'azienda per ogni euro di debito in scadenza nei prossimi 12 mesi (sopra 1,5x è rassicurante)."),
        ("Solidità", "Copertura Interessi (EBIT / Interessi)", icov_val, icov_judge,
         "Quante volte gli utili operativi coprono gli interessi sui debiti: più è alto, più le rate sono sostenibili senza stress."),
        ("Solidità", "Debito Netto (Debiti - Cassa)", fmt_money(r["Debito_Netto"], cur), net_debt_judge,
         "Se è negativo significa che l'azienda ha più soldi in banca che debiti; se è positivo indica il debito residuo da ripagare."),
        ("Solidità", "Autonomia di Cassa (Cash Runway)", runway_val, runway_judge,
         "Per le aziende che bruciano cassa, stima quanti anni di benzina restano in banca prima di dover chiedere nuovi soldi."),
        # Redditività & Creazione Valore
        ("Qualità Business", "Redditività Lorda sugli Asset (Novy-Marx GPA)", fmt_num(gpa, 1, "%"), gpa_judge,
         "Quanta ricchezza lorda genera ogni 100 € di risorse aziendali prima di tasse e R&D: misura la forza economica pura del business."),
        ("Qualità Business", "Rendimento Capitale Investito (ROIC)", roic_val, roic_judge,
         "Quanto rende ogni 100 € investiti nell'azienda: sopra il 9-10% crea vera ricchezza, sotto tende a sprecare capitale."),
        ("Qualità Business", "Rendimento Patrimonio (ROE)", fmt_num(roe, 1, "%"), roe_judge,
         "Quanto guadagna l'azienda rispetto al patrimonio netto degli azionisti (metrica chiave soprattutto per banche e assicurazioni)."),
        ("Qualità Business", "Margine Operativo / Margine Netto", f"{fmt_num(r['Margine_Operativo_Pct'], 1, '%')} / {fmt_num(r['Margine_Netto_Pct'], 1, '%')}", op_m_judge,
         "Su 100 € di vendite, mostra quanti euro restano in tasca prima e dopo tasse e interessi."),
        # Cassa, Crescita & Qualità Utili
        ("Cassa e Crescita", "Cassa Libera Reale (FCF al netto SBC)", fmt_money(r["FCF_Reale_Netto_SBC"], cur), fcf_real_judge,
         "I soldi che restano davvero liberi dopo investimenti e dopo aver tolto i compensi in azioni ai dipendenti (SBC)."),
        ("Cassa e Crescita", "Qualità degli Utili (Sloan Accrual Ratio)", fmt_num(sloan, 1, "%"), sloan_judge,
         "Confronta utili contabili e cassa incassata: se è basso o negativo con cassa positiva gli utili sono reali, se supera l'8% sono troppo 'sulla carta'."),
        ("Cassa e Crescita", "Crescita Vendite (Ricavi YoY) e Trend 3-4a", f"{fmt_num(r['Crescita_Ricavi_YoY_Pct'], 1, '%')} ({r['Stabilita_Ricavi_3_4Anni']})", rev_g_judge,
         "Indica se i clienti stanno comprando sempre di più rispetto all'anno scorso e se il trend degli ultimi anni è regolare."),
        ("Cassa e Crescita", "Reinvestimento Totale (CapEx + R&D / OCF)", fmt_num(r["Reinvestimento_CapEx_RD_su_OCF_Pct"], 1, "%"), reinv_judge,
         "Quanta parte della cassa operativa viene spesa in nuovi impianti e ricerca per far crescere l'azienda in futuro."),
        # Valutazione & Azionisti
        ("Prezzo e Azionisti", "Prezzo rispetto agli Utili (P/E)", fmt_num(pe, 1, "x"), pe_judge,
         "Quanti anni di utili stai pagando oggi per comprare l'azione: più è basso, meno stai pagando cara l'azienda."),
        ("Prezzo e Azionisti", "Rendimento di Cassa Reale (FCF Yield)", fmt_num(fcf_y, 2, "%"), fcf_y_judge,
         "Percentuale di cassa libera reale prodotta rispetto al prezzo di borsa di oggi (utile per confrontarla con un titolo di Stato)."),
        ("Prezzo e Azionisti", "Distanza dal Massimo 52 Settimane", fmt_num(r["Distanza_Max_52Sett_Pct"], 1, "%"), dist_52w_judge,
         "Mostra quanto costa oggi il titolo rispetto al suo prezzo più alto dell'ultimo anno."),
        ("Prezzo e Azionisti", "Variazione Numero Azioni (Diluizione YoY)", fmt_num(dil, 1, "%"), dil_judge,
         "Se è negativo l'azienda ricompra azioni aumentando la tua quota; se è molto positivo sta emettendo nuove azioni diluendoti."),
    ]
    return pd.DataFrame(rows, columns=["Pilastro", "Indicatore", "Valore", "Giudizio", "Cosa valuta e cosa significa"])


# =============================================================================
# INTERFACCIA STREAMLIT (ESEGUITA SOLO COME APP WEB)
# =============================================================================

def inject_clean_styles() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {
            font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
            color: #0F172A;
        }
        [data-testid="stMetricValue"], table, td, th {
            font-variant-numeric: tabular-nums;
        }
        .main-subtitle {
            color: #475569;
            font-size: 0.98rem;
            line-height: 1.55;
            margin-top: -0.4rem;
            margin-bottom: 1.2rem;
        }
        .quad-guide-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 12px;
            margin: 12px 0 18px 0;
        }
        .quad-guide-box {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 14px 16px;
        }
        .quad-guide-title {
            font-weight: 700;
            font-size: 0.92rem;
            margin-bottom: 4px;
        }
        .quad-guide-desc {
            color: #475569;
            font-size: 0.85rem;
            line-height: 1.45;
        }
        .summary-banner {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 16px 18px;
            margin-bottom: 14px;
            line-height: 1.6;
            font-size: 0.96rem;
        }
        .semaphore-row {
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            gap: 16px;
            padding: 10px 0;
            border-bottom: 1px solid #E2E8F0;
            flex-wrap: wrap;
        }
        .semaphore-name {
            font-weight: 600;
            color: #0F172A;
            min-width: 220px;
        }
        .semaphore-status {
            font-family: 'IBM Plex Mono', monospace;
            font-weight: 500;
            font-size: 0.85rem;
            min-width: 110px;
        }
        .semaphore-reason {
            color: #334155;
            font-size: 0.9rem;
            flex: 1;
            min-width: 240px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_app() -> None:
    st.set_page_config(
        page_title="Mappa Finanziaria 2×2",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_clean_styles()

    if "analysis_results" not in st.session_state:
        st.session_state.analysis_results = None
    if "analysis_errors" not in st.session_state:
        st.session_state.analysis_errors = []
    if "analysis_timestamp" not in st.session_state:
        st.session_state.analysis_timestamp = None

    st.title("Mappa Finanziaria 2×2")
    st.markdown(
        '<p class="main-subtitle">'
        "Strumento personale di analisi fondamentale basato su modelli accademici peer-reviewed "
        "(Altman adattivo, Piotroski, Novy-Marx, Dickinson, ROIC e FCF reale al netto della SBC), "
        "spiegato in parole semplici per chi non è esperto."
        "</p>",
        unsafe_allow_html=True,
    )

    # --- BARRA LATERALE ---
    with st.sidebar:
        st.header("Seleziona le aziende")
        tickers_input = st.text_area(
            "Inserisci i ticker separati da virgola o a capo:",
            value=DEFAULT_TICKERS,
            height=110,
            help="Per le aziende quotate a Milano aggiungi .MI alla fine (es. ENI.MI, RACE.MI, ISP.MI).",
        )
        analyze_clicked = st.button(
            "Analizza e Disegna Mappa",
            type="primary",
            use_container_width=True,
        )
        st.caption(
            "Suggerimento: analizza 4–8 titoli alla volta per evitare limiti temporanei di Yahoo Finance. "
            "Per i titoli italiani aggiungi `.MI` (es. `ENI.MI`, `RACE.MI`)."
        )
        st.divider()
        if st.button("Svuota cache dati (1 ora)", use_container_width=True):
            fetch_yahoo_payload_cached.clear()
            st.toast("Cache svuotata: al prossimo click i bilanci saranno riscaricati da Yahoo Finance.")
        st.caption(
            "Strumento personale di studio: non è un broker e non costituisce consulenza finanziaria."
        )

    # --- ESECUZIONE SOLO AL CLICK ---
    if analyze_clicked:
        tickers_list = parse_tickers(tickers_input)
        if not tickers_list:
            st.warning("Inserisci almeno un ticker valido nella barra laterale prima di avviare l'analisi.")
        else:
            if len(tickers_list) > MAX_RECOMMENDED_BATCH:
                st.info(
                    f"Hai inserito {len(tickers_list)} titoli: Yahoo Finance potrebbe rallentare o limitare "
                    "temporaneamente le richieste. L'app procederà con pause di sicurezza tra un titolo e l'altro."
                )

            results: list[dict[str, Any]] = []
            errors: list[tuple[str, str]] = []
            progress_bar = st.progress(0, text="Preparazione analisi...")

            for idx, sym in enumerate(tickers_list):
                progress_bar.progress(
                    idx / len(tickers_list),
                    text=f"Scaricamento bilanci e calcolo modelli per {sym} ({idx + 1}/{len(tickers_list)})...",
                )
                rec, err = analyze_ticker_safe(sym)
                if err:
                    errors.append((sym, err))
                elif rec is not None:
                    results.append(rec)
                # Leggero pacing solo su liste più grandi per ridurre il rischio HTTP 429
                if len(tickers_list) > 5 and idx < len(tickers_list) - 1:
                    time.sleep(0.25)

            progress_bar.empty()
            st.session_state.analysis_results = results
            st.session_state.analysis_errors = errors
            st.session_state.analysis_timestamp = datetime.datetime.now().strftime("%d/%m/%Y alle %H:%M")

    # --- STATO INIZIALE (ZERO-STATE, ZERO CHIAMATE ALL'AVVIO) ---
    if st.session_state.analysis_results is None:
        st.info(
            "I ticker della guida sono già pronti nella barra laterale. "
            "Premi **Analizza e Disegna Mappa** per scaricare i bilanci da Yahoo Finance e iniziare."
        )
        st.markdown(
            """
            <div class="quad-guide-grid">
                <div class="quad-guide-box">
                    <div class="quad-guide-title" style="color:#15803D;">Zona di Semina (Alto a Sinistra)</div>
                    <div class="quad-guide-desc">Azienda finanziariamente solida che reinveste molto in impianti o ricerca per crescere nei prossimi anni.</div>
                </div>
                <div class="quad-guide-box">
                    <div class="quad-guide-title" style="color:#1D4ED8;">Zona di Raccolta (Alto a Destra)</div>
                    <div class="quad-guide-desc">Azienda solida e matura che incassa abbondante cassa libera reale dagli investimenti già fatti.</div>
                </div>
                <div class="quad-guide-box">
                    <div class="quad-guide-title" style="color:#B45309;">Degrado Brucia-Cassa (Basso a Sinistra)</div>
                    <div class="quad-guide-desc">Spende molto per espandersi ma ha ancora basi deboli o consuma cassa: verificare l'autonomia residua.</div>
                </div>
                <div class="quad-guide-box">
                    <div class="quad-guide-title" style="color:#B91C1C;">Degrado Strutturale (Basso a Destra)</div>
                    <div class="quad-guide-desc">Fragilità finanziaria accompagnata da scarsi investimenti o declino dell'attività.</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    # --- AVVISI PER EVENTUALI TICKER NON CARICATI ---
    if st.session_state.analysis_errors:
        for sym, msg in st.session_state.analysis_errors:
            st.warning(f"**{sym}** — {msg}")

    results = st.session_state.analysis_results
    if not results:
        st.error("Nessun titolo analizzato con successo. Controlla i ticker inseriti o riprova tra qualche minuto.")
        return

    df_res = pd.DataFrame(results)

    # --- RIEPILOGO NUMERICO 4 QUADRANTI ---
    q_counts = df_res["Quadrante"].value_counts().to_dict()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Zona di Semina", q_counts.get("Zona di Semina", 0))
    c2.metric("Zona di Raccolta", q_counts.get("Zona di Raccolta", 0))
    c3.metric("Degrado Brucia-Cassa", q_counts.get("Degrado Brucia-Cassa", 0))
    c4.metric("Degrado Strutturale", q_counts.get("Degrado Strutturale", 0))

    # --- 3 SCHEDE PRINCIPALI ---
    tab1, tab2, tab3 = st.tabs(
        [
            "1. Mappa Semina e Raccolta (2×2)",
            "2. Mappa Qualità vs Prezzo (2×2)",
            "3. Scheda Azienda in 1 Minuto",
        ]
    )

    with tab1:
        st.plotly_chart(build_semina_raccolta_chart(df_res), use_container_width=True)
        st.caption(
            f"Analisi aggiornata il {st.session_state.analysis_timestamp}. "
            "Passa il mouse o tocca un punto per leggere i 4 pilastri scientifici."
        )

    with tab2:
        st.markdown(
            "Una buona azienda può comunque essere un cattivo investimento se la paghi troppo cara. "
            "Questa mappa incrocia la **Solidità Finanziaria** con il **Prezzo rispetto agli utili (P/E)**."
        )
        pe_numeric = pd.to_numeric(df_res["PE_Riferimento"], errors="coerce")
        df_priced = df_res[pe_numeric.notna() & (pe_numeric > 0)].copy()
        df_unpriced = df_res[pe_numeric.isna() | (pe_numeric <= 0)].copy()

        if not df_priced.empty:
            st.plotly_chart(build_quality_vs_price_chart(df_priced), use_container_width=True)
        else:
            st.info("Nessuno dei titoli analizzati ha un rapporto P/E positivo disponibile al momento.")

        if not df_unpriced.empty:
            st.markdown("**Aziende senza utili positivi (non inserite nella mappa P/E per non falsare la scala):**")
            unpriced_cols = [
                "Ticker", "Azienda", "Quadrante", "Y_Solidita", "PS_Prezzo_Ricavi",
                "Cash_Runway_Anni", "Crescita_Ricavi_YoY_Pct",
            ]
            st.dataframe(
                df_unpriced[unpriced_cols],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Y_Solidita": st.column_config.NumberColumn("Solidità (0-100)", format="%.1f"),
                    "PS_Prezzo_Ricavi": st.column_config.NumberColumn("Prezzo / Ricavi (P/S)", format="%.2fx"),
                    "Cash_Runway_Anni": st.column_config.NumberColumn("Autonomia Cassa (anni)", format="%.1f"),
                    "Crescita_Ricavi_YoY_Pct": st.column_config.NumberColumn("Crescita Ricavi %", format="%.1f%%"),
                },
            )

    with tab3:
        options = [f"{r['Ticker']} — {r['Azienda']}" for r in results]
        selected_label = st.selectbox("Scegli l'azienda da capire in 1 minuto:", options=options)
        selected_idx = options.index(selected_label)
        rec = results[selected_idx]

        st.markdown(f'<div class="summary-banner">{html.escape(rec["Sintesi_Semplice"])}</div>', unsafe_allow_html=True)

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Quadrante", rec["Quadrante"])
        m2.metric("Solidità Moderna", f"{fmt_num(rec['Y_Solidita'], 0)}/100")
        m3.metric("Semafori Positivi", rec["Semafori_Positivi"])
        m4.metric("Prezzo", f"{rec.get('Valuta_Borsa') or rec['Valuta']} {fmt_num(rec['Prezzo'], 2)}".strip() if rec["Prezzo"] is not None else "N/D")

        st.markdown("#### Check-list dei 5 Semafori")
        status_colors = {"Positivo": "#15803D", "Da monitorare": "#B45309", "Allarme": "#B91C1C"}
        sem_html_rows = []
        for s in rec["_semaphores"]:
            col = status_colors.get(s["Esito"], "#334155")
            sem_html_rows.append(
                f'<div class="semaphore-row">'
                f'<span class="semaphore-name">{html.escape(s["Pilastro"])}</span>'
                f'<span class="semaphore-status" style="color:{col};">{html.escape(s["Esito"].upper())}</span>'
                f'<span class="semaphore-reason">{html.escape(s["Spiegazione"])}</span>'
                f"</div>"
            )
        st.markdown("".join(sem_html_rows), unsafe_allow_html=True)

        if rec["_red_flags"]:
            st.warning("**Campanelli d'allarme rilevati nei bilanci:**\n" + "\n".join(f"- {rf}" for rf in rec["_red_flags"]))
        else:
            st.success("Nessun campanello d'allarme critico rilevato automaticamente dai bilanci.")

        if rec["Note"]:
            st.info(rec["Note"])

        st.markdown("#### Andamento Storico 3–4 Anni (Ricavi, Utile Netto e Cassa Libera)")
        hist_fig = build_historical_chart(rec["_history"], rec["Valuta"])
        if hist_fig is not None:
            st.plotly_chart(hist_fig, use_container_width=True)
            st.caption(f"Tendenza vendite rilevata: **{rec['Stabilita_Ricavi_3_4Anni']}**.")
        else:
            st.caption("Serie storica pluriennale non disponibile su Yahoo Finance per questa azienda.")

        st.markdown("#### Cosa significa ogni dato (spiegazione in 1 frase)")
        glossary_df = build_plain_language_glossary_rows(rec)
        st.dataframe(glossary_df, use_container_width=True, hide_index=True)

    # --- TABELLA RIEPILOGATIVA + EXPORT CSV AI-READY ---
    st.divider()
    header_col, btn_col = st.columns([3, 1.2])
    with header_col:
        st.subheader("Tabella Riepilogativa ed Esportazione per IA")
    with btn_col:
        csv_bytes = build_ai_csv_bytes(results)
        filename = f"mappa_finanziaria_ai_{datetime.date.today().strftime('%Y%m%d')}.csv"
        st.download_button(
            label="Scarica CSV completo per IA",
            data=csv_bytes,
            file_name=filename,
            mime="text/csv",
            type="primary",
            use_container_width=True,
        )

    display_cols = [
        "Ticker", "Azienda", "Quadrante", "Y_Solidita", "Semafori_Positivi",
        "Altman_Score", "Piotroski_F_Score", "NovyMarx_Gross_Profitability_Pct",
        "ROIC_Pct", "PE_Riferimento", "FCF_Reale_Positivo", "Fase_Dickinson",
        "Completezza_Dati", "Note",
    ]
    st.dataframe(
        df_res[display_cols],
        use_container_width=True,
        hide_index=True,
        column_config={
            "Y_Solidita": st.column_config.NumberColumn("Solidità (0-100)", format="%.1f"),
            "Altman_Score": st.column_config.NumberColumn("Altman Z/Z''", format="%.2f"),
            "NovyMarx_Gross_Profitability_Pct": st.column_config.NumberColumn("Novy-Marx GPA %", format="%.1f%%"),
            "ROIC_Pct": st.column_config.NumberColumn("ROIC %", format="%.1f%%"),
            "PE_Riferimento": st.column_config.NumberColumn("P/E", format="%.1fx"),
            "FCF_Reale_Positivo": st.column_config.TextColumn("FCF Reale > 0"),
        },
    )

    with st.expander("Prompt pronto da copiare per verificare le notizie con un'IA"):
        st.markdown(
            "Scarica il CSV con il pulsante qui sopra, allegalo alla tua IA di fiducia e incolla questo testo:"
        )
        st.code(build_ai_news_prompt(results), language="text")

    with st.expander("Fonti scientifiche e limiti del modello"):
        st.markdown(
            """
            Questo strumento applica esclusivamente modelli con consenso accademico e istituzionale consolidato:
            - **Altman Z-Score (1968, *Journal of Finance*) & Z''-Score (1995):** adattato automaticamente tra aziende manifatturiere e non manifatturiere; escluso su banche e assicurazioni.
            - **Piotroski F-Score (2000, *Journal of Accounting Research*):** 9 segnali oggettivi di miglioramento anno su anno, con tracciamento trasparente dei criteri realmente valutabili.
            - **Novy-Marx Gross Profitability (2013, *Journal of Financial Economics*) & Fama-French / AQR Quality:** redditività lorda sugli asset come segnale pulito per l'economia moderna basata su software e intangibili.
            - **Ciclo di Cassa di Victoria Dickinson (2011, *The Accounting Review*):** classificazione della fase di vita tramite i segni reali dei flussi di cassa.
            - **Damodaran (NYU Stern) & Mauboussin (Counterpoint Global):** ROIC con aliquota effettiva e gestione del capitale investito negativo, inclusione della R&D nel reinvestimento e **Free Cash Flow Reale al netto della Stock-Based Compensation (SBC)**.
            - **Sloan Accrual Ratio (1996, *The Accounting Review*):** controllo anti-illusione contabile tra utili dichiarati e cassa reale.

            **Limiti onesti:** i bilanci fotografano il passato e non conoscono eventi appena accaduti, cause legali, nuovi concorrenti o cambi di management. Usa sempre il CSV esportato per verificare le notizie attuali prima di qualsiasi scelta.
            """
        )


if __name__ == "__main__":
    render_app()
