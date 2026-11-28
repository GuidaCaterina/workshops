# Fase 1 — Servizio casi dummy

## Che cosa significa “dummy”?

**Dummy** significa “finto” o “simulato”. In questo progetto,
il servizio casi dummy è un piccolo programma di prova che simula
il servizio comunale che sarà disponibile il giorno della presentazione.

Non è un servizio inutile o una risposta finta generata dall’LLM:
è una vera API locale che riceve richieste HTTP e restituisce
o salva dati sintetici. Serve a sviluppare e verificare
l’assistente prima di poter collegare il servizio comunale ufficiale.

L’obiettivo è fare in modo che l’assistente parli con il dummy
nello stesso modo in cui, il giorno della prova, parlerà con
il servizio comunale.

Per questo il dummy deve rispettare lo stesso **contratto**:
gli stessi percorsi, gli stessi dati principali e comportamenti
equivalenti per lettura e scrittura. Tutto questo è specificato nel file PDF allegato alle mail del workshop 8.

## Come si inserisce nel progetto

Il servizio dummy gira separatamente dall’app dell’assistente,
ma sul computer di sviluppo.

Per esempio:

- **Servizio dummy:** espone i casi e riceve le scritture.
- **App dell’assistente:** interroga il dummy tramite HTTP
  e mostra i risultati al collega.
- **Browser:** comunica con l’app, senza chiamare direttamente
  il dummy con credenziali.

L’URL dice all’app a quale server inviare le richieste. In sviluppo può essere, per esempio, http://localhost:8001, cioè il server dummy in esecuzione sul tuo computer. Il giorno della presentazione lo sostituirai con l’indirizzo del servizio ospitato, che ti verrà comunicato. L’URL del dummy è configurato nell’app. In sviluppo punterà al tuo computer; il giorno dell’evento lo si sostituirà con
l’**URL** del servizio ospitato e si configurerà il **token** (è una chiave che il server richiede per autorizzare l’accesso) ricevuto dal team.

## Struttura dei casi

Il contratto distingue tra **riepilogo** e **record completo**.

### Riepilogo del caso

`GET /cases` restituisce un array di riepiloghi, con questi campi:

```json
{
  "case_reference": "HOU-DUMMY-001",
  "title": "Radiatore che non si scalda",
  "status": "repair_pending"
}
```

### Record completo del caso

`GET /cases/{case_reference}` restituisce il caso completo,
che aggiunge i seguenti campi:

| Campo | Significato |
| --- | --- |
| `report` | Descrizione del problema segnalato. |
| `observations` | Lista di osservazioni testuali; può essere vuota. |
| `appointment_date` | Data in formato ISO oppure `null`. |
| `follow_ups` | Lista delle note salvate; può essere vuota. |

### Stati previsti

I soli stati previsti dal contratto sono:

- `reported`: problema segnalato.
- `repair_pending`: riparazione in attesa di completamento.
- `completed`: riparazione completata.

### Esempio di record completo

```json
{
  "case_reference": "HOU-DUMMY-001",
  "title": "Radiatore che non si scalda",
  "status": "repair_pending",
  "report": "Il residente segnala che il radiatore del soggiorno non si scalda.",
  "observations": [
    "È stata effettuata un'ispezione. La riparazione è ancora da completare."
  ],
  "appointment_date": null,
  "follow_ups": []
}
```

### Struttura delle note (follow-up)

Una nota salvata contiene i seguenti campi:

| Campo | Significato |
| --- | --- |
| `follow_up_id` | Identificativo univoco della nota in formato UUID. |
| `case_reference` | Riferimento del caso a cui appartiene la nota. |
| `note` | Testo della nota salvata. |
| `created_at` | Data e ora di creazione in formato ISO. |

### Comportamento delle note

Aggiungere una nota:

- Non cambia lo stato del caso.
- Non prenota una visita.
- Non avvisa nessuno.

**L’aggiunta di una nota registra esclusivamente un’informazione
associata al caso esistente.**


## Dati sintetici da predisporre

Il PDF chiede dati sintetici **ripristinabili** che includano almeno:

- Un caso con un’ispezione registrata ma senza riparazione
  completata (per esempio stato `repair_pending` e
  un’osservazione che segnala la visita di ispezione).
- Un caso con una nota (follow-up) già salvata.
- Un modo per simulare il `503`.

Questo consente di verificare una distinzione centrale
della consegna:

**Un’ispezione registrata non vuol dire che la riparazione
sia stata completata.**

Il dummy può assegnare ai casi un riferimento, ma l’app non deve
basarsi su un riferimento scritto a mano nel codice.

Deve chiamare l’elenco dei casi e scoprire quali riferimenti
sono disponibili.

### Ripristino dei dati

I dati sintetici partono da un file iniziale e si possono
riportare allo stato di partenza, così i test sono ripetibili.
Il modo più semplice è ricaricarli al riavvio del dummy;
si può aggiungere una piccola rotta di reset riservata al dummy,
che non fa parte del contratto del servizio ospitato.

## Operazioni che il dummy deve offrire

| Operazione | Che cosa fa |
| --- | --- |
| `GET /cases` | Restituisce l’elenco dei casi disponibili, con riferimento, titolo e stato. |
| `GET /cases/{case_reference}` | Restituisce i dettagli del caso, incluse osservazioni e note già salvate. |
| `POST /cases` | Crea un caso nuovo a partire da titolo e descrizione, poi restituisce il record creato e il riferimento assegnato. |
| `POST /cases/{case_reference}/follow-ups` | Aggiunge una nota a un caso esistente e restituisce la nota salvata con il suo ID. |

La richiesta di creazione deve contenere solo *title* e *report*. Il servizio assegna *case_reference* e imposta il nuovo caso a *reported*, con *observations* e *follow_ups* vuoti e *appointment_date* a null.

La richiesta per aggiungere una nota deve contenere solo note. Il servizio assegna alla nota il suo *follow_up_id* e *l’ora di creazione*.

### Validazione dei campi
Il servizio rimuove gli spazi iniziali e finali prima di misurare la lunghezza. Dopo questa operazione, i campi devono rispettare questi limiti:

| Campo | Lunghezza minima | Lunghezza massima |
| --- | --- | --- |
| Titolo del caso | 1 carattere | 120 caratteri |
| Descrizione del caso | 1 carattere | 2.000 caratteri |
| Testo della nota | 1 carattere | 1.000 caratteri |

Il servizio assegna i riferimenti dei casi e gli ID delle note.

### Autenticazione

Tutte le richieste al servizio casi, incluse le letture,
inviano il token Bearer nell’header `Authorization`.
Le richieste di scrittura inviano inoltre il corpo JSON
con `Content-Type: application/json`.

Il dummy verifica il token su tutte le rotte e può usare
un token sintetico configurato localmente, così l’app
impara già a inviarlo nel modo previsto.

Il token vero del servizio ospitato verrà configurato
separatamente il giorno della prova.

## Che cosa vuol dire “salvare” in questa fase?

Per questa prova, il dummy può conservare i record in memoria
mentre è in esecuzione.

Quindi, dopo aver creato un caso o una nota, una nuova chiamata
a `GET /cases` o `GET /cases/{case_reference}` deve mostrare
la scrittura.

Non è necessario aggiungere un database solo per il dummy:
la traccia permette al servizio dummy di tenere i casi nella memoria del computer, cioè nella RAM, mentre il programma è acceso, purché il test possa rileggere
le scritture. 

Se il dummy viene riavviato, i dati di prova possono tornare
allo stato iniziale. Questo rende i test più facili da ripetere.

La verifica non si basa solo sul messaggio dell’assistente
che dice “salvato”: il test legge nuovamente il servizio
e controlla che il record esista davvero.

## Errori da simulare e distinguere

Il dummy deve permettere di verificare almeno queste risposte:

| Codice HTTP | Significato |
| --- | --- |
| `401` | Manca il token o non è valido. |
| `404` | Il riferimento del caso non esiste. |
| `422` | La richiesta contiene dati non validi, per esempio una nota vuota. |
| `503` | I dati del servizio sono temporaneamente indisponibili. |

Il `503` è particolarmente importante: significa
“il servizio non è disponibile”, non “il caso non esiste”.

L’assistente dovrà comunicare questa distinzione al collega.

Il dummy deve avere un modo semplice per attivare il `503`
durante una prova, per esempio una modalità di simulazione
controllata da configurazione.

Non occorre introdurre un sistema complesso di guasti programmati.

## Come si collega alla conferma e all’annullamento

In questa fase il dummy fornisce gli endpoint che potranno
effettuare le scritture.

Il flusso di conferma verrà sviluppato nella fase successiva
dedicata alle scritture, ma il servizio deve già permettere
di provarlo:

1. L’assistente mostra una proposta di caso o di nota.
2. Se il collega annulla, l’app non chiama l’endpoint `POST`.
3. Se il collega conferma, l’app invia una sola richiesta al dummy.
4. Il test rilegge i dati e verifica che la scrittura sia presente.

In questo modo si può dimostrare sia che la conferma registra
la proposta corretta, sia che l’annullamento non lascia
alcun record.

## Riutilizzo dai workshop precedenti

Il punto di partenza è il **server del Workshop 7**
(`FAI_Academy_workshop_7_solution/server/workshop_7_server/`).
È un piccolo server FastAPI che legge casi inventati da un file
JSON e li restituisce via HTTP, con modelli Pydantic per i dati,
gestione uniforme degli errori (404, 422, 503) e test HTTP già
scritti (`tests/test_http_acceptance.py`).

Lo si copia e lo si adatta al contratto del PDF
*Latentia Delivery Pack*, che resta la fonte di verità:

| Dal Workshop 7 | Nel Workshop 8 |
| --- | --- |
| Rotte di sola lettura su casi, visite, raccolte rifiuti, avvisi | Solo le quattro rotte del contratto: elenco, dettaglio, nuovo caso, nuova nota |
| Nessuna autenticazione | Token Bearer obbligatorio su tutte le rotte (401) |
| Nessuna scrittura | `POST /cases` e `POST /cases/{case_reference}/follow-ups` con i limiti di lunghezza del PDF |
| 503 legato a casi specifici | Interruttore semplice per simulare il 503 |
| Dati fissi | Dati ripristinabili, con i record richiesti dal PDF |
| Formato delle risposte del Workshop 7 | Campi e codici esatti del PDF (`case_reference`, `follow_ups`, `follow_up_id`, `created_at`...) |

Anche i test HTTP del Workshop 7 si adattano alle nuove rotte.

Il servizio dummy resta un programma separato dall’app.

## Attività operative della fase

1. Copiare il server del Workshop 7 e definire i record sintetici iniziali.
2. Implementare le quattro rotte HTTP del contratto.
3. Implementare validazione dei campi e risposte d’errore previste.
4. Aggiungere il controllo del token Bearer.
5. Aggiungere una modalità semplice per simulare il `503`.
6. Aggiungere il ripristino dei dati iniziali.
7. Avviare il servizio su un indirizzo locale configurabile,
   distinto da quello dell’app dell’assistente.
8. Verificare le operazioni rileggendo i casi e le note salvati.

## Verifica necessaria e criterio di completamento

Test automatici leggeri, adattati dai test HTTP del Workshop 7:

- [ ] Il dummy restituisce i casi iniziali.
- [ ] Il dettaglio mostra osservazioni e note.
- [ ] Un caso creato dopo la richiesta compare nell’elenco.
- [ ] Una nota aggiunta compare rileggendo il caso.
- [ ] I riferimenti sconosciuti producono `404`.
- [ ] Token mancanti o non validi producono `401`.
- [ ] Campi vuoti o troppo lunghi producono `422`.
- [ ] La modalità di guasto restituisce `503` invece di fingere
      che non ci siano casi.
- [ ] Il ripristino riporta i dati allo stato iniziale.
- [ ] `/code-review` non segnala problemi.

La fase è completata quando il servizio dummy funziona
separatamente dall’app e un test HTTP può leggere
e rileggere i dati usando il contratto previsto.

---
## Risultato della fase
Servizio sostitutivo pronto per lo sviluppo, indipendente dall’assistente.
