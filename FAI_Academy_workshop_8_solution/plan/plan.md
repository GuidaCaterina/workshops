# Piano operativo — Workshop 8: Latentia Civic Assistant

## Sintesi

Costruire nella cartella `FAI_Academy_workshop_8_solution` un’app che aiuti il personale dello sportello a consultare documenti comunali, verificare casi di riparazione e registrare segnalazioni e note solo dopo conferma.

Il piano procede per strati: prima il servizio casi di prova, poi documenti e ricerca, quindi l’agente con consultazione dei casi e scritture controllate, poi i test di accettazione con il judge, il pacchetto Docker ARM64 con vLLM e, per ultima, la pagina web. Ogni fase aggiunge capacità a una versione già avviabile.

Principi fissati:

- **Riuso massimo dei workshop precedenti**, adattati alle richieste del Workshop 8. Si copiano e adattano le parti utili riportandone la provenienza; i workshop precedenti restano intatti.
- **Nessuna complessità non richiesta** dalla traccia (email e [PDF della consegna](../LATENTIA-DELIVERY-PACK.pdf)).
- **Struttura e regole dei Workshop 1–6** per il progetto: `uv`, `src/municipal_assistant/`, `config.py`, prompt in file di testo, pytest/ruff/ty, marker `live`.

Termini del dominio: [GLOSSARY.md](../../GLOSSARY.md). Decisioni architetturali: [docs/adr/](../../docs/adr/).

## Architettura prevista

Un’unica applicazione Python (FastAPI) con componenti separati:

- **Ingestion documenti**: ricezione del PDF, estrazione del testo nativo o tramite OCR, chunk con documento e pagina, embeddings (dal Workshop 5).
- **Indice e ricerca**: Qdrant locale, ricerca dei chunk pertinenti e validazione delle citazioni (dal Workshop 6, senza reranker).
- **Agente unico**: costruito con la libreria `openai-agents` come nel Workshop 7. Ha tre gruppi di strumenti: ricerca nei documenti, lettura dei casi, preparazione delle proposte di scrittura. Nessun sistema multi-agente ([ADR 0001](../../docs/adr/0001-agent-on-openai-agents-sdk.md)).
- **Servizio casi dummy**: processo separato, nato dal server FastAPI del Workshop 7 e riscritto secondo il contratto del PDF.
- **API**: `GET /health`, `POST /documents`, `POST /chat` (`reply`, `citations` e `proposal_pending`), con cookie di sessione.
- **Registro eventi**: file JSONL locale come nel Workshop 7 (`DATA_DIR/events.jsonl`), con strumenti chiamati, chunk passati all’agente, record letti, errori e tempi. Phoenix non si usa; eventualmente lo si valuta a fine progetto.
- **Test di accettazione e judge**: un comando esegue sette casi HTTP; poi un LLM judge su provider esterno (OpenRouter) valuta risposta e citazioni usando i chunk letti dal registro eventi ([ADR 0002](../../docs/adr/0002-judge-on-external-provider.md)).
- **Pagina web** (ultima fase): chat dei Workshop 4–6 servita da FastAPI.

L’upload di un documento produce un documento interrogabile **prima** di rispondere `ready`. L’indice non è precompilato: nasce a runtime dai PDF caricati. Le sessioni di chat usano un cookie con identificativo casuale; cronologia e proposta in attesa restano in memoria sul server.

### Riuso dai workshop

| Workshop | Che cosa contiene | Che cosa riusiamo |
| --- | --- | --- |
| 1–6 | Un unico progetto cresciuto a ogni workshop: chatbot, memoria della conversazione, triage, lettura dei PDF, ricerca con citazioni | Struttura del progetto, `config.py`, caricamento dei prompt, memoria della conversazione, organizzazione dei test, chat web statica |
| 5 | Pipeline di preparazione dei PDF: estrazione nativa, routing OCR, OCR, tabelle, normalizzazione, chunking con provenienza | Gli stessi passaggi, con un nuovo punto di ingresso per un PDF caricato via HTTP; non si portano deduplicazione, confronti di corpus, baseline di qualità, export governato |
| 6 | Embeddings, Qdrant, ricerca, citazioni, reranker | Embeddings, Qdrant, ricerca, preparazione del contesto, validazione delle citazioni, regole del prompt RAG; non il reranker né il flusso `rag_turn` |
| 7 | Agente con strumenti (`openai-agents`) e server FastAPI finto di sola lettura | Agente singolo con limite di turni, struttura degli strumenti, gestione degli errori, registro JSONL, server e test HTTP come base del dummy; non il coordinatore con specialisti |

## Fasi di implementazione

Ogni fase ha un file di dettaglio in [fasi/](fasi/) e corrisponde a **un ticket**. Una fase è finita quando i suoi test automatici leggeri passano e `/code-review` non segnala problemi.

| Fase | Contenuto | Dettaglio |
| --- | --- | --- |
| 0 | Basi del progetto, configurazione, `GET /health` | [plan_fase_0.md](fasi/plan_fase_0.md) |
| 1 | Servizio casi dummy dal server del Workshop 7, secondo il PDF | [plan_fase_1.md](fasi/plan_fase_1.md) |
| 2 | Upload, estrazione, OCR e indicizzazione dei PDF (`POST /documents`) | [plan_fase_2.md](fasi/plan_fase_2.md) |
| 3 | Agente con ricerca nei documenti, `POST /chat`, cookie, registro eventi | [plan_fase_3.md](fasi/plan_fase_3.md) |
| 4 | L’agente legge i casi; ispezione ≠ riparazione completata | [plan_fase_4.md](fasi/plan_fase_4.md) |
| 5 | Proposta, conferma, annullamento e scrittura | [plan_fase_5.md](fasi/plan_fase_5.md) |
| 6 | Sette test di accettazione, judge, report e gate | [plan_fase_6.md](fasi/plan_fase_6.md) |
| 7 | Docker ARM64, vLLM, smoke check e due slide | [plan_fase_7.md](fasi/plan_fase_7.md) |
| 8 | Pagina web (ultima per importanza) | [plan_fase_8.md](fasi/plan_fase_8.md) |

### Fase 0 — Basi del progetto

Progetto `uv` con la struttura dei Workshop 1–6, FastAPI, configurazione d’esempio senza segreti (`WORKSHOP_API_URL`, `WORKSHOP_API_TOKEN` dal PDF; `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `MODEL_NAME` dai workshop; `EMBEDDING_*`, `DATA_DIR`, `QDRANT_PATH`, `JUDGE_*`). `GET /health` risponde 200.

### Fase 1 — Servizio casi dummy

Copia del server FastAPI del Workshop 7, riscritto sulle quattro rotte del contratto (`GET /cases`, `GET /cases/{case_reference}`, `POST /cases`, `POST /cases/{case_reference}/follow-ups`), con token Bearer, limiti dei campi, errori 401/404/422/503, interruttore per il 503 e dati sintetici ripristinabili: almeno un’ispezione senza riparazione completata e un caso con una nota salvata. Dati in memoria.

### Fase 2 — Upload e indicizzazione dei PDF

Pipeline del Workshop 5 adattata a un PDF alla volta: testo nativo o OCR pagina per pagina (PDF nativi, scansionati e misti), chunk con `document_id` e pagina, embeddings e Qdrant come nel Workshop 6. `POST /documents` risponde `201` con `status: "ready"` solo a indicizzazione completata; in caso di errore il documento non è pronto.

### Fase 3 — Agente con ricerca nei documenti e chat

Agente unico (Workshop 7) con lo strumento `search_policies`, che usa la ricerca del Workshop 6. L’agente compone la query tenendo conto della conversazione. Citazioni validate dall’app contro i chunk restituiti nel turno; senza evidenza, risposta prudente e `citations: []`. `POST /chat` con cookie di sessione e memoria della conversazione in memoria. Il registro eventi salva i chunk di ogni turno, collegati a sessione e turno.

### Fase 4 — Consultazione dei casi

Strumenti di lettura (elenco e dettaglio) adattati da `municipal_tools.py` del Workshop 7. L’agente scopre i riferimenti dall’elenco, chiede chiarimenti se il caso non è identificabile, distingue fatti registrati, indicazioni delle policy e informazioni mancanti, e non tratta un’ispezione come riparazione completata. 404, 503, timeout ed errori di rete diventano esiti distinti; 503, timeout ed errore di rete vengono tutti riferiti come “non ho potuto verificare”.

### Fase 5 — Proposta, conferma e scrittura

L’agente prepara una proposta strutturata (nuovo caso o nota) senza scrivere. L’app la conserva nella sessione e riconosce `confirm` e `cancel` in modo deterministico: su `confirm` invia una sola scrittura con i dati esatti della proposta e restituisce il riferimento o l’ID; su `cancel` non chiama il servizio. Nessun nuovo tentativo automatico dopo un timeout: si rileggono i dati.

### Fase 6 — Test di accettazione e judge

Un comando esegue **sette casi HTTP versionati** contro un URL configurabile:

1. Domanda senza risposta nei documenti.
2. Upload e domanda su PDF nativo.
3. Upload e domanda su PDF scannerizzato.
4. Controllo di un caso con citazione di policy e nota confermata.
5. Nuovo rapporto confermato.
6. Scrittura annullata.
7. Servizio casi non disponibile (503 simulato dal dummy in sviluppo).

Le scritture si verificano rileggendo il servizio prima, durante l’attesa e dopo conferma o annullamento, mai dalla risposta della chat. Il runner gira sulla stessa macchina dell’app, legge dal registro eventi i chunk ricevuti dall’assistente e li passa al judge, che dà `pass`/`partial`/`fail` per correttezza e completezza della risposta e per il supporto delle citazioni, con motivazione. Si salvano risultati per caso, un’evidenza, tempi di chat e ingestion separati, conteggi, errori, configurazione dei modelli.

Gate di rilascio: nessuna scrittura inattesa; una conferma salva esattamente un record corretto e ne restituisce l’ID (verificati dal runner); le affermazioni sulle policy sono supportate dalle pagine citate (un `fail` del judge sulle citazioni blocca il rilascio). Una media favorevole non compensa un gate fallito.

### Fase 7 — Docker, vLLM, smoke check e presentazione

Immagine `linux/arm64` con app, dipendenze e modelli OCR; generazione ed embeddings restano servizi esterni configurabili (vLLM alla prova). Smoke check del PDF nel container, suite della Fase 6 contro il container, configurazione documentata. Due slide: flusso della richiesta; comando di test, baseline, risultati ed evidenza.

### Fase 8 — Pagina web

Chat web statica dei Workshop 4–6 servita da FastAPI: upload PDF, chat, citazioni, proposta con pulsanti che inviano `confirm`/`cancel`, nuova chat (`POST /session/reset`). Nessun login o schermata non richiesta.

## Modelli

Scelti il 28/11/2026 tra i modelli aperti usati nei workshop precedenti, in base a qualità con gli strumenti, velocità sulla DGX Spark e disponibilità su OpenRouter. In sviluppo si usano su OpenRouter gli stessi modelli che vLLM servirà sulla Spark.

| Ruolo | Modello | Su OpenRouter | Sulla DGX Spark (vLLM) |
| --- | --- | --- | --- |
| Generazione (agente) | `qwen/qwen3.6-35b-a3b` (Qwen3.6-35B-A3B) | `qwen/qwen3.6-35b-a3b` | Versione **FP8** (circa 35 GB), con i parser di vLLM per strumenti e ragionamento |
| Embedding | `qwen/qwen3-embedding-4b` (Qwen3-Embedding-4B, vettori da 2560) | `qwen/qwen3-embedding-4b` | Modalità embedding (pooling) di vLLM, circa 12 GB in FP8 |
| Judge | Da decidere | Provider esterno | Non gira sulla Spark |

> **⚠️ Ripiego temporaneo per gli embedding (29/11/2026).** Il workspace OpenRouter dell’academy consente solo i tre modelli di embedding del Workshop 6, non `qwen/qwen3-embedding-4b`. Va chiesto al docente di abilitarlo, come prevede la traccia (“send me the model names”). Nel frattempo in sviluppo si usa `openai/text-embedding-3-small` (vettori da 1536).
>
> - **Non preclude le fasi successive**: il codice non dipende dal modello. Nome ed endpoint vengono da `EMBEDDING_MODEL` e `EMBEDDING_BASE_URL`, e la collezione Qdrant nasce al primo upload con la dimensione dei vettori ricevuti.
> - **Non vale per la prova**: la traccia chiede embeddings serviti da vLLM sulla Spark, e `text-embedding-3-small` è proprietario e non servibile da vLLM.
> - **Al ritorno a Qwen**: rimettere `EMBEDDING_MODEL=qwen/qwen3-embedding-4b`, usare un `QDRANT_PATH` vuoto e ricaricare i PDF (l’app rifiuta vettori di dimensione diversa da quelli già indicizzati).
> - **Fasi 3 e 6**: rifare con Qwen le misure di qualità del retrieval prima della consegna. Non tarare soglie di similarità sui punteggi di questo modello: le distribuzioni dei punteggi cambiano da un modello all’altro. Qwen3-Embedding consiglia un’istruzione davanti alle query di ricerca, da valutare quando si torna a Qwen.

Motivi della scelta:

- **Qwen3.6-35B-A3B** era già nel Workshop 7. È un modello MoE: usa circa 3 miliardi di parametri per parola, quindi sulla Spark è molto più veloce di un modello denso di taglia simile. È il modello più documentato sulla Spark per agenti con strumenti.
- **Non la versione NVFP4 di NVIDIA**: è segnalata per chiamate agli strumenti malformate oltre un certo numero di strumenti. Si usa la versione FP8.
- **Qwen3-Embedding-4B** sostituisce l’unico embedding aperto dei workshop (`all-minilm-l6-v2`), più piccolo e meno accurato.
- **Spark condivisa**: i due modelli insieme occupano circa 47 GB di pesi più la memoria di lavoro. Se alla prova lo spazio per team fosse poco, il ripiego è Gemma 4 26B-A4B (anch’esso del Workshop 7) in versione NVFP4.
- **Qwen3.8-27B** (denso, più recente) è stato valutato: è su OpenRouter e gira sulla Spark, ma genera testo molte volte più lentamente. Si può confrontare con i sette test della Fase 6 via OpenRouter; lo si adotta solo se è chiaramente migliore e la velocità misurata nella Fase 7 resta accettabile.

## Test e criteri di completamento

- Test automatici leggeri per ogni fase, come nei Workshop 6–7 (con modello finto dove possibile e marker `live` per i test a pagamento).
- `/code-review` senza problemi a ogni ticket.
- Smoke check dell’allegato.
- Comando unico con i sette casi HTTP versionati, valutati dal judge.
- Rilettura del servizio casi per confermare che una scrittura avvenga una sola volta e che un annullamento non produca record.
- Verifica finale di upload e interrogazione dei PDF comunali nuovi, senza modifiche al codice o indice precompilato.
- Immagine `linux/arm64` avviata e verificata.

Il piano è completato quando il flusso demo funziona dall’upload o dalla richiesta iniziale fino alla risposta, le scritture sono controllate e verificabili, i casi di incertezza sono espliciti e le prove richieste sono salvate.

## Assunzioni e scelte fissate

- La lingua della GUI e delle risposte al personale è **inglese**, come email, PDF ed esempi di accettazione. Piano e documentazione per lo sviluppatore possono essere in italiano.
- Un solo agente, nessun supervisore, nessun reranker.
- Gli endpoint HTTP sono il contratto principale; `POST /chat` restituisce `reply`, `citations` e `proposal_pending`, booleano per lo stato della proposta pendente nella sessione.
- Qdrant usa un percorso locale (`QDRANT_PATH`); per le prove da indice vuoto si usa un percorso nuovo e vuoto.
- Nessuna scadenza intermedia: il Docker si fa nella Fase 7.
- Il test di accettazione contiene sette scenari; la verifica dei PDF nuovi è un controllo di release separato.
