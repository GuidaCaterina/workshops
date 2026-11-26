# Fase 7 — Immagine Docker ARM64 e collegamento ai modelli vLLM

Questa fase prepara **l’immagine dell’applicazione**
per il computer della prova e verifica che sappia
collegarsi ai modelli in esecuzione locale.

Non significa mettere i modelli dentro l’immagine:
sulla DGX Spark saranno avviati separatamente con vLLM.

Nei sette workshop precedenti non sono state individuate
configurazioni Docker.

## Che cosa deve funzionare alla fine

L’immagine deve:

- Essere costruita per `linux/arm64`.
- Avviare l’applicazione web del Workshop 8.
- Includere quanto serve per elaborare PDF testuali
  e scannerizzati.
- Collegarsi a servizi esterni configurabili per casi,
  generazione ed embeddings; il test runner deve poter
  raggiungere anche il servizio del modello usato
  dal LLM judge.
- Consentire lo smoke check richiesto nell’ambiente
  di sviluppo.

### Separazione tra applicazione e servizi esterni

Il servizio casi dummy rimane separato dall’app.

| Ambiente | Servizio casi |
| --- | --- |
| Sviluppo | Servizio casi dummy. |
| Accettazione | Servizio casi ospitato. |

Durante l’accettazione si sostituiscono URL e token
con quelli del servizio ospitato, senza modificare
il codice dell’applicazione.

## Che cosa includere nell’immagine

L’immagine deve contenere:

| Componente | Contenuto |
| --- | --- |
| Applicazione | Codice Python del Workshop 8. |
| Ambiente Python | Python 3.12 e dipendenze bloccate dal lockfile. |
| GUI | File statici HTML, CSS e JavaScript. |
| OCR | Componenti e modelli necessari per elaborare PDF scannerizzati. |

### Modelli OCR e riproducibilità

Perché il risultato sia riproducibile, i modelli OCR
ripresi dal Workshop 5 devono essere verificati con
il meccanismo e gli hash già previsti in quel progetto.

L’immagine deve riuscire a eseguire l’OCR anche senza
scaricare modelli al primo avvio.

**I modelli OCR sono inclusi nell’immagine, mentre
i modelli di generazione ed embeddings sono serviti
esternamente tramite vLLM.**

### Che cosa non includere nell’immagine

Non includere:

- L’indice Qdrant già popolato.
- I dodici PDF originali.
- I nuovi PDF usati per l’accettazione.
- Token o chiavi dei modelli.

Il test deve poter usare un indice inizialmente vuoto
e caricare i PDF tramite l’app.

### Gestione dei dati a runtime

I documenti e l’indice creati durante l’esecuzione
si conservano in una directory dati montata o
configurata a runtime, separata dall’immagine.

La configurazione utilizza le variabili già previste
nelle fasi precedenti:

| Variabile | Responsabilità |
| --- | --- |
| `DATA_DIR` | Percorso dei dati e dei documenti caricati. |
| `QDRANT_PATH` | Percorso dell’indice vettoriale locale. |

La separazione permette di mantenere l’immagine
indipendente dai documenti utilizzati durante
lo sviluppo e l’accettazione.

## Come si collegano app e modelli

Le chiamate a generazione ed embeddings escono
dall’app e raggiungono gli endpoint vLLM.

URL e nomi dei modelli si impostano tramite
configurazione all’avvio.

### Configurazione dei servizi

| Variabile | Significato |
| --- | --- |
| `GENERATION_BASE_URL` | Endpoint del servizio di generazione. |
| `GENERATION_MODEL` | Nome del modello di generazione. |
| `EMBEDDING_BASE_URL` | Endpoint del servizio di embeddings. |
| `EMBEDDING_MODEL` | Nome del modello di embedding. |
| `CASE_SERVICE_URL` | Endpoint del servizio casi. |
| `CASE_SERVICE_TOKEN` | Token Bearer del servizio casi. |
| `JUDGE_BASE_URL` | Endpoint del modello usato dal test runner per il judge. |
| `JUDGE_MODEL` | Nome del modello usato per la valutazione. |
| `JUDGE_API_KEY` | Credenziale facoltativa per un provider di sviluppo che la richieda; fornita a runtime. |

Generazione ed embeddings devono essere configurabili
separatamente.

Gli endpoint possono appartenere alla stessa
infrastruttura vLLM oppure a servizi distinti,
purché ogni richiesta raggiunga il modello corretto.

### Architettura dei collegamenti

L’applicazione Docker comunica con:

- Il servizio di generazione.
- Il servizio di embeddings.
- Il servizio casi.
- L’indice Qdrant locale.

Il browser comunica esclusivamente con l’applicazione
web del Workshop 8.

I modelli di generazione ed embeddings non vengono
eseguiti all’interno del container dell’applicazione.

### Configurazione per sviluppo e accettazione

| Componente | Sviluppo | Accettazione |
| --- | --- | --- |
| Applicazione | Container Docker ARM64 | Container Docker ARM64 |
| Generazione | Endpoint disponibile al team | Endpoint vLLM della DGX Spark |
| Embeddings | Endpoint disponibile al team | Endpoint vLLM della DGX Spark |
| Servizio casi | Dummy | Servizio ospitato |
| Documenti e indice | Directory dati configurata a runtime | Directory dati configurata a runtime |
| Judge | Endpoint configurabile disponibile al team | Endpoint vLLM della DGX Spark, configurato tramite `JUDGE_BASE_URL` e `JUDGE_MODEL` |

Il judge è un servizio esterno chiamato dal test runner
dopo l’esecuzione della suite HTTP. Non fa parte
dell’assistente durante le chat e non viene incluso
nell’immagine Docker dell’applicazione.

Il giorno della prova si impostano gli endpoint vLLM
della DGX per generazione, embeddings e judge, senza
cambiare il codice. Il runner usa `JUDGE_BASE_URL`
e `JUDGE_MODEL` per chiamare il modello di valutazione.

### Gestione delle credenziali

Eventuali credenziali di sviluppo vengono fornite
al container al momento dell’esecuzione.

Non devono essere inserite:

- Nel Dockerfile.
- Nei passaggi di build.
- Nell’immagine Docker.
- Nei file statici della GUI.
- Nei log dell’applicazione.

Il token del servizio casi resta sul lato server
dell’app: la GUI non deve riceverlo.

### Nota su `localhost`

Dentro un container, `localhost` indica il container
stesso.

Se vLLM o il dummy girano sul computer host,
il relativo indirizzo deve essere raggiungibile
dal container.

Non bisogna assumere che `http://localhost`
punti automaticamente all’host.

Per la prova, si configura l’indirizzo effettivo
raggiungibile dalla rete Docker.

## Costruzione e avvio

### 1. Preparare il Dockerfile

Creare un Dockerfile nuovo con una base Python
coerente con Python 3.12.

Non essendoci configurazioni Docker nei workshop
precedenti, il packaging viene progettato
specificamente per il Workshop 8.

### 2. Installare le dipendenze

Installare le dipendenze dal lockfile e includere:

- Il codice dell’applicazione.
- Le dipendenze Python.
- I file statici della GUI.
- Le dipendenze necessarie per ingestion e OCR.

### 3. Includere e verificare i modelli OCR

Includere o verificare i modelli OCR necessari
per elaborare i PDF scannerizzati.

Riutilizzare il meccanismo di verifica e gli hash
previsti nel Workshop 5.

L’OCR deve poter funzionare senza scaricare
i modelli al primo avvio.

### 4. Configurare l’avvio del server HTTP

Avviare il server HTTP dentro il container
su un’interfaccia raggiungibile dall’esterno
del container.

Il server deve esporre le API e la GUI realizzate
nella fase 6.

### 5. Costruire l’immagine ARM64

Costruire l’immagine Docker per la piattaforma:

`linux/arm64`

L’architettura deve essere compatibile con
l’ambiente della DGX Spark.

### 6. Avviare il container in sviluppo

Avviare il container passando:

- Le impostazioni di runtime.
- Gli endpoint dei modelli.
- I nomi dei modelli.
- Le eventuali credenziali necessarie.
- Una directory dati inizialmente vuota.
- L’URL e il token del servizio casi dummy.

Avviare separatamente il servizio dummy
e verificare che sia raggiungibile dal container.

### Esecuzione su architetture differenti

Il test in emulazione ARM64 su una macchina
di altra architettura può funzionare, ma può
essere più lento.

La traccia chiede di eseguire lo smoke check
nell’ambiente di sviluppo.

Il risultato va quindi verificato realmente
nell’ambiente disponibile.

L’eventuale utilizzo dell’emulazione ARM64
va annotato insieme all’esito della verifica.

## Smoke check richiesto

Una volta avviata l’immagine, occorre verificare
il percorso documentale completo.

### 1. Verificare la disponibilità dei servizi

- Chiamare `GET /health`.
- Verificare che restituisca HTTP 200.
- Verificare che il servizio dummy risponda
  a `GET /cases` ed elenchi i casi disponibili.

### 2. Verificare il comportamento con indice vuoto

Utilizzare un indice inizialmente vuoto e inviare
una nuova domanda non supportata dai documenti.

L’assistente deve dichiarare che non può verificare
la risposta nei documenti disponibili.

Non deve inventare informazioni o citazioni.

### 3. Caricare il PDF previsto dalla traccia

Caricare il PDF indicato nello smoke check
tramite `POST /documents`.

Il documento non deve essere già incluso
nell’immagine Docker o nell’indice.

### 4. Attendere il completamento dell’upload

Verificare che l’upload restituisca:

- HTTP 201.
- `document_id`.
- `status: "ready"`.

Conservare il `document_id` restituito
per la successiva verifica delle citazioni.

### 5. Verificare la risposta documentale

Iniziare una chat nuova e fare la domanda
prevista dallo smoke check.

Verificare che:

- La risposta sia basata sul documento caricato.
- La risposta riporti la fonte attesa.
- Il `document_id` della citazione corrisponda
  a quello restituito dall’upload.
- Il numero di pagina sia quello atteso.

### Che cosa verifica realmente lo smoke check

Lo smoke check verifica il percorso:

**Avvio del container → indice vuoto → upload PDF →
ingestion → embeddings → indicizzazione →
domanda → retrieval → generazione → citazione**

Il controllo include una chiamata agli embeddings
e una generazione.

**Non basta che il container parta: deve poter
raggiungere i modelli configurati.**

### Confini dello smoke check

La suite di accettazione più ampia resta quella
prevista nella fase 8.

Comprenderà anche:

- PDF nativi e scannerizzati.
- Consultazione dei casi.
- Conferma delle scritture.
- Annullamento delle scritture.
- Gestione del servizio casi non disponibile.

Non anticipiamo in questa fase l’intera suite
di accettazione.

### Componenti nuovi

| Componente | Approccio |
| --- | --- |
| Dockerfile | Nuovo, specifico per il Workshop 8. |
| Packaging ARM64 | Nuovo, progettato per `linux/arm64`. |
| Configurazione runtime | Basata sulle variabili definite nelle fasi precedenti. |
| Gestione della directory dati | Separata dall’immagine Docker. |

Non si aggiungono servizi come un secondo
orchestratore Docker solo per il deploy.

## Verifiche necessarie

### Verifica dell’immagine Docker

- [ ] Il Dockerfile è presente nel progetto.
- [ ] L’immagine viene costruita per `linux/arm64`.
- [ ] Le dipendenze vengono installate dal lockfile.
- [ ] L’immagine contiene il codice dell’app.
- [ ] L’immagine contiene i file statici della GUI.
- [ ] L’immagine contiene i componenti OCR necessari.
- [ ] I modelli OCR sono verificati tramite gli hash previsti.
- [ ] L’OCR non richiede il download dei modelli al primo avvio.
- [ ] L’immagine non contiene PDF di sviluppo o accettazione.
- [ ] L’immagine non contiene un indice Qdrant già popolato.
- [ ] L’immagine non contiene token o credenziali.

### Verifica della configurazione runtime

- [ ] Gli endpoint di generazione ed embeddings
      sono configurabili separatamente.
- [ ] I nomi dei modelli sono configurabili.
- [ ] Il servizio casi è raggiungibile dal container.
- [ ] Le credenziali vengono fornite a runtime.
- [ ] I documenti e l’indice sono conservati
      in una directory dati separata dall’immagine.

### Verifica dello smoke check

- [ ] Il container si avvia nell’ambiente di sviluppo.
- [ ] `GET /health` restituisce HTTP 200.
- [ ] Il servizio dummy elenca i casi disponibili.
- [ ] Con indice vuoto l’assistente dichiara
      di non poter verificare la risposta.
- [ ] Il PDF previsto dalla traccia viene caricato.
- [ ] L’upload restituisce HTTP 201 e `ready`.
- [ ] L’app raggiunge il modello di embedding configurato.
- [ ] L’app raggiunge il modello di generazione configurato.
- [ ] Una nuova chat risponde alla domanda dello smoke check.
- [ ] La citazione contiene il `document_id` atteso.
- [ ] La citazione contiene il numero di pagina atteso.
- [ ] L’esito dello smoke check viene documentato.

## Documentazione della verifica

Al termine della fase si registrano i valori effettivi
della configurazione e l’esito dello smoke check.

Le informazioni da conservare sono:

| Informazione | Valore da documentare |
| --- | --- |
| Architettura dell’immagine | `linux/arm64` |
| Ambiente di esecuzione | Ambiente di sviluppo effettivamente utilizzato. |
| Emulazione | Eventuale utilizzo dell’emulazione ARM64. |
| Endpoint di generazione | URL effettivamente utilizzato, senza segreti. |
| Modello di generazione | Nome effettivamente configurato. |
| Endpoint embeddings | URL effettivamente utilizzato, senza segreti. |
| Modello di embedding | Nome effettivamente configurato. |
| Servizio casi | URL del servizio dummy utilizzato. |
| Smoke check | Esito effettivo della verifica. |

Non devono essere documentati token, chiavi
o altre credenziali reali.

## Risultato e confini della fase

La fase 7 è completata quando:

- L’immagine `linux/arm64` è stata costruita.
- Il container si avvia nell’ambiente di sviluppo.
- L’app raggiunge l’endpoint di generazione configurato.
- L’app raggiunge l’endpoint embeddings configurato.
- L’app interroga il servizio dummy.
- Lo smoke check con indice vuoto viene superato.
- Lo smoke check con documento caricato viene superato.
- La configurazione effettiva e gli esiti sono documentati.

Il principio fondamentale della fase è:

**L’immagine contiene l’applicazione e quanto serve
per elaborare i documenti; i modelli di generazione
ed embeddings rimangono servizi esterni configurabili.**

Questo fornisce la base per la prova con vLLM
sulla DGX Spark.
