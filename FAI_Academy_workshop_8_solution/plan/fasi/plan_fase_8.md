# Fase 8 — Pagina web per il personale

Questa fase è **l’ultima per importanza**: la mail dice che
un’interfaccia nel browser è gradita ma non obbligatoria.
I test e la prova usano le API delle fasi 2–5; la pagina web
serve a mostrare il flusso a un collega dello sportello.

La pagina usa gli endpoint esistenti (`POST /documents`, `POST /chat`)
più una piccola rotta di supporto per iniziare una chat nuova.
`POST /chat` espone anche `proposal_pending`, un booleano derivato
dallo stato server della sessione, così la pagina non deduce lo stato
della proposta dal testo della risposta.

## GUI web minima

La pagina riusa la chat web dei Workshop 4–6: una pagina statica
(`static/index.html`, `chat.js`, `chat.css`) che nei workshop
veniva servita da un server della libreria standard Python
(`frontend/web.py`). Nel Workshop 8 gli stessi file statici
vengono serviti da FastAPI e adattati al nuovo flusso.

Riferimento: [frontend del Workshop 6](../../../FAI_Academy_workshop_6_solution/src/municipal_assistant/frontend).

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

## Come la pagina usa le API

La GUI è servita dalla stessa app FastAPI, così browser e API
usano lo stesso indirizzo e non serve configurare CORS.

### Flusso di caricamento dei documenti

1. Il browser invia il PDF a `POST /documents`.
2. La pagina mostra l’attesa: l’elaborazione è sincrona.
3. Solo con HTTP 201 e `status: "ready"` mostra il documento
   come pronto, con il suo ID.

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

## Verifiche necessarie


- [ ] Il collega può caricare un PDF dalla GUI.
- [ ] La GUI mostra il risultato del caricamento.
- [ ] Il collega può inviare messaggi e leggere le risposte.
- [ ] La GUI mostra le citazioni.
- [ ] La GUI mostra le proposte di scrittura.
- [ ] La conferma funziona attraverso la GUI e l’endpoint.
- [ ] L’annullamento funziona attraverso la GUI e l’endpoint.
- [ ] Nessuna scrittura avviene prima della conferma.
- [ ] È possibile iniziare una chat nuova.

- [ ] Il browser non riceve mai il token del servizio casi.
- [ ] `/code-review` non segnala problemi.

## Risultato e confini della fase

La fase 8 è completata quando un collega può, dalla pagina web:

- Caricare un PDF e vedere quando è pronto.
- Fare domande con continuità di conversazione.
- Consultare le citazioni.
- Visualizzare una proposta di scrittura e confermarla o annullarla.
- Iniziare una nuova conversazione.

Se la pagina è pronta prima della prova, va inclusa
nell’immagine Docker della Fase 7.
