# Fase 0 — Preparare le fondamenta

## Scopo

Creare la base del nuovo progetto e chiarire la configurazione,
così le fasi successive potranno aggiungere una capacità alla volta.

In questa fase l’app non deve ancora rispondere a domande sui PDF
né consultare o modificare casi.

## Attività

### 1. Lavorare nella cartella del Workshop 8

Il codice vive in `FAI_Academy_workshop_8_solution`, accanto
a traccia e piano.

I workshop precedenti restano intatti; riutilizziamo il loro codice
copiando e adattando le parti utili e riportandone la provenienza.

### 2. Impostare il progetto Python con la struttura dei workshop

Seguire la struttura e le regole dei Workshop 1–6:

- Python 3.12 e `uv`, con `pyproject.toml` e `uv.lock`.
- Package in `src/municipal_assistant/`, come nei Workshop 1–6.
- `config.py` che legge e valida le variabili d’ambiente
  (stesso approccio del `config.py` dei Workshop 1–6).
- Prompt in file di testo sotto `prompts/`, caricati con il
  `load_prompt` dei Workshop 1–6.
- Strumenti di sviluppo nel gruppo `dev`: pytest, ruff, ty.
- Test in `tests/`, con il marker `live` per i test che chiamano
  modelli a pagamento (come nei Workshop 3–6).

Le dipendenze dell’agente seguono il Workshop 7
(`openai-agents`, `openai`, `httpx`, `pydantic`), vedi
[ADR 0001](../../../docs/adr/0001-agent-on-openai-agents-sdk.md).

### 3. Usare FastAPI

Utilizzare FastAPI per le interfacce HTTP dell’app.

I Workshop 4–6 usano un server della libreria standard Python,
ma qui l’upload di PDF, gli endpoint e i cookie sono più semplici
con un framework web. FastAPI è già usato nel server del
Workshop 7, da cui nasce anche il servizio casi dummy (Fase 1).

La GUI web è l’ultima fase (Fase 8) e non si prepara ora.

### 4. Preparare la configurazione senza segreti reali

Il file `.env.example` documenta i valori che serviranno.
I nomi seguono il PDF della consegna e i workshop precedenti:

| Variabile | Descrizione |
| --- | --- |
| `WORKSHOP_API_URL` | Indirizzo del servizio casi (nome dal PDF). |
| `WORKSHOP_API_TOKEN` | Token Bearer del servizio casi (nome dal PDF). |
| `OPENAI_BASE_URL` | Endpoint del modello di generazione (OpenRouter in sviluppo, vLLM alla prova). |
| `OPENAI_API_KEY` | Chiave per l’endpoint di generazione. |
| `MODEL_NAME` | Modello che formula le risposte. |
| `EMBEDDING_BASE_URL` | Endpoint del modello di embedding. |
| `EMBEDDING_MODEL` | Modello che trasforma i testi in vettori. |
| `DATA_DIR` | Cartella dei documenti caricati e del registro eventi. |
| `QDRANT_PATH` | Percorso dell’indice locale. |
| `JUDGE_BASE_URL` | Endpoint del provider esterno del judge (OpenRouter). |
| `JUDGE_MODEL` | Modello usato dal test runner per valutare gli output. |
| `JUDGE_API_KEY` | Chiave del provider esterno del judge. |

Le impostazioni `JUDGE_*` servono solo al test runner della
Fase 6. Il judge non è una componente dell’assistente e usa
sempre un provider esterno, mai i modelli locali della prova
([ADR 0002](../../../docs/adr/0002-judge-on-external-provider.md)).

**Il file d’esempio contiene valori segnaposto, mai il token vero.**
Le credenziali non vanno in codice, file statici, log o immagine Docker.

### 5. Creare soltanto i moduli necessari

Creare i moduli man mano che servono.

La separazione prevista è tra:

- API e configurazione
- Conversazione e sessioni
- Ingestion documenti
- Ricerca documentale (RAG)
- Agente
- Client del servizio casi
- Registro eventi

Non occorre creare subito file vuoti per tutte queste componenti.

## Riutilizzo previsto

- **Workshop 1–6:** struttura del progetto, `config.py`,
  caricamento dei prompt, organizzazione dei test.
- **Workshop 7:** dipendenze dell’agente e server FastAPI.

In questa fase non copiamo ancora le pipeline: prepariamo
solo il nuovo progetto e la configurazione.

## Verifica di uscita

La fase è conclusa quando:

- [ ] Il progetto si installa con il lockfile.
- [ ] L’app si avvia.
- [ ] `GET /health` restituisce HTTP 200 quando l’app è pronta.
- [ ] Un test automatico leggero verifica `GET /health`.
- [ ] `/code-review` non segnala problemi.

Questo controllo verifica soltanto la base web: non prova
ancora upload, modelli o servizio casi.

---
## Comunicazione HTTP

**HTTP** è il modo in cui programmi diversi si scambiano richieste
e risposte usando un indirizzo e un’operazione, per esempio
`GET /health` per chiedere all’app se è pronta.

Nel progetto, test e (alla fine) browser comunicano via HTTP con
la nostra app, che usa HTTP anche per parlare con il
**servizio casi dummy**: un server di prova che simula quello del
Comune e contiene casi inventati.

Il giorno della presentazione sarà sostituito dal servizio comunale
ospitato, usando l’indirizzo e il token forniti.

Le parti interne dell’app, come la ricerca documentale,
comunicano invece tramite normali funzioni Python.

---
## Risultato finale della fase
Progetto avviabile e configurabile, senza ancora funzionalità conversazionali.
