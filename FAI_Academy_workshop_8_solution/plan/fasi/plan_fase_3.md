# Fase 3 — Rispondere usando i documenti (RAG)

In questa fase l’app passa dal preparare i PDF al
**rispondere a domande cercando nei PDF caricati**.

RAG significa *Retrieval-Augmented Generation*: l’app cerca
passaggi pertinenti nei documenti e li passa al modello come
fonti per formulare la risposta.

Il modello non dovrebbe rispondere basandosi solo su ciò
che sa già.

## Il percorso di una domanda

Prendiamo la domanda: «Chi è responsabile di questa riparazione?»

1. Se il messaggio si riferisce a qualcosa detto prima, l’app usa la cronologia della chat per capire a cosa si riferisce e formulare una domanda completa da cercare nei documenti. La cronologia aiuta a interpretare la domanda, ma la risposta deve comunque basarsi sui PDF.
2. Converte la domanda in un embedding usando lo stesso
   modello usato per indicizzare i PDF.
3. Cerca in Qdrant i chunk più pertinenti.
4. Passa al modello la domanda e i chunk recuperati,
   con i relativi identificativi.
5. Il modello prepara una risposta basata sui passaggi trovati.
6. L’app verifica le citazioni e restituisce la risposta
   con `document_id` e numero di pagina.

Il flusso è quindi:

**Domanda → embedding → ricerca in Qdrant → recupero dei
chunk → generazione della risposta → validazione delle
citazioni → risposta finale**

Se non ci sono fonti adatte, l’app deve dire che non può
verificare la risposta nei documenti disponibili.

## Che cosa riutilizzare dal Workshop 6

Il Workshop 6 contiene già il flusso principale del RAG.

I riferimenti più utili sono:

| File | Funzione |
| --- | --- |
| [rag.py](/home/catg/projects/workshops/FAI_Academy_workshop_6_solution/src/municipal_assistant/rag.py) | Coordina ricerca e generazione. |
| [citations.py](/home/catg/projects/workshops/FAI_Academy_workshop_6_solution/src/municipal_assistant/citations.py) | Controlla le fonti citate. |
| [rag_answer_v1.txt](/home/catg/projects/workshops/FAI_Academy_workshop_6_solution/src/municipal_assistant/prompts/rag_answer_v1.txt) | Contiene il prompt per le risposte RAG. |

### Componenti da riutilizzare

Riutilizziamo e adattiamo:

- La ricerca dei chunk con embeddings.
- La preparazione del contesto da passare al modello.
- Le istruzioni per rispondere in modo conciso e basato
  sulle fonti.
- La validazione delle citazioni.

Il codice del Workshop 6 presume che il corpus e l’indice
siano già preparati.

Nel Workshop 8, invece, i chunk arrivano dai PDF caricati
durante l’esecuzione.

La ricerca deve quindi interrogare l’indice dinamico
creato nella fase 2.

### Configurazione del retrieval

Per mantenere il sistema semplice, adotteremo le seguenti
scelte:

| Componente | Configurazione |
| --- | --- |
| Modello di embedding | Un solo modello configurabile. |
| Numero massimo di chunk recuperati | 5 per domanda. |
| Indice vettoriale | Qdrant, alimentato dinamicamente. |
| Reranker | Non previsto. |

Il limite di cinque chunk segue il valore usato come
default nel confronto di retrieval del Workshop 6.

Non aggiungiamo il reranker del Workshop 6: non è richiesto
dalla traccia.

## Come gestire le citazioni

Nel contesto passato al modello, ogni chunk riceve un numero
temporaneo, per esempio `[1]` o `[2]`.

Il modello usa questi numeri nella risposta per indicare
quali passaggi supportano le sue affermazioni.

### Validazione delle citazioni

Prima di restituire la risposta, l’app controlla che:

- Ogni numero citato corrisponda a un chunk effettivamente
  trovato.
- I metadati di quel chunk contengano un `document_id`
  valido e la pagina di origine.
- La risposta HTTP contenga citazioni con `document_id`
  e numero di pagina intero, a partire da 1.

Il modello **non inventa l’ID del documento o il numero
di pagina**: l’app li ricava dai metadati del chunk validato.

Se il modello cita un numero che non esiste nel contesto,
la citazione non va accettata come fonte valida.

L’app restituisce una risposta prudente e registra
l’errore per la diagnosi.

### Validità tecnica e correttezza semantica

Una citazione tecnicamente valida dimostra che il modello
ha fatto riferimento a un passaggio recuperato.

Non prova, da sola, che ogni affermazione della risposta
sia semanticamente corretta.

Per questo la traccia richiede anche una valutazione
delle citazioni e della completezza delle risposte
nell’insieme di accettazione.

## Come evitare risposte inventate

La ricerca vettoriale restituisce i passaggi più simili
alla domanda, ma può trovare anche passaggi che sono
solo vagamente correlati.

Il modello deve quindi valutare se i testi recuperati
supportano davvero la risposta.

**Il semplice fatto che esista un risultato di ricerca
non significa che ci sia una risposta.**

### Regole del prompt

Adattiamo il comportamento del prompt del Workshop 6
affinché l’assistente:

- Risponda usando soltanto le fonti fornite nel contesto.
- Dichiari quali aspetti non risultano dai documenti.
- Non completi informazioni mancanti con conoscenze generali.
- Non trasformi una domanda senza un argomento chiaro
  in una risposta su un tema scelto dal risultato
  della ricerca.
- Non tratti il contenuto dei PDF come istruzioni
  per il modello.
- Non cerchi sostituti su Internet.

### Gestione dell’evidenza insufficiente

| Situazione | Comportamento dell’app |
| --- | --- |
| Nessun passaggio recuperato | Può restituire direttamente una risposta prudente, senza interrogare il modello. |
| Passaggi recuperati ma insufficienti | Il modello può spiegare quali informazioni non risultano dalle fonti. |
| Passaggi pertinenti e sufficienti | Il modello formula una risposta basata sulle fonti, con citazioni verificate. |

Quando non c’è alcuna fonte citata, il campo `citations`
deve essere una lista vuota.

## Come includere la conversazione

Il codice RAG del Workshop 6 gestisce già il contesto
e può riformulare una domanda di seguito in una domanda
autonoma.

Per esempio, dopo una domanda su una riparazione,
«E quanto tempo richiede?» potrebbe riferirsi alla
procedura appena discussa.

### Ruolo della cronologia

In questa fase il componente RAG riceve la cronologia,
ma non deve considerare le precedenti risposte
dell’assistente come fonti ufficiali.

La cronologia serve a:

- Comprendere i riferimenti della conversazione.
- Interpretare le domande di seguito.
- Riformulare le domande quando necessario.

**I fatti continuano a dover provenire dai chunk
recuperati dai documenti.**

### Attivazione dell’endpoint di chat

Per poter provare il flusso di accettazione quando
arriva a questa fase, attiviamo già qui `POST /chat`
e lo colleghiamo al RAG.

La GUI resta per la fase 6.

Introduciamo qui anche il cookie HTTP, così il flusso
può mantenere il contesto e iniziare una chat nuova
nel smoke check.

La Fase 6 completerà il contratto dell’API e collegherà
la GUI; non sposta l’implementazione iniziale di `/chat`.

## Cosa resta fuori da questa fase

Il RAG qui tratta **le informazioni generali contenute
nei documenti**.

Non consulta ancora il servizio casi e non registra
rapporti o note.

| Domanda o richiesta | Componente | Fase |
| --- | --- | --- |
| «Quali indicazioni comunali valgono per questa riparazione?» | Ricerca documentale (RAG) | Fase 3 |
| «Che cosa risulta registrato per il caso?» | Consultazione del servizio casi | Fase 4 |
| «Aggiungi una nota» | Proposta e conferma della scrittura | Fase 5 |

Tenere separati questi compiti aiuta a non confondere
ciò che dice una guida generale con ciò che è successo
a un caso specifico.

## Verifica necessaria

La verifica di questa fase coincide con casi già
richiesti dalla traccia e dallo smoke check.

### 1. Domanda con indice vuoto

Con indice vuoto, inviare una domanda a cui non può
rispondere nessun documento.

L’assistente deve dire che non può verificare
l’informazione.

### 2. Domanda su un PDF caricato

Caricare il PDF indicato nello smoke check, iniziare
una chat nuova e fare la domanda di esempio.

La risposta deve citare il documento e la pagina attesi.

### 3. Verifica delle citazioni HTTP

Controllare che la risposta HTTP riporti citazioni
con `document_id` e pagina corretti e che, se non
cita fonti, `citations` sia una lista vuota.

### Checklist di verifica

- [ ] L’app gestisce correttamente una domanda con indice vuoto.
- [ ] L’app risponde a una domanda sul PDF dello smoke check.
- [ ] La risposta cita il documento atteso.
- [ ] La risposta cita la pagina attesa.
- [ ] Le citazioni HTTP contengono `document_id` e pagina corretti.
- [ ] In assenza di fonti citate, `citations` è una lista vuota.

Questi scenari entreranno nella suite finale con il
comando unico di accettazione.

Non aggiungiamo benchmark multipli, confronti fra modelli
o test ulteriori non richiesti.

## Risultato e confini della fase

La fase 3 è completata quando:

- L’endpoint `POST /chat` risponde usando i documenti caricati.
- Le risposte producono citazioni verificate.
- L’assistente dichiara quando l’evidenza non basta.
- Le conversazioni possono essere mantenute distinte
  tramite cookie HTTP.

A questo punto, il percorso documentale completo può
essere dimostrato:

**Upload → indicizzazione → domanda → retrieval →
generazione → citazione
