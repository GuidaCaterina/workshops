
# Fase 6 — API HTTP, conversazione e GUI minima

Questa fase collega i componenti realizzati finora all’app che il personale e il test runner useranno. Le funzioni interne del RAG e dell’agente sono già state implementate nelle fasi precedenti e possono comunicare tra loro con normali chiamate Python. In questa fase aggiungiamo gli endpoint HTTP richiesti, che fanno da ingresso all’app per il browser e per il test runner.

Per esempio, il browser invia un PDF a POST /documents o un messaggio a POST /chat; l’app riceve la richiesta e la passa alle funzioni interne appropriate. Il test runner usa gli stessi endpoint per verificare il comportamento senza chiamare direttamente il codice del RAG o dell’agente.

Completiamo questa fase con la gestione del contesto della conversazione e una GUI web semplice per il personale.

## Le interfacce dell’app

L’allegato richiede tre endpoint dell’applicazione:

| Endpoint | Comportamento |
| --- | --- |
| `GET /health` | Restituisce HTTP 200 quando l’app è pronta. |
| `POST /documents` | Riceve un PDF e restituisce `document_id` e `status: "ready"` solo quando il file è ricercabile. |
| `POST /chat` | Riceve un messaggio e restituisce la risposta e le citazioni. |

### Separazione tra app e servizio casi

Il servizio casi dummy gira a un URL separato
e mantiene i propri endpoint `/cases`.

L’app e il dummy sono quindi **due servizi distinti**,
anche se entrambi usano HTTP.

| Componente | Responsabilità |
| --- | --- |
| Browser | Interfaccia grafica utilizzata dal collega. |
| App dell’assistente | Gestione dei documenti, conversazione, RAG e agente. |
| Servizio casi dummy | Lettura e salvataggio dei casi e delle note. |

L’integrazione può essere progressiva: la logica di RAG
e agente viene realizzata prima; in questa fase definiamo
il comportamento finale degli endpoint e li colleghiamo
ai componenti.

Il test di accettazione parlerà con le API HTTP,
come farà durante la presentazione.

## `POST /documents`: caricamento e risposta

La GUI invia il PDF all’endpoint come file multipart.

L’app elabora il file e, soltanto quando ingestion,
embeddings e indicizzazione sono terminate,
risponde HTTP 201 con:

- L’identificativo del documento.
- Lo stato `ready`.

### Esempio di risposta

```json
{
  "document_id": "id-del-documento",
  "status": "ready"
}
```

### Elaborazione sincrona

Poiché il processamento è sincrono, la richiesta
resta in attesa finché:

- Il documento non è interrogabile.
- Oppure l’elaborazione non fallisce.

La GUI mostra l’attesa e poi il risultato.

Il flusso è quindi:

**Selezione PDF → upload → ingestion → embeddings →
indicizzazione → HTTP 201 → documento pronto**

La GUI **non deve dichiarare il file pronto prima
che lo sia davvero**.

## `POST /chat`: messaggi e citazioni

### Formato della richiesta

La richiesta contiene il campo `message`.

Esempio:

```json
{
  "message": "Chi è responsabile di questa riparazione?"
}
```

### Formato della risposta

La risposta deve contenere:

| Campo | Significato |
| --- | --- |
| `reply` | Testo della risposta preparata per il collega. |
| `citations` | Lista delle citazioni, eventualmente vuota. |

La risposta include inoltre l’header `X-Request-ID`, generato
dall’app per collegare la richiesta all’evidenza diagnostica
interna. Non modifica il corpo JSON previsto dal contratto.

Ogni citazione deve indicare:

- Un `document_id`.
- Un numero di pagina intero a partire da 1.

I metadati provengono dai chunk verificati nelle fasi
di ingestion e RAG; non vengono inventati dal modello.

### Esempio di risposta con una fonte

```json
{
  "reply": "La guida assegna la responsabilità ...",
  "citations": [
    {
      "document_id": "id-del-documento",
      "page": 3
    }
  ]
}
```

### Esempio di risposta senza fonti

```json
{
  "reply": "Non posso verificare questa informazione nei documenti disponibili.",
  "citations": []
}
```

Se la risposta non cita alcun documento, `citations`
deve essere `[]`.

L’app non deve costruire una fonte fittizia
per riempire la lista.

## Cookie e continuità della chat

Quando arriva il primo messaggio, l’app assegna
alla chat un identificativo di sessione e lo
restituisce come cookie HTTP.

Il browser conserva il cookie e lo rimanda nelle
richieste successive.

L’app può così recuperare:

- La cronologia della conversazione.
- Il contesto della chat.
- L’eventuale proposta di scrittura in sospeso.

### Comportamento della sessione

| Situazione | Comportamento |
| --- | --- |
| Stesso cookie | Si continua la stessa conversazione. |
| Cookie cancellato o nuova sessione | Si inizia una chat nuova. |
| Messaggio `confirm` | Conferma la proposta in sospeso nella sessione. |
| Messaggio `cancel` | Annulla la proposta in sospeso nella sessione. |

La cronologia non deve essere inviata dal browser
a ogni messaggio se è già conservata sul server.

È sufficiente inviare il messaggio nuovo;
l’app usa il cookie per ritrovare lo stato della chat.

**Il cookie identifica la conversazione:
non deve contenere il token del servizio casi.**

### Iniziare una nuova chat

Per la GUI serve un modo semplice per iniziare
una chat nuova, ossia cancellare la sessione precedente.

Possiamo aggiungere una piccola funzione di reset
gestita dal server, così:

- Il cookie può restare `HttpOnly`.
- La pagina non deve leggerne il valore.
- La conversazione precedente non viene ereditata
  dalla nuova chat.

Questo è un supporto alla GUI.

Per mantenere il cookie `HttpOnly` e permettere al pulsante
“Nuova chat” di azzerare la sessione, aggiungiamo una sola
rotta di supporto: `POST /session/reset`. La rotta elimina
la sessione corrente e restituisce un cookie scaduto.
Non è necessaria ai test runner, che possono cancellare
il cookie dal proprio client.

I test HTTP possono iniziare una chat nuova
cancellando il cookie dal proprio client.

### Conservazione delle conversazioni

Il contenuto delle conversazioni può restare
in memoria durante l’esecuzione dell’app.

Non aggiungiamo un database di chat.

Se l’app si riavvia:

- La cronologia precedente viene persa.
- La conversazione riparte da una sessione nuova.
- Le eventuali proposte in sospeso vengono perse.

**Una proposta in sospeso persa in un riavvio
non deve causare una scrittura.**

## GUI web minima

La pagina riusa la struttura statica della GUI
del Workshop 5, adattandone HTML, CSS e JavaScript
al nuovo flusso.

I riferimenti sono nella
[cartella frontend del Workshop 5](/home/catg/projects/workshops/FAI_Academy_workshop_5_solution/src/municipal_assistant/frontend).

### Funzionalità della GUI

La pagina deve avere soltanto le funzioni necessarie:

1. Selezionare e caricare un PDF.
2. Mostrare l’esito del caricamento e l’ID del documento
   quando è pronto.
3. Inviare messaggi all’assistente e visualizzare
   la risposta.
4. Mostrare le citazioni con ID del documento e pagina.
5. Visualizzare chiaramente una proposta di scrittura
   e offrire conferma o annullamento.
6. Consentire di iniziare una chat nuova.

### Conferma e annullamento

I pulsanti di conferma e annullamento inviano
i rispettivi testi alla chat.

| Pulsante | Messaggio inviato a `POST /chat` |
| --- | --- |
| Conferma | `confirm` |
| Annulla | `cancel` |

Il browser non chiama direttamente il servizio casi
e non conosce il suo token.

### Funzionalità non previste

Non servono:

- Login.
- Ruoli utente.
- Notifiche.
- Dashboard.
- Altre schermate.

La GUI deve rimanere semplice e concentrata
sulle funzionalità richieste dalla consegna.

## Come collegare API e componenti

La struttura deve mantenere distinte le responsabilità.

| Componente | Responsabilità |
| --- | --- |
| API documenti | Riceve il PDF e chiama il servizio di ingestion. |
| API chat | Recupera la sessione e passa il messaggio al componente conversazionale. |
| Componente conversazionale | Gestisce cronologia, RAG, agente e proposte di scrittura. |
| RAG | Recupera le informazioni documentali e produce citazioni verificate. |
| Agente | Sceglie le consultazioni e prepara risposte o proposte. |
| Client del servizio casi | Esegue le chiamate HTTP e aggiunge il token lato server. |
| GUI | Permette al collega di interagire con l’applicazione. |

### Flusso di caricamento dei documenti

1. Il browser invia il PDF a `POST /documents`.
2. L’endpoint chiama il servizio di ingestion.
3. Il servizio estrae il contenuto e prepara i chunk.
4. Vengono generati gli embeddings.
5. I vettori vengono salvati in Qdrant.
6. L’endpoint restituisce `ready` solo al completamento.

### Flusso della conversazione

1. Il browser invia un messaggio a `POST /chat`.
2. L’endpoint recupera la sessione tramite cookie.
3. Il messaggio e la cronologia vengono passati
   al componente conversazionale.
4. Il componente conversazionale usa RAG, letture
   del servizio casi e proposte di scrittura secondo
   il flusso delle fasi precedenti.
5. Il risultato finale viene trasformato nella
   risposta HTTP, includendo solo citazioni verificate.
6. Il browser visualizza la risposta.

### Flusso di conferma di una scrittura

1. L’assistente prepara una proposta.
2. L’app conserva la proposta nella sessione.
3. La GUI mostra i dati esatti da salvare.
4. Il collega conferma oppure annulla.
5. La GUI invia `confirm` oppure `cancel` a `POST /chat`.
6. L’app esegue la scrittura soltanto in caso di conferma.
7. Il risultato viene restituito e visualizzato nella chat.

Il client del servizio casi aggiunge il token
lato server, mai nel browser.

### Ruolo di FastAPI

FastAPI può occuparsi di:

- Definizione delle rotte HTTP.
- Ricezione dei file multipart.
- Gestione dei cookie.
- Restituzione delle risposte HTTP.
- Distribuzione dei file statici della GUI.

La GUI può essere servita dalla stessa app,
così browser e API usano lo stesso indirizzo.

Non serve quindi aggiungere una configurazione CORS.

## Verifiche necessarie

In questa fase verifichiamo solo i requisiti previsti
dalla consegna e necessari per collegare i componenti.

### Verifica delle API HTTP

- [ ] `GET /health` restituisce HTTP 200.
- [ ] Un upload riuscito restituisce HTTP 201,
      `document_id` e `status: "ready"`.
- [ ] Un upload fallito non restituisce `ready`.
- [ ] `POST /chat` restituisce `reply` e `citations`
      nel formato richiesto.
- [ ] Le citazioni contengono ID del documento
      e numero di pagina validi.
- [ ] In assenza di fonti citate, `citations` è `[]`.

### Verifica della conversazione

- [ ] Due messaggi con lo stesso cookie continuano
      la stessa chat.
- [ ] Una chat avviata senza il vecchio cookie
      non eredita il suo contesto.

### Verifica della GUI e delle scritture

- [ ] Il collega può caricare un PDF dalla GUI.
- [ ] La GUI mostra il risultato del caricamento.
- [ ] Il collega può inviare messaggi e leggere le risposte.
- [ ] La GUI mostra le citazioni.
- [ ] La GUI mostra le proposte di scrittura.
- [ ] La conferma funziona attraverso la GUI e l’endpoint.
- [ ] L’annullamento funziona attraverso la GUI e l’endpoint.
- [ ] Nessuna scrittura avviene prima della conferma.
- [ ] È possibile iniziare una chat nuova.

### API non previste

Non aggiungiamo API per:

- Elencare i documenti.
- Rinominare i documenti.
- Eliminare i documenti.

Queste operazioni non sono richieste dalla consegna.

`POST /session/reset` è l’unica rotta di supporto aggiunta
oltre agli endpoint richiesti, ed è usata solo dalla GUI
per iniziare una nuova conversazione.

## Risultato e confini della fase

La fase 6 è completata quando un collega può:

- Aprire la pagina web.
- Caricare un PDF.
- Fare domande con continuità di conversazione.
- Consultare le citazioni.
- Consultare le informazioni registrate nei casi.
- Visualizzare una proposta di scrittura.
- Confermare o annullare la proposta.
- Iniziare una nuova conversazione.

Gli stessi percorsi sono utilizzabili dal comando HTTP
della suite di accettazione.

A questo punto, tutte le funzionalità realizzate
nelle fasi precedenti sono integrate nell’applicazione.
