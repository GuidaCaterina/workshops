# Fase 0 — Preparare le fondamenta

## Scopo

Creare la base del nuovo progetto e chiarire la configurazione,
così le fasi successive potranno aggiungere una capacità alla volta.

In questa fase l’app non deve ancora rispondere a domande sui PDF
né consultare o modificare casi.

## Attività

### 1. Creare una cartella autonoma

Creare una cartella chiamata `FAI_Academy_workshop_8_solution`.

I workshop precedenti restano intatti; riutilizzeremo il loro codice
copiando e adattando solo le parti utili.

### 2. Impostare il progetto Python

Utilizzare Python 3.12 e `uv`, coerentemente con le versioni
usate nei Workshop 5–7.

Si preparano il file delle dipendenze e il relativo lockfile,
che fissa le versioni effettivamente installate.

### 3. Usare FastAPI

Utilizzare FastAPI come base per le interfacce HTTP e per
la piccola GUI web.

I workshop precedenti usano un server basato sulla libreria
standard Python, ma qui l’upload di PDF, gli endpoint e i cookie
sono più semplici da organizzare con un framework web.

La GUI sarà minima e comprenderà:

- Caricamento dei documenti
- Chat
- Citazioni
- Conferma o annullamento

### 4. Preparare la configurazione senza segreti reali

Il file `.env.example` documenta i valori che serviranno:

| Variabile | Descrizione |
| --- | --- |
| `CASE_SERVICE_URL` | Indirizzo del servizio casi (serizio casi intende il server) |
| `CASE_SERVICE_TOKEN` | Token del servizio casi |
| `GENERATION_BASE_URL` | Indirizzo del servizio di generazione |
| `GENERATION_MODEL` | Modello che formula le risposte |
| `EMBEDDING_BASE_URL` | Indirizzo del servizio di embedding |
| `EMBEDDING_MODEL` | Modello che trasforma i testi in vettori |
| `DATA_DIR` | Percorso dei documenti caricati |
| `QDRANT_PATH` | Percorso dell’indice locale |
| `JUDGE_BASE_URL` | Indirizzo del servizio del modello usato dal test runner per il judge. |
| `JUDGE_MODEL` | Nome del modello usato dal test runner per valutare gli output. |
| `JUDGE_API_KEY` | Eventuale credenziale richiesta dal provider in sviluppo; va fornita in modo sicuro a runtime e può non essere necessaria con vLLM. |


I nomi sono una proposta per mantenere separati gli indirizzi
dei servizi, i modelli e i percorsi locali.

Le impostazioni `JUDGE_*` servono esclusivamente al test runner della Fase 8. Il judge non è una componente dell’assistente e non viene chiamato durante le conversazioni con il personale. Le credenziali, se necessarie, non vanno incluse nel codice, nei file statici, nei log o nell’immagine Docker.

**Il file d’esempio conterrà valori segnaposto, mai il token vero.**

### 5. Creare soltanto i moduli necessari

Creare i moduli man mano che servono.

La separazione prevista è tra:

- API e configurazione
- Conversazione
- Ingestion documenti
- RAG
- Agente
- Client del servizio casi

Non occorre creare subito file vuoti per tutte queste componenti.

## Riutilizzo previsto

- **Workshop 5:** usa la versione Python richiesta e contiene
  già una GUI web statica che può guidare quella minima
  del Workshop 8.
- **Workshop 6:** contiene le parti RAG e client Qdrant
  da adattare più avanti.

In questa fase non copiamo ancora le pipeline: prepariamo
solo il nuovo progetto e la configurazione.

## Verifica di uscita

La fase è conclusa quando:

- [ ] Il progetto si installa con il lockfile.
- [ ] L’app si avvia.
- [ ] `GET /health` restituisce HTTP 200 quando l’app è pronta.

Questo controllo verifica soltanto la base web: non prova
ancora upload, modelli o servizio casi.

Quelli verranno collegati nelle fasi successive.

---
## Comunicazione HTTP

**HTTP** è il modo in cui programmi diversi si scambiano richieste
e risposte usando un indirizzo e un’operazione, per esempio
`GET /health` per chiedere all’app se è pronta.

Nel progetto, browser e test comunicano via HTTP con la nostra app,
che usa HTTP anche per parlare con il **case service dummy**:
un server di prova che simula quello del Comune e contiene casi
inventati.

Il giorno della presentazione sarà sostituito dal servizio comunale
ospitato, usando l’indirizzo e il token forniti.

Le parti interne dell’app, come la ricerca documentale e il RAG,
possono invece comunicare tramite normali funzioni Python.

---
## Risultato finale della fase
Progetto avviabile e configurabile, senza ancora funzionalità conversazionali.