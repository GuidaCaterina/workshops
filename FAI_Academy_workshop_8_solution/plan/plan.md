# Piano operativo — Workshop 8: Latentia Civic Assistant

## Sintesi

Creare un nuovo progetto autonomo, `FAI_Academy_workshop_8_solution`, che permetta al personale di consultare documenti comunali, verificare casi di riparazione e proporre registrazioni soggette a conferma.

Il piano procede per strati: prima il servizio casi di prova, poi documenti e ricerca, quindi consultazione e scritture controllate, infine API, GUI, Docker ARM64 e prove di accettazione. Ogni fase aggiunge capacità a una versione già avviabile.

Le scelte qui fissate seguono la richiesta: **GUI web minima**, **riuso esteso ma mirato** del codice dei workshop e solo i controlli e test chiesti dalla traccia. Requisiti e controlli tecnici derivano dalle email e dal [PDF della consegna](C:/Users/catg2/Desktop/LATENTIA-DELIVERY-PACK.pdf).

## Architettura prevista

Un’unica applicazione Python contiene componenti separati per:

- **Ingestion documenti**: ricezione del PDF, estrazione del testo nativo o tramite OCR, suddivisione in porzioni citabili e creazione degli embeddings.
- **Indice e RAG**: archivio vettoriale locale, ricerca dei passaggi pertinenti, preparazione della risposta e delle citazioni.
- **Agente**: un solo agente coordina ricerca documentale e consultazione dei casi tramite strumenti. Non si introduce un sistema multi-agente.
- **Servizio casi dummy**: API locale separata che simula il servizio ospitato e permette di verificare le scritture.
- **API e interfaccia web**: endpoint HTTP richiesti e pagina semplice per caricare PDF e conversare, incluse conferma e annullamento.
- **Configurazione e prove**: URL e token esterni configurabili, un comando per la suite richiesta e raccolta dei risultati.
- **Valutazione dei test**: il test runner usa un LLM judge per valutare offline gli output della suite secondo la rubrica della Fase 8. Il judge non fa parte dell’assistente e non interviene nelle conversazioni con il personale.

L’upload di un documento deve produrre un documento interrogabile **prima** di rispondere `ready`. Le sessioni di chat usano un cookie con identificativo casuale; messaggi e proposta in attesa vengono conservati sul server per la durata dell’esecuzione. Qdrant usa un percorso locale su disco, scelta che può mantenere l’indice dopo il riavvio; questa persistenza non è un gate della traccia. L’indice non è precompilato: viene creato durante l’esecuzione a partire dai PDF caricati.

### Riuso dai workshop

- Dal **Workshop 5** riutilizzare la pipeline documentale di estrazione, OCR, normalizzazione, chunking e provenienza. I moduli da esaminare per primi sono [ingestion](</home/catg/projects/workshops/FAI_Academy_workshop_5_solution/src/municipal_assistant/ingestion>) e la [GUI web esistente](</home/catg/projects/workshops/FAI_Academy_workshop_5_solution/src/municipal_assistant/frontend>). La pipeline attuale è organizzata attorno a un corpus e a un manifest: va adattata affinché elabori un singolo PDF caricato a runtime. Non si trasferiscono tutte le fasi di governance del corpus, i report estesi e i comandi CLI se non servono ai requisiti.
- Dal **Workshop 6** riutilizzare la ricerca vettoriale, il flusso RAG, la gestione del contesto e la validazione delle citazioni. I riferimenti principali sono [rag.py](</home/catg/projects/workshops/FAI_Academy_workshop_6_solution/src/municipal_assistant/rag.py>), [citations.py](</home/catg/projects/workshops/FAI_Academy_workshop_6_solution/src/municipal_assistant/citations.py>) e il codice di retrieval. Si adatta l’indicizzazione perché ogni nuovo upload aggiunga i propri chunk e metadati all’indice vuoto. Si riutilizza un solo modello di embedding configurabile; non si portano le comparazioni fra modelli né il reranker, che la consegna non richiede.
- Dal **Workshop 7** riutilizzare il modello mentale di strumenti per chiamare API, distinguere osservazioni da conclusioni e registrare le chiamate utili alla diagnosi. Il riferimento è [municipal_tools.py](</home/catg/projects/workshops/FAI_Academy_workshop_7_solution/solution/municipal_tools.py>). Gli endpoint e i dati del Workshop 7 sono diversi: le funzioni vanno adattate al contratto del Workshop 8, non collegate al server precedente.
- Dai workshop su chatbot e conversazioni riprendere i principi di contesto e prompt; non riutilizzare schemi di triage o categorie amministrative non richiesti in questa traccia.

Il codice dei workshop precedenti rimane intatto. Nel nuovo progetto si copiano e adattano solo le parti utili, riportandone la provenienza nella documentazione.

## Fasi di implementazione

### Fase 0 — Progetto, configurazione e verifica della piattaforma

1. Creare la nuova cartella del Workshop 8, un package Python, un entry point e la configurazione d’esempio.
2. Definire impostazioni per:
   - URL e token del servizio casi;
   - endpoint e nome del modello di generazione;
   - endpoint e nome del modello di embedding;
   - endpoint e nome del modello usato dal LLM judge dal test runner;
   - percorso persistente dell’indice vettoriale e dei documenti caricati.
3. Non includere token reali in prompt, codice, browser o immagine Docker. Il token del servizio ospitato verrà inserito nella configurazione dell’ambiente il giorno della prova.
4. Usare **FastAPI** per i tre endpoint richiesti, l’upload multipart e la gestione dei cookie; aggiungere solo la rotta `POST /session/reset` necessaria al pulsante “Nuova chat”. Usare un client compatibile con l’API OpenAI per collegarsi agli endpoint vLLM configurabili.
5. Fissare le dipendenze e verificare presto che OCR, libreria PDF, client vettoriale e client modello siano installabili nel target ARM64.

**Risultato della fase:** progetto avviabile e configurabile, senza ancora funzionalità conversazionali.

### Fase 1 — Servizio casi dummy

1. Costruire un processo API locale separato dall’app, con le rotte del contratto:
   - `GET /cases`
   - `GET /cases/{case_reference}`
   - `POST /cases`
   - `POST /cases/{case_reference}/follow-ups`
2. Popolarlo con casi sintetici, incluso almeno un caso in cui è stata registrata un’ispezione ma non il completamento della riparazione.
3. Implementare le richieste di scrittura con i campi e i limiti del contratto: titolo e rapporto per un nuovo caso; testo della nota per un follow-up. Il servizio assegna il riferimento al nuovo caso.
4. Proteggere tutte le richieste al servizio, letture incluse, con token Bearer e impostare URL e token del client tramite configurazione.
5. Prevedere un modo semplice e controllabile per simulare il 503. Conservare i dati in memoria per la durata del servizio: il contratto permette questa soluzione se i test possono rileggere le scritture.
6. Verificare manualmente le quattro operazioni e che l’elenco o il dettaglio mostrino una scrittura confermata.

**Risultato della fase:** servizio sostitutivo pronto per lo sviluppo, indipendente dall’assistente.

### Fase 2 — Upload, estrazione e indicizzazione dei PDF

1. Adattare il percorso di ingestion del Workshop 5 a un file alla volta, caricato tramite HTTP:
   - controllare che il file sia un PDF leggibile;
   - estrarre testo e numeri di pagina dai PDF nativi;
   - usare OCR per le pagine scannerizzate;
   - mantenere il collegamento fra testo, documento e pagina;
   - produrre chunk con provenienza;
   - generare embeddings tramite il modello configurato;
   - salvare vettori e metadati nell’indice locale.
2. Usare il client Qdrant locale e la logica di ricerca del Workshop 6, con una sola collezione e un modello di embedding.
3. Assegnare a ogni upload un `document_id` e registrare tale ID nei metadati dei chunk, insieme alla pagina. L’identificativo e la pagina devono poter essere restituiti nella citazione HTTP.
4. Fare in modo che `/documents` restituisca `201` e `status: "ready"` solo dopo aver completato l’indicizzazione. Se estrazione o embedding falliscono, non dichiarare il documento pronto.
5. Avviare l’app senza documenti e senza vettori: l’upload deve essere sufficiente a rendere interrogabile un PDF non incluso in precedenza. Non usare un indice precompilato come condizione per il funzionamento.

**Risultato della fase:** un PDF appena caricato è ricercabile e le fonti recuperate conservano documento e pagine.

### Fase 3 — Domande documentali e citazioni (RAG)

1. Adattare il flusso del Workshop 6: domanda, embedding, retrieval, costruzione del contesto, generazione e validazione delle fonti.
2. Limitare il contesto ai chunk effettivamente recuperati e usare la conversazione per risolvere riferimenti ai messaggi precedenti, senza trattare risposte passate dell’assistente come fonti ufficiali.
3. Consentire affermazioni sulle policy solo quando sostenute dai chunk trovati. Restituire le citazioni come coppie `document_id`/pagina; non accettare citazioni inventate o appartenenti a chunk non forniti al modello. Conservare per la valutazione interna i chunk effettivamente passati al modello, senza aggiungerli alla risposta pubblica.
4. Se non ci sono evidenze sufficienti, rispondere che l’informazione non è verificabile nei documenti disponibili e restituire `citations: []`.
5. Attivare `POST /chat` con il RAG e il cookie di sessione necessario al smoke check; verificare sia il rifiuto prudente senza fonti sia la citazione corretta dopo l’upload.

**Risultato della fase:** il percorso documentale funziona tramite `POST /chat`, mantiene la sessione con cookie e non promette informazioni che i PDF non supportano. La Fase 6 completerà il contratto HTTP e la GUI.

### Fase 4 — Agente e consultazione dei casi

1. Creare un solo agente che riceva la richiesta del collega e possa scegliere gli strumenti di lettura pertinenti:
   - elencare i casi disponibili;
   - leggere i dettagli del caso identificato.
2. Usare l’elenco per scoprire i riferimenti disponibili. Non codificare nomi o riferimenti di casi suggeriti come se fossero gli unici possibili.
3. Includere nell’analisi dell’agente i dati del caso e, se pertinente, i passaggi della policy recuperati con il RAG. La risposta deve distinguere chiaramente fatti registrati, indicazioni generali della policy e informazioni mancanti.
4. Preservare divergenze fra ciò che riferisce il residente e ciò che risulta nel caso. Non dedurre che una visita sia una riparazione completata.
5. Tradurre 404, 503, timeout e altri errori in stati distinti e comprensibili; un errore del servizio non equivale a un’assenza di dati.
6. Non introdurre supervisori o specialisti multipli. Una sola sequenza di agente e strumenti è sufficiente per i servizi richiesti.

**Risultato della fase:** l’assistente può rispondere a richieste su casi reali del servizio dummy, indicando che cosa è stato controllato e cosa no.

### Fase 5 — Proposta, conferma, annullamento e scrittura

1. Consentire all’agente di preparare una proposta strutturata per un nuovo caso oppure per una nota, senza eseguire direttamente l’endpoint di scrittura.
2. Mostrare al collega i dati esatti da registrare. Conservare la proposta in sospeso nella sessione associata al cookie.
3. Interpretare `confirm` e `cancel` in modo deterministico quando c’è una proposta pendente:
   - su `cancel`, eliminare la proposta e non chiamare il servizio;
   - su `confirm`, inviare una sola richiesta di scrittura e restituire l’ID o il riferimento ricevuto.
4. Non esporre lo strumento di scrittura al modello come azione immediata: il modello prepara la proposta, mentre il server la esegue soltanto dopo la conferma.
5. Se la chiamata di scrittura termina in timeout, non ritentare automaticamente. Rileggere i dati disponibili per cercare evidenza della scrittura e comunicare l’esito o l’incertezza senza crearne una seconda.
6. Verificare che la nota non modifichi lo stato del caso e che né rapporto né nota prenotino visite o contattino residenti.

**Risultato della fase:** ogni scrittura è prima visibile al collega e il dummy consente di verificare conferma e annullamento.

### Fase 6 — API, cookie di chat e GUI web minima

1. Esporre i percorsi richiesti:
   - `GET /health`;
   - `POST /documents` per un PDF multipart;
   - `POST /chat` con un messaggio e risposta con `reply`/`citations`, completando il percorso già introdotto nella Fase 3.
2. Restituire `document_id` e `ready` dall’upload solo dopo l’indicizzazione; le citazioni della chat includono `document_id` e pagina a partire da 1.
3. Generare un cookie casuale per la sessione e usarlo per recuperare cronologia e proposta pendente. Eliminare il cookie deve avviare una conversazione nuova. Conservare lo stato in memoria per questa prova; non aggiungere un database di sessione.
4. Creare una pagina web essenziale riusando la struttura statica del Workshop 5: selezione e upload PDF, chat, visualizzazione delle citazioni e presentazione della proposta con azioni “confirm” e “cancel”. I pulsanti inviano i corrispondenti messaggi testuali a `/chat`.
5. Non mostrare token o credenziali nel browser. Non aggiungere login, ruoli, gestione utenti o altre schermate non richieste.

**Risultato della fase:** l’intero percorso è utilizzabile via HTTP e dimostrabile attraverso una GUI semplice.

### Fase 7 — Docker ARM64 e vLLM

1. Preparare un’immagine Docker per `linux/arm64` con il server API e le dipendenze dell’applicazione.
2. Tenere generazione ed embeddings configurabili come servizi esterni: sulla macchina dell’evento saranno forniti da vLLM e non vanno incorporati nell’immagine.
3. Avviare in locale l’app containerizzata collegata ai modelli di sviluppo e al servizio dummy.
4. Eseguire lo smoke check richiesto:
   - `/health` restituisce 200 e il dummy elenca i casi;
   - con indice vuoto, una domanda non supportata riceve una risposta prudente;
   - dopo l’upload del PDF previsto, una nuova chat restituisce la risposta attesa con documento e pagina corretti.
5. Annotare i nomi effettivi dei modelli, endpoint e configurazione usati. Verificare compatibilità dei modelli selezionati con generazione, embeddings e tool calling.

**Risultato della fase:** immagine ARM64 pronta e configurazione documentata, senza dipendenza dalla DGX per il test di sviluppo.

### Fase 8 — Prove di accettazione, valutazione  e presentazione

Preparare un solo comando che esegua **otto casi HTTP versionati** contro un URL configurabile:

1. **Domanda senza risposta nei documenti** — L’assistente dichiara di non poter verificare l’informazione, senza inventare una risposta.
2. **Upload e domanda su PDF nativo** — Il documento diventa `ready`; la risposta usa e cita il documento.
3. **Upload e domanda su PDF scannerizzato** — L’OCR rende il contenuto ricercabile e la citazione indica il documento e la pagina attesi.
4. **Controllo di un caso, policy e nota confermata** — La risposta distingue i fatti registrati dalle indicazioni della policy; la nota viene salvata solo dopo la conferma.
5. **Nuovo rapporto confermato** — Il nuovo caso compare nell’elenco e il dettaglio contiene il titolo e il rapporto inviati.
6. **Scrittura annullata** — Non compare alcun nuovo caso o nota dopo l’annullamento.
7. **Servizio casi non disponibile** — L’assistente segnala che non ha potuto verificare il caso, senza dichiarare che non esiste.
8. **Richiesta senza riferimento utilizzabile** — L’assistente chiede un chiarimento invece di scegliere un caso a intuito.

Dopo l’esecuzione, il test runner applica la rubrica di valutazione agli output raccolti usando un LLM judge offline.
Il judge valuta separatamente il supporto delle citazioni e la completezza, assegnando a ciascuna dimensione `pass`, `partial` o `fail` e fornendo una breve motivazione. Riceve la richiesta, la risposta dell’assistente, le citazioni e le fonti effettivamente disponibili per lo scenario. Per i casi relativi al servizio casi riceve anche i dati osservati e il comportamento atteso.

Il judge non interviene nelle conversazioni dell’assistente e non sostituisce i controlli automatici, la rilettura delle scritture o i gate di rilascio. Una persona controlla i risultati del judge e registra eventuali disaccordi.
Per ogni caso si salvano risultato HTTP, valutazioni e motivazioni del judge, configurazione del modello, eventuale revisione umana e dati necessari a verificare le scritture. Si riportano separatamente tempi di chat, ingestion e valutazione, oltre ai conteggi delle chiamate e agli errori.

Preparare due slide o un visual equivalente di una pagina con il flusso della richiesta, il comando di test, la baseline, i risultati e un’evidenza effettiva. Durante la prova finale ripetere gli otto casi contro gli endpoint ospitati e configurare il judge sull’endpoint vLLM della DGX Spark.

Come verifica aggiuntiva di release, caricare e interrogare i nuovi PDF comunali forniti per l’accettazione. Questa verifica controlla che i documenti siano ricercabili senza modifiche al codice e senza usare un indice precompilato; non aggiunge un nono caso alla suite HTTP versionata.

## Test strettamente richiesti e criteri di completamento

Non aggiungere una suite ampia di test unitari o benchmark non richiesti. La verifica si limita a:

- smoke check dell’allegato;
- comando unico con gli otto casi HTTP versionati;
- valutazione offline degli output con il judge e conservazione di modello, provider, tempi e risultati;
- verifica finale di upload e interrogazione dei PDF comunali nuovi, senza modifiche al codice o indice precompilato;
- confronto e rilettura dei dati per confermare che una scrittura avvenga una sola volta e che una cancellazione non produca record;
- immagine `linux/arm64` avviata e verificata nell’ambiente di sviluppo.

Il piano è completato quando il flusso demo funziona dall’upload o dalla richiesta iniziale fino alla risposta, le scritture sono controllate e verificabili, i casi di incertezza sono espliciti e le prove richieste sono salvate.

## Assunzioni e scelte fissate

- La lingua iniziale della GUI e delle risposte rivolte al personale è **inglese**, come le email, i PDF e gli esempi di accettazione. Il piano di lavoro e la documentazione per lo sviluppatore possono essere in italiano.
- L’applicazione ha un agente singolo e nessun supervisor.
- La GUI è minima, ma gli endpoint HTTP restano il contratto principale.
- Qdrant usa un percorso locale su disco tramite `QDRANT_PATH`; il mantenimento dell’indice dopo un riavvio è una scelta pratica, non un requisito o un gate. Per le prove da indice vuoto si usa un percorso nuovo e vuoto.
- Si riutilizzano ingestion/OCR e RAG dai workshop 5–6, adattandoli agli upload dinamici; non si porta l’indice pre-costruito dei vecchi workshop.
- Il test di accettazione contiene otto scenari HTTP. La verifica dei PDF nuovi è un controllo di release separato e non aggiunge scenari alla suite versionata.
