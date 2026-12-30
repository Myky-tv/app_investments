# Mappa Finanziaria 2×2 (`app_investments`)

App personale di **analisi fondamentale aziendale** pensata per chi **non è esperto di finanza**, progettata per girare **gratuitamente (0 €)** e in **modalità privata** su Streamlit Community Cloud direttamente dal tuo repository GitHub privato `app_investments`.

L'app scarica i bilanci pubblici da Yahoo Finance **solo quando premi il pulsante di analisi**, applica esclusivamente modelli accademici peer-reviewed e standard istituzionali, traduce ogni numero in italiano semplice e genera un **CSV pronto da allegare a un'IA** per verificare se le notizie recenti confermano ciò che emerge dai bilanci.

> **Avvertenza:** questo progetto è uno strumento personale di studio e analisi. Non è un broker (non compra né vende titoli), non si collega ad alcun conto bancario e non costituisce consulenza finanziaria.

---

## Struttura del Repository

Il repository contiene solo l'essenziale:

* **`app.py`** — l'applicazione completa: motore matematico puro, download resiliente da Yahoo Finance, 2 mappe interattive Plotly, scheda azienda in 1 minuto, esportazione CSV AI-ready e prompt di verifica notizie.
* **`requirements.txt`** — le librerie Python installate automaticamente da Streamlit (`streamlit`, `yfinance`, `curl_cffi`, `plotly`, `pandas`, `numpy`).
* **`README.md`** — questa guida completa.

---

## Come leggere l'App in 3 minuti (per non esperti)

### 1. Mappa 1 — Semina, Raccolta e Degrado (2×2)
Ogni azienda viene posizionata in uno di 4 quadranti incrociando **Solidità Finanziaria Moderna (`Y`, da `0` a `100`, soglia `50`)** e **Fase del Capitale (`X`, da `-100` a `+100`, soglia `0`)**:

| Quadrante | Posizione | Cosa significa in parole semplici |
| :--- | :--- | :--- |
| **Zona di Semina** | Alto a Sinistra (`Y ≥ 50`, `X < 0`) | Azienda finanziariamente solida che reinveste molto (impianti, ricerca e sviluppo) per crescere nei prossimi anni. |
| **Zona di Raccolta** | Alto a Destra (`Y ≥ 50`, `X ≥ 0`) | Azienda solida e matura che incassa abbondante cassa libera reale dagli investimenti già fatti. |
| **Degrado Brucia-Cassa** | Basso a Sinistra (`Y < 50`, `X < 0`) | Spende molto per espandersi ma ha basi ancora deboli o consuma liquidità: verificare sempre l'autonomia di cassa. |
| **Degrado Strutturale** | Basso a Destra (`Y < 50`, `X ≥ 0`) | Fragilità finanziaria accompagnata da scarsi investimenti o declino dell'attività. |

### 2. Mappa 2 — Qualità vs Prezzo (2×2)
Anche un'azienda eccellente può essere un cattivo investimento se la paghi troppo cara. Questa mappa incrocia la **Solidità Moderna (`Y`)** con il **Prezzo rispetto agli utili (`P/E`, soglia orientativa `25x`)**:
* **Alto a Sinistra:** alta qualità a prezzo contenuto (area più interessante da approfondire).
* **Alto a Destra:** ottima azienda, ma il mercato la sta già pagando cara.
* **Basso a Sinistra:** fragile a prezzo basso (possibile *trappola di valore*).
* **Basso a Destra:** fragile e costosa (rischio doppio).

Le aziende senza utili positivi non vengono forzate sulla scala P/E, ma raccolte automaticamente in una tabella dedicata con **P/S**, **Cash Runway** e **Crescita Ricavi**.

### 3. Scheda Azienda in 1 Minuto
Selezionando un singolo titolo ottieni:
* **Sintesi automatica** in linguaggio semplice.
* **Check-list dei 5 Semafori:**
  1. *Salute e Sopravvivenza* (distanza dalla crisi, copertura interessi, autonomia di cassa)
  2. *Utili Veri e Cassa Reale* (cassa operativa, FCF al netto SBC, qualità contabile Sloan)
  3. *Forza del Business e Valore* (ROIC rispetto alla soglia del 9%, Novy-Marx GPA, oppure ROE per banche)
  4. *Prezzo di Borsa* (P/E, FCF Yield reale, protezione contro *value trap* e utili straordinari)
  5. *Rispetto dell'Azionista* (buyback vs diluizione azionaria annua)
* **Campanelli d'allarme (Red Flags)** automatici e note operative.
* **Grafico storico 3–4 anni** (Ricavi, Utile Netto e Free Cash Flow allineati per anno fiscale).
* **Tabella "Cosa significa ogni dato"**: 18 indicatori spiegati ciascuno in una sola frase.

### 4. Flusso con un'IA Esterna (CSV + Ricerca Notizie)
I bilanci guardano sempre al passato. Per verificare cosa sta succedendo **oggi**:
1. Premi **Scarica CSV completo per IA** (66 colonne strutturate, codifica `UTF-8 con BOM` leggibile da Excel italiano senza errori sugli accenti, formato standard RFC 4180 con 1 riga per azienda e protezione OWASP CWE-1236 contro formule malevole).
2. Apri il box **Prompt pronto da copiare per verificare le notizie con un'IA**.
3. Allega il CSV alla tua IA di fiducia e incolla il prompt: l'IA verificherà su comunicati ufficiali e fonti primarie se le scelte dell'azienda (nuovi stabilimenti, contratti, ristrutturazioni, debiti) confermano o smentiscono i numeri di bilancio.

---

## Modelli Matematici e Scudi di Affidabilità

L'intero motore usa esclusivamente modelli con solido consenso accademico e istituzionale:

### Asse Y — Solidità Finanziaria Moderna (`0–100`)
I pesi vengono ricalcolati proporzionalmente solo sui pilastri effettivamente disponibili nei bilanci:

1. **Altman Adattivo (25%):**
   * **Altman Z (1968, *Journal of Finance*)** per aziende manifatturiere/industriali:
     `Z = 1,2·A + 1,4·B + 3,3·C + 0,6·D + 1,0·E` (soglie: `< 1,81` Allarme, `1,81–2,99` Zona Grigia, `> 2,99` Zona Sicura).
   * **Altman Z'' (1995)** per aziende non manifatturiere (tecnologia, software, servizi, sanità):
     `Z'' = 6,56·X1 + 3,26·X2 + 6,72·X3 + 1,05·X4` (soglie: `< 1,10` Allarme, `1,10–2,60` Zona Grigia, `> 2,60` Zona Sicura).
   * **Escluso automaticamente** su banche e assicurazioni; su bilanci europei IFRS privi della voce `Total Liabilities`, calcola il totale passività dall'identità contabile `Attivo − Patrimonio Totale`.
2. **Piotroski F-Score (25%, *Journal of Accounting Research* 2000):** valuta fino a 9 criteri oggettivi di miglioramento anno su anno (usando attivo di inizio esercizio su 3 anni per ROA/rotazione asset, attivo medio per la leva, e numero azioni sempre dalla stessa fonte di bilancio) dichiarando sempre quanti criteri su 9 erano realmente valutabili.
3. **Forza Economica Moderna (30%):**
   * **Novy-Marx Gross Profitability (2013, *JFE*):** `Utile Lordo / Totale Attivo` (con fallback IFRS `Ricavi − Costo del Venduto`).
   * **ROIC Reale (Damodaran / Mauboussin):** `NOPAT / Capitale Investito Medio`, con aliquota fiscale effettiva delimitata tra `10%` e `35%`. Per banche e assicurazioni utilizza il **ROE su Patrimonio Netto Medio** (standard CFA).
4. **Qualità della Cassa Reale e Debito (20%):**
   * **Free Cash Flow Reale al netto della Stock-Based Compensation (SBC):** `FCF − max(SBC, 0)`.
   * **Sloan Accrual Ratio (1996, *The Accounting Review*):** `(Utile Netto − OCF) / Attivo Medio` (premiato solo quando la cassa operativa è positiva).
   * **Debito Netto** e **Copertura Interessi** (`EBIT / |Interessi Passivi|`).

### Asse X — Fase del Capitale (`-100` a `+100`)
Integra il **Ciclo di Cassa di Victoria Dickinson (2011, *The Accounting Review*)** su tutte le 8 combinazioni dei segni di OCF, ICF e FCF, il **Tasso di Reinvestimento Moderno** `(CapEx + R&D) / OCF`, il segno del **FCF Reale** e l'intensità di **R&D sui ricavi**.

### Scudi Anti-Distorsione Critica
* **Sbarramento di Sopravvivenza (*Survival Gate*):** un'azienda con **Cash Runway** fisica inferiore a `1 anno` viene limitata a `Y ≤ 38`; un'azienda in Altman *Zona di Allarme* con copertura interessi `< 1,5x` o cassa operativa negativa viene limitata a `Y ≤ 44`, così da non poter mai apparire come "solida (`≥ 50`)".
* **Patrimonio Netto Negativo (Buyback vs Crisi):** distingue automaticamente le aziende solide che hanno azzerato il patrimonio contabile tramite buyback (FCF reale positivo, copertura interessi `≥ 5x`, Altman non in allarme) da quelle in crisi con patrimonio eroso da perdite, bloccando falsi ROIC elevati e generando un campanello d'allarme.
* **Scudo Valuta ADR / Titoli Esteri:** se la valuta di borsa (es. `USD`) è diversa dalla valuta di bilancio (es. `TWD`, `DKK`, `CNY`), l'app mostra il prezzo nella valuta di borsa e blocca tutti i rapporti misti prezzo/bilancio per evitare errori di cambio.
* **Scudo Value Trap & Utili Straordinari:** blocca il semaforo verde sul prezzo quando `Y < 50` (possibile trappola di valore) o quando `P/E < 3x` (possibile utile straordinario non ripetibile).
* **Controlli di Qualità Dati Yahoo Finance:** scarta colonne vuote (`all-NaN`), riordina gli esercizi dal più recente al più vecchio, segnala bilanci datati (`> 18 mesi`), salti anomali del numero azioni (`> +100%` o `< -50%`, possibili stock split non rettificati), semina con ricavi in calo (`≤ -5%`) e avvisa di affiancare il **FFO** sui **REIT** immobiliari.

---

## Pubblicazione Privata su Streamlit Community Cloud (0 €)

### 1. Carica o sincronizza i file sul tuo GitHub privato
Assicurati che sul tuo repository GitHub privato `app_investments` (branch `main`) siano stati effettivamente salvati (push/commit) `app.py`, `requirements.txt` e `README.md`.

### 2. Autorizza i repository privati su Streamlit Community Cloud
Di default, al primo accesso con GitHub, Streamlit vede solo i repository **pubblici**. Per far comparire un repository **privato**:
1. Vai su [share.streamlit.io](https://share.streamlit.io) ed effettua l'accesso con **Continue with GitHub**.
2. Apri il menu in alto (icona profilo / workspace) → **Settings → Linked accounts** (oppure, nella schermata **Deploy an app**, clicca **Authorize private repositories** / **Grant access to private repos**).
3. Conferma l'autorizzazione su GitHub (su GitHub puoi verificarla in **Settings → Applications → Authorized OAuth Apps → Streamlit**).
4. Ricarica la pagina di Streamlit (o fai logout e di nuovo login).

### 3. Avvia il Deploy privato
1. Clicca **Create app** → **Deploy a public app from GitHub** / **Yup, I have an app**.
2. Seleziona:
   * **Repository:** `tuo-utente/app_investments` (se non compare subito nel menu a tendina, puoi incollare direttamente l'URL completo `https://github.com/tuo-utente/app_investments/blob/main/app.py`)
   * **Branch:** `main`
   * **Main file path:** `app.py`
3. Clicca **Deploy!** e attendi 1–2 minuti l'installazione delle librerie.
4. Ad app avviata, clicca **Share** (o **Settings → Sharing**) e verifica che sia selezionato **"Only specific people can view this app"**.

### 4. Accesso rapido da smartphone
Apri il link dell'app dal browser del telefono (Chrome o Safari), accedi con GitHub e seleziona **Aggiungi alla schermata Home** per averla come icona dedicata.

### 5. Avvio opzionale in locale (sul tuo PC)
```bash
pip install -r requirements.txt
streamlit run app.py
```

---

## Consigli d'Uso e Risoluzione Problemi

| Situazione | Cosa fare |
| :--- | :--- |
| **Il repository privato non compare su Streamlit** | 1) Verifica su `github.com` che i file `app.py` e `requirements.txt` siano stati davvero caricati/sincronizzati nel repository. 2) Su Streamlit vai in **Settings → Linked accounts** e autorizza l'accesso ai **repository privati** (di default Streamlit vede solo quelli pubblici). 3) Ricarica Streamlit o incolla direttamente l'URL completo `https://github.com/tuo-utente/app_investments/blob/main/app.py`. 4) Ricorda che il piano gratuito permette **1 sola app privata** alla volta. |
| **Titoli italiani ed europei** | Aggiungi il suffisso della borsa al ticker: `.MI` Milano (`ENI.MI`, `RACE.MI`, `ISP.MI`), `.DE` Francoforte, `.PA` Parigi, `.L` Londra. |
| **Errore `HTTP 429` (Yahoo Finance)** | Yahoo limita richieste troppo ravvicinate. L'app non scarica nulla all'avvio, usa una cache di 1 ora solo sui download riusciti e ritenta automaticamente; analizza preferibilmente **4–8 titoli alla volta** e attendi 1–2 minuti in caso di blocco temporaneo. |
| **App "addormentata"** | Sul piano gratuito Streamlit mette in pausa l'app dopo ore di inattività: premi **"Yes, get this app back up!"** e attendi ~30 secondi. |
| **Aggiornare l'app in futuro** | Modifica `app.py` su GitHub e salva (*Commit changes*): Streamlit Community Cloud si aggiorna da solo in pochi secondi. |
| **Dati mancanti su aziende appena quotate** | Con meno di 2 anni di bilanci annuali alcuni confronti YoY (Piotroski, crescita ricavi) risultano parziali: l'app lo segnala chiaramente nella colonna *Completezza_Dati*. |