# Fase 2 — Caricare, elaborare e indicizzare i PDF

In questa fase prepariamo il percorso che permette all’app di
ricevere un PDF, leggerne il contenuto e renderlo ricercabile.

**Non sviluppiamo ancora la risposta conversazionale completa**:
quella appartiene alla fase successiva.

Qui costruiamo la parte che prepara le fonti che l’assistente
consulterà.

## Obiettivo

Dato un PDF caricato tramite `POST /documents`, l’app deve:

1. Assegnargli un identificativo.
2. Estrarne il contenuto, comprese le pagine scannerizzate.
3. Suddividere il contenuto in porzioni adatte alla ricerca.
4. Creare gli embeddings e salvarli nell’indice.
5. Rispondere `ready` solo quando il documento è effettivamente
   interrogabile.

La consegna richiede di poter partire da un indice vuoto e
caricare anche documenti comunali mai visti prima, senza
cambiare codice o preparare un indice in anticipo.

Per sviluppo e test usate i 12 PDF originali, comprese le scansioni, caricandoli uno alla volta: l’app deve creare l’indice partendo da zero, senza dipendere da un indice già pronto. Per l’accettazione dovrà anche poter indicizzare e cercare PDF comunali nuovi, senza modifiche al codice. Dopo l’upload, i documenti devono restare ricercabili anche nelle chat nuove; la traccia non specifica se l’indice debba sopravvivere al riavvio. 

Usiamo Qdrant in modalità locale con il percorso configurato da `QDRANT_PATH`, come nel Workshop 6. I documenti caricati vengono indicizzati a runtime e restano disponibili tra chat diverse. La modalità locale può conservarli dopo il riavvio dell’app, ma questa persistenza non è richiesta dalla traccia né costituisce un gate. Per la prova da indice vuoto si configura una cartella `QDRANT_PATH` vuota: non si usa né si distribuisce un indice precompilato.

## Come funziona, in parole semplici

Un motore vettoriale come Qdrant conserva i contenuti dei
documenti sotto forma di vettori, cioè rappresentazioni
numeriche chiamate **embeddings**.

Quando arriverà una domanda, l’app potrà confrontarla con
questi vettori per trovare i passaggi pertinenti.

Il flusso di questa fase è quindi:

**PDF caricato → estrazione del testo → chunk con fonte e
pagina → embeddings → salvataggio in Qdrant → documento pronto**

Per esempio, una policy può essere composta da pagine
testuali, ma un altro PDF può contenere pagine scansionate
come immagini.

L’app deve poter elaborare entrambi i tipi.

## Che cosa riutilizzare dal Workshop 5

La pipeline documentale del Workshop 5 è il riferimento
principale.

Nel progetto esistente si sviluppa in fasi:

- Ispezione.
- Estrazione nativa.
- OCR.
- Tabelle.
- Normalizzazione.
- Chunking.

Queste parti si trovano nella cartella
[ingestion del Workshop 5](../../../FAI_Academy_workshop_5_solution/src/municipal_assistant/ingestion).

Il riuso consigliato è **esteso per i passaggi di elaborazione
utili**, ma con un nuovo punto di ingresso per ricevere un
PDF alla volta.

La pipeline attuale assume un corpus organizzato con manifest
e annotazioni. Nel Workshop 8, invece, l’utente carica un PDF
a runtime.

Perciò non dobbiamo imporre al nuovo upload di aggiornare
un manifest fisso.

### Componenti da riutilizzare

- Riutilizzare la lettura dei PDF nativi.
- Riutilizzare il routing che individua le pagine o le aree
  da trattare con OCR.
- Riutilizzare l’OCR esistente per i documenti scannerizzati.
- Riutilizzare l’estrazione di tabelle quando serve preservare
  informazioni tabellari.
- Riutilizzare normalizzazione e chunking, mantenendo
  la provenienza.
- Adattare l’orchestrazione affinché parta dal file ricevuto
  dall’endpoint HTTP.

### Componenti da non riutilizzare automaticamente

- Deduplicazione.
- Confronto fra versioni del corpus.
- Baseline di qualità.
- Export governato.

Queste fasi del Workshop 5 servono al progetto didattico
con un insieme di fonti controllato.

Non sono necessarie per indicizzare un PDF appena caricato
e non vanno portate automaticamente nel nuovo flusso.

La documentazione descrive questo processo nel
[README ingestion](../../../FAI_Academy_workshop_5_solution/src/municipal_assistant/ingestion/README.md).

## Passaggi implementativi

### 1. Ricevere il PDF

L’endpoint `POST /documents` riceve un solo PDF come
file multipart.

Dopo aver ricevuto il file:

- Assegna un `document_id` univoco.
- Salva il PDF nell’area dati dell’app.
- Apre il documento e ne controlla le pagine.
- Avvia l’elaborazione.

L’identificativo non deve dipendere dal nome del file.

Due file chiamati, per esempio, `repairs.pdf` potrebbero
avere contenuti diversi: il documento va identificato con
un ID generato dall’app e usato poi nelle citazioni.

### 2. Estrarre il contenuto

Per ogni pagina l’app deve capire come recuperare il testo:

| Tipo di PDF | Caratteristiche | Elaborazione |
| --- | --- | --- |
| PDF nativo | Il testo è già incorporato nel documento. | Estrazione diretta del testo. |
| PDF scannerizzato | La pagina è un’immagine. | Applicazione dell’OCR. |
| PDF misto | Alcune pagine o aree contengono testo nativo, altre immagini. | Combinazione di estrazione nativa e OCR. |

Il Workshop 5 ha già un sistema di ispezione e routing
per distinguere i contenuti.

È preferibile riusare quella logica, evitando di applicare
OCR indiscriminatamente a tutto il PDF quando non serve.

#### Gestione delle tabelle

Le tabelle informative devono restare utilizzabili:
non basta recuperare alcune parole perdendo l’associazione
fra intestazioni e valori.

Questo è un altro motivo per riusare i passaggi di estrazione
e ricostruzione delle tabelle del Workshop 5, quando il
documento le contiene.

### 3. Conservare la provenienza

Ogni elemento estratto deve mantenere almeno:

| Campo | Significato |
| --- | --- |
| `document_id` | Identificativo univoco del documento. |
| Pagina di origine | Numero della pagina, a partire da 1. |
| Testo estratto | Contenuto recuperato dal documento. |
| Metadati aggiuntivi | Eventuali informazioni di sezione o titolo prodotte dalla pipeline. |

La provenienza è necessaria perché il Workshop 8 deve poter
mostrare le fonti delle risposte.

Se l’app conserva solo il testo senza ID e pagina,
in seguito il RAG non potrà costruire citazioni verificabili.

### 4. Creare i chunk

Un **chunk** è una porzione di testo che viene indicizzata
e poi può essere recuperata come evidenza per una domanda.

Il chunking del Workshop 5 è utile perché cerca di mantenere
vicine informazioni correlate e conserva i riferimenti
alle pagine e agli elementi originali.

Questa fase dovrebbe riutilizzare le regole di dimensione
e provenienza esistenti, invece di inventarne di nuove
senza motivo.

Un chunk non deve perdere il collegamento alla pagina
da cui proviene.

Se copre più pagine, la sua provenienza deve rifletterle
tutte, così da restituire citazioni corrette.

### 5. Creare gli embeddings e salvare i vettori

Per ogni chunk l’app richiede un embedding al modello
configurato e salva in Qdrant:

- Il vettore.
- Il testo del chunk.
- Il `document_id`.
- Le pagine e gli altri metadati utili.

#### Riutilizzo dal Workshop 6

Dal Workshop 6 riutilizzeremo:

- Il client Qdrant in modalità locale.
- Il flusso che genera embeddings
  (`scripts/embedding/embedding_comune.py` del Workshop 6:
  trasforma i chunk in vettori e li salva in Qdrant).
- Il flusso che indicizza i documenti.

Nel Workshop 6 questo codice sta in parte fuori dal package
(`scripts/`); nel Workshop 8 lo portiamo dentro
`src/municipal_assistant/`. Non portiamo il reranker né
i confronti fra modelli di embedding.

La differenza importante è che la soluzione del Workshop 6
parte da esportazioni e collezioni già preparate.

Nel Workshop 8, invece, l’indice deve:

- Funzionare anche quando è vuoto.
- Poter ricevere nuovi documenti durante l’esecuzione.

I riferimenti principali del workshop 6 sono:

- [rag.py](../../../FAI_Academy_workshop_6_solution/src/municipal_assistant/rag.py)
- [citations.py](../../../FAI_Academy_workshop_6_solution/src/municipal_assistant/citations.py)

#### Configurazione del modello di embedding

Si configura un solo modello di embedding, separato
dal modello che scrive le risposte.

- **Sviluppo:** `qwen/qwen3-embedding-4b` su OpenRouter,
  lo stesso modello che vLLM servirà alla prova
  (vettori da 2560 dimensioni).
- **Prova finale:** i parametri punteranno agli embeddings
  serviti da vLLM.

> **⚠️ Ripiego temporaneo (29/11/2026):** finché il docente
> non abilita `qwen/qwen3-embedding-4b` sul workspace OpenRouter,
> in sviluppo si usa `openai/text-embedding-3-small`. Il codice
> non cambia. Dettagli e passi per tornare a Qwen nella sezione
> Modelli di [plan.md](../plan.md).

## Quando il documento è `ready`

Il server non deve rispondere `ready` solo perché ha
ricevuto e salvato il PDF.

Deve attendere che:

1. Il documento sia stato letto.
2. Il testo nativo o OCR sia stato estratto.
3. I chunk e la provenienza siano stati preparati.
4. Siano stati generati gli embeddings.
5. I vettori siano stati salvati nell’indice.

Solo a quel punto restituisce **HTTP 201** con
`document_id` e `status: "ready"`.

Questo segue il contratto dell’allegato.

Se l’elaborazione fallisce, l’app non deve dichiarare
pronto il documento.

I dettagli tecnici dell’errore andranno registrati per
la diagnosi e la richiesta HTTP dovrà segnalare il
fallimento, senza restituire uno stato di successo.

### Gestione prudente di un’indicizzazione incompleta

Se l’estrazione o il servizio embeddings falliscono
a metà, non devono restare contenuti parziali che una
ricerca successiva possa presentare come se il documento
fosse pronto.

Un modo semplice per evitarlo è associare al documento
uno stato interno.

| Stato | Significato |
| --- | --- |
| `processing` | Il documento è in corso di elaborazione. |
| `ready` | L’elaborazione e l’indicizzazione sono completate. |
| `failed` | L’elaborazione o l’indicizzazione sono fallite. |

Il retrieval deve poter usare soltanto i chunk dei
documenti con stato `ready`.

L’ID può essere registrato prima dell’elaborazione,
ma non va restituito al client con stato `ready`
fino al completamento.

## Verifica necessaria in questa fase

Test automatici leggeri, come nei Workshop 5–6
(i test di ingestion del Workshop 5 sono il modello):

- [ ] Un PDF nativo viene elaborato da un indice vuoto
      e restituisce `201` con `status: "ready"`.
- [ ] Un PDF scannerizzato viene elaborato da un indice
      vuoto e restituisce `ready`.
- [ ] I dati indicizzati conservano `document_id` e pagina.
- [ ] Se l’elaborazione non termina con successo,
      il PDF non viene dichiarato `ready`.
- [ ] `/code-review` non segnala problemi.

I test che chiamano il modello di embedding vero usano
il marker `live`.

La verifica completa prevista nell’allegato — fare una
domanda, ottenere la risposta e controllare la citazione —
si conclude nella fase 3, quando l’agente sarà in grado
di interrogare l’indice.

## Risultato e confini della fase

La fase 2 è conclusa quando:

- Un PDF caricato per HTTP diventa ricercabile a runtime,
  anche partendo da Qdrant vuoto.
- I chunk conservano le pagine necessarie alle future
  citazioni.

### Che cosa non implementiamo ancora

In questa fase **non** costruiamo ancora:

- La risposta del modello.
- La logica dell’agente.
- Il dialogo sui casi.
- La GUI (Fase 8).
