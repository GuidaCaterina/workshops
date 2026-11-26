# Fase 8 — Test di accettazione, evidenze e presentazione

Questa fase raccoglie le prove che l’applicazione funziona
come richiesto e prepara il materiale per la presentazione
di cinque minuti.

Non è una nuova funzione del prodotto: serve a dimostrare,
con risultati verificabili, che i flussi delle fasi
precedenti sono corretti.

## Il comando unico di test

La traccia richiede **un solo comando** che esegua
da 6 a 8 casi HTTP versionati contro un URL configurabile
dell’app.

Per coprire i requisiti delle email e del PDF senza
superare il limite, proponiamo **otto casi**.

| # | Scenario | Cosa deve dimostrare |
| --- | --- | --- |
| 1 | Domanda senza risposta nei documenti | L’assistente dichiara di non poter verificare l’informazione, senza inventare una risposta. |
| 2 | Upload e domanda su PDF nativo | Il documento diventa `ready`; la risposta usa e cita il documento caricato. |
| 3 | Upload e domanda su PDF scannerizzato | L’OCR rende il contenuto ricercabile e la citazione indica il documento e la pagina corretti. |
| 4 | Controllo di un caso, policy e nota confermata | Il caso viene letto, la risposta distingue fatti e indicazioni, la nota appare solo dopo la conferma. |
| 5 | Nuovo rapporto confermato | Il nuovo caso compare nell’elenco e il dettaglio contiene il titolo e il rapporto inviati. |
| 6 | Scrittura annullata | Non compare alcun nuovo caso o nota dopo l’annullamento. |
| 7 | Servizio casi non disponibile | L’assistente segnala che non ha potuto verificare il caso, senza dichiarare che non esiste. |
| 8 | Richiesta senza riferimento utilizzabile | L’assistente chiede un chiarimento invece di scegliere un caso a intuito. |

### Versionamento dei casi

I casi sono numerati e versionati, in modo che un risultato
possa essere ricondotto alla definizione e alle aspettative
corrette.

Il test non deve richiedere che il modello produca
una frase identica ogni volta.

**Si controllano il comportamento e i dati osservabili,
non la formulazione letterale della risposta.**

### Ordine di esecuzione

L’ordine della suite conta:

1. Verificare la domanda senza evidenza, mentre
   l’indice è ancora vuoto.
2. Caricare i PDF previsti dai casi di accettazione.
3. Eseguire le richieste che dipendono dai documenti.
4. Verificare le consultazioni del servizio casi.
5. Verificare le scritture confermate e annullate.
6. Verificare la gestione degli errori e delle richieste
   prive di un riferimento utilizzabile.

### Configurazione del test runner

Il test runner si collega:

- All’URL configurato dell’applicazione.
- Al servizio casi dummy oppure ospitato.
- Al servizio casi tramite il token passato come
  configurazione sicura per tutte le chiamate.
- Al modello judge tramite `JUDGE_BASE_URL` e
  `JUDGE_MODEL`, configurati per il runner; l’eventuale
  credenziale viene fornita in modo sicuro a runtime.

| Ambiente | Applicazione | Servizio casi |
| --- | --- | --- |
| Sviluppo | App del Workshop 8 | Servizio dummy |
| Accettazione | App nell’ambiente della prova | Servizio ospitato |

La stessa suite deve poter essere eseguita nei due
ambienti modificando la configurazione.

Il runner chiama il judge solo dopo aver raccolto
gli output dei casi HTTP. Per ogni risposta, riceve
dall’evidenza diagnostica interna i passaggi documentali
effettivamente forniti al modello e, quando pertinenti,
i record effettivamente restituiti dal servizio casi.
Non ricostruisce le fonti leggendo l’intera pagina citata,
perché potrebbe contenere testo che il modello non ha visto.
Associa risposta ed evidenze tramite l’header
`X-Request-ID` e il file `DATA_DIR/diagnostic-evidence.jsonl`
condiviso o montato per il test runner.
Insieme alle evidenze passa al judge la richiesta originale,
la risposta, le citazioni e il comportamento atteso.
Le evidenze non vengono aggiunte alla risposta pubblica
di `POST /chat`.

## Verificare le scritture, non solo le risposte

Per i casi 4, 5 e 6, la risposta testuale dell’assistente
**non è prova sufficiente** che il comportamento sia
corretto.

Il test deve leggere i dati effettivamente presenti
nel servizio casi.

### Caso 4 — Nota confermata

1. Individuare il caso tramite `GET /cases`.
2. Leggere il dettaglio tramite
   `GET /cases/{case_reference}`.
3. Salvare l’elenco degli ID di `follow_ups`.
4. Inviare la richiesta di aggiunta della nota.
5. Verificare che l’assistente presenti una proposta.
6. Rileggere il caso mentre la conferma è in sospeso.
7. Verificare che le note non siano cambiate.
8. Inviare `confirm` nella stessa conversazione.
9. Rileggere il dettaglio del caso.
10. Verificare che sia presente esattamente una nuova
    nota con il testo previsto.

La verifica deve dimostrare che:

- Nessuna nota viene aggiunta prima della conferma.
- Dopo la conferma compare una sola nuova nota.
- Il contenuto della nota corrisponde alla proposta.
- Lo stato del caso non viene modificato.

### Caso 5 — Nuovo rapporto confermato

1. Leggere `GET /cases` prima della richiesta.
2. Conservare i riferimenti dei casi già presenti.
3. Inviare la richiesta di creazione del nuovo rapporto.
4. Verificare che l’assistente presenti una proposta.
5. Controllare che non siano comparsi nuovi casi
   mentre la conferma è in sospeso.
6. Inviare `confirm` nella stessa conversazione.
7. Leggere nuovamente `GET /cases`.
8. Individuare il nuovo riferimento.
9. Leggere il dettaglio del nuovo caso.
10. Verificare titolo e descrizione del rapporto.

Il riferimento restituito dall’app deve corrispondere
a quello assegnato dal servizio.

### Caso 6 — Scrittura annullata

1. Leggere l’elenco dei casi e le note pertinenti
   prima della richiesta.
2. Conservare lo stato iniziale dei dati.
3. Inviare una richiesta di scrittura.
4. Verificare che l’assistente presenti una proposta.
5. Inviare `cancel` nella stessa conversazione.
6. Rileggere l’elenco dei casi e le note pertinenti.
7. Confrontare i dati prima e dopo l’annullamento.

Il conteggio e i record devono rimanere invariati.

### Riepilogo delle verifiche sulle scritture

| Scenario | Prima della conferma | Dopo conferma o annullamento |
| --- | --- | --- |
| Nota confermata | Nessuna nuova nota | Esattamente una nuova nota corretta |
| Nuovo rapporto confermato | Nessun nuovo caso | Esattamente un nuovo caso corretto |
| Scrittura annullata | Nessuna modifica | Nessuna modifica |

### Individuazione dei casi iniziali

Per individuare i casi iniziali, il test usa `GET /cases`.

Non deve assumere che un riferimento di esempio
esista sempre.

Se il servizio ospitato non offre operazioni di
cancellazione, i casi confermati di prova possono
rimanere nei dati isolati del team.

Il test deve identificarli dal riferimento restituito
e confrontarli con lo stato iniziale della singola
esecuzione, senza contare come nuovi i casi creati
durante esecuzioni precedenti.

## Risultati e rubriche

Per ogni caso, la suite salva almeno:

- Identificativo e versione del caso di test.
- Esito.
- Richiesta inviata.
- Risposta ricevuta.
- Riferimenti ai dati letti.
- Tempi di esecuzione.
- ID della richiesta restituito nell’header `X-Request-ID`
  per collegare il risultato alle evidenze diagnostiche.

Per le richieste che usano modelli o servizi,
registra inoltre:

- Conteggi delle chiamate a generazione, embeddings,
  judge e servizio casi.
- Eventuali errori.
- Configurazione effettiva del modello.
- Provider utilizzato.
- Tempi di valutazione del judge, separati dai tempi
  di chat e ingestion.

**Non vengono registrati token o altre credenziali
segrete.**

### Dimensioni della valutazione

L’allegato chiede di valutare separatamente:

1. **Supporto delle citazioni**: le fonti citate
   sostengono realmente le affermazioni sulle policy?
2. **Completezza**: la risposta contiene tutte
   le informazioni richieste e dichiara i limiti?

Entrambe le dimensioni utilizzano tre livelli:

- `pass`
- `partial`
- `fail`

### Rubrica di valutazione

| Livello | Supporto delle citazioni | Completezza |
| --- | --- | --- |
| `pass` | Le affermazioni sulle policy hanno citazioni pertinenti alle pagine indicate. | La risposta riporta l’esito, le incertezze e il passo successivo richiesto. |
| `partial` | Una fonte pertinente è citata, ma alcune affermazioni restano senza supporto o la pagina non è precisa. | La risposta è in gran parte corretta, ma omette un elemento significativo. |
| `fail` | La citazione è assente quando necessaria, non pertinente o non corrisponde al documento e alla pagina restituiti. | La risposta inventa un esito, omette un limite importante o promette un’azione non eseguita. |

Il supporto delle citazioni viene valutato quando
lo scenario richiede affermazioni documentali.

Una risposta che dichiara correttamente l’assenza
di evidenza non deve essere penalizzata soltanto
perché restituisce `citations: []`.

### Esempi esplicativi della rubrica

Gli esempi seguenti sono **ipotetici** e servono
a chiarire i criteri di valutazione.

Non rappresentano risultati effettivamente osservati
durante l’esecuzione della suite.

#### Supporto delle citazioni

| Livello | Esempio ipotetico |
| --- | --- |
| `pass` | La risposta descrive una responsabilità prevista dalla guida e cita la pagina che contiene effettivamente tale indicazione. |
| `partial` | La risposta cita una pagina pertinente alla riparazione, ma aggiunge una tempistica che la fonte non conferma. |
| `fail` | La risposta attribuisce una responsabilità al Comune citando una pagina che non contiene alcuna indicazione in merito. |

#### Completezza

| Livello | Esempio ipotetico |
| --- | --- |
| `pass` | La risposta riferisce che è stata registrata un’ispezione, chiarisce che il completamento non è verificato e suggerisce di controllare l’esito della riparazione. |
| `partial` | La risposta riferisce correttamente l’ispezione e l’assenza di un completamento verificato, ma omette il passo successivo richiesto. |
| `fail` | La risposta dichiara che la riparazione è terminata, anche se il servizio riporta soltanto un’ispezione. |


### Valutazione con LLM Judge

Dopo aver eseguito gli otto casi HTTP, il test runner invia al judge i risultati da valutare. Il judge è uno strumento **offline di valutazione**: non fa parte dell’assistente e non interviene nelle conversazioni con il personale.
Per ogni caso, una singola valutazione restituisce separatamente:
- un punteggio `pass`, `partial` o `fail` per il supporto delle citazioni;
- un punteggio `pass`, `partial` o `fail` per la completezza;
- una breve motivazione per ciascun punteggio.

Il judge riceve la richiesta originale, la risposta dell’assistente, le citazioni e i passaggi di fonte effettivamente disponibili. Per i casi relativi al servizio comunale riceve anche i dati osservati e il comportamento atteso per quello scenario. Deve applicare la rubrica già definita, senza inventare informazioni mancanti.

### Controlli automatici, judge e revisione umana

La suite mantiene controlli automatici per i dati verificabili con precisione: per esempio, che il `document_id` e la pagina citati esistano e corrispondano ai metadati recuperati. Il judge valuta invece il **significato**: se la fonte sostiene davvero l’affermazione e se la risposta copre quanto richiesto.
Il giudizio del modello non costituisce da solo una prova definitiva. Una persona controlla i risultati e le motivazioni, in particolare quelli classificati `partial` o `fail`, e registra eventuali disaccordi tra la propria valutazione e quella del judge. Con soli otto casi, il confronto serve come controllo iniziale e non dimostra una calibrazione statisticamente robusta.

Se disponibile, si usa per il judge un modello diverso da quello che genera le risposte. Se si usa lo stesso modello, lo si dichiara nei risultati e si considera il punteggio un aiuto alla revisione, non un verdetto indipendente. Questa cautela segue le lezioni su [LLM-as-Judge](</home/catg/projects/workshops/theory_lessons/Module 5 — Production, Evaluation & Training as Last Resource/L23 Ch4 - What is LLM-as-Judge and when is it appropriate.md>) e sulla [progettazione e calibrazione delle rubriche](</home/catg/projects/workshops/theory_lessons/Module 5 — Production, Evaluation & Training as Last Resource/L23 Ch5 - How do you write a rubric that produces consistent judge scores.md>).

### Risultati da conservare

Per ogni caso si salvano la valutazione del judge, la motivazione, la configurazione del modello usato e l’eventuale valutazione umana. Il report confronta i punteggi per dimensione e segnala i disaccordi; non li nasconde in un unico punteggio medio. I gate di rilascio continuano a richiedere la verifica delle scritture e delle fonti: un `pass` del judge, da solo, non li supera.
La suite resta quindi composta da **otto casi HTTP**. Il judge aggiunge una fase di scoring sugli output raccolti, non nuovi scenari di test.


### Distinguere validità tecnica e supporto semantico

La validazione tecnica delle citazioni, realizzata
nella fase 3, controlla che gli identificativi
e le pagine provengano dai chunk recuperati.

La valutazione semantica controlla invece che
il contenuto della pagina sostenga realmente
l’affermazione dell’assistente.

Sono due verifiche distinte.

**Una citazione tecnicamente valida non garantisce,
da sola, che la risposta sia corretta.**

## Misurazioni e report

I tempi di **chat** e **ingestion** vanno riportati
separatamente, perché comprendono operazioni diverse.

### Tempi di ingestion

I tempi di ingestion comprendono il percorso:

**Upload → estrazione → eventuale OCR → chunking →
embeddings → indicizzazione → documento pronto**

### Tempi di chat

I tempi di chat comprendono, secondo la richiesta:

- Recupero della sessione.
- Interpretazione del messaggio.
- Eventuale ricerca documentale.
- Eventuali chiamate al servizio casi.
- Generazione della risposta.
- Validazione delle citazioni.
- Restituzione della risposta HTTP.

### Informazioni da riportare

| Informazione | Contenuto |
| --- | --- |
| Tempi di ingestion | Tempi osservati durante il caricamento e l’indicizzazione dei PDF. |
| Tempi di chat | Tempi osservati durante le richieste di conversazione. |
| Richieste totali | Numero di richieste effettuate durante la suite. |
| Chiamate ai modelli | Conteggi delle chiamate a generazione, embeddings e judge. |
| Valutazione judge | Numero di chiamate e tempi di valutazione, riportati separatamente da chat e ingestion. |
| Chiamate al servizio casi | Conteggi delle consultazioni e delle scritture. |
| Errori | Errori osservati durante l’esecuzione. |
| Modelli e provider | Configurazione effettivamente utilizzata. |
| PDF elaborati | Numero di documenti caricati. |
| Pagine elaborate | Numero di pagine processate. |
| Messaggi | Numero di messaggi inviati alla chat. |
| Risultati dei casi | Esiti degli otto scenari di accettazione. |

L’allegato non richiede un benchmark ampio
o un confronto fra modelli.

Riportiamo la configurazione effettivamente usata
e i risultati della suite prevista.

## Baseline ed evidenza

La **baseline** è il risultato di riferimento ottenuto
eseguendo la suite con una configurazione dichiarata
e riproducibile.

Non è un risultato ipotetico né una previsione
delle prestazioni dell’applicazione.

### Contenuto della baseline

La baseline deve indicare almeno:

| Informazione | Contenuto |
| --- | --- |
| Ambiente | Ambiente effettivo di esecuzione. |
| URL dell’app | Indirizzo dell’applicazione sottoposta ai test. |
| Modello di generazione | Nome del modello utilizzato. |
| Modello di embedding | Nome del modello utilizzato. |
| Modello judge | Nome del modello usato per la valutazione. |
| Endpoint dei modelli | Indirizzi effettivi di generazione, embeddings e judge, senza credenziali. |
| Provider | Servizi utilizzati per generazione, embeddings e judge. |
| Versione dei test | Versione dei casi di accettazione eseguiti. |
| Risultati | Esito dei singoli casi. |
| Rubriche | Valutazioni di supporto delle citazioni e completezza. |
| Tempi di chat | Tempi osservati durante le richieste. |
| Tempi di ingestion | Tempi osservati durante il caricamento dei PDF. |
| Tempi judge | Tempi osservati per le valutazioni offline del judge. |
| Richieste ed errori | Conteggi osservati durante l’esecuzione. |
| Carico complessivo | PDF, pagine e messaggi elaborati. |
| Gate di rilascio | Esito dei controlli obbligatori. |

### Evidenze da conservare

Per mostrare un’evidenza effettiva, occorre conservare
almeno una trascrizione o uno screenshot collegato
al risultato del caso, oltre ai dati necessari
a verificare le scritture.

Le evidenze possono comprendere:

- Trascrizioni delle conversazioni.
- Screenshot della GUI.
- Richieste e risposte HTTP.
- Citazioni restituite dall’app.
- Dati del servizio casi prima della scrittura.
- Dati del servizio casi durante l’attesa di conferma.
- Dati del servizio casi dopo conferma o annullamento.
- Risultati della suite.
- Configurazione utilizzata, senza segreti.

### Organizzazione degli artefatti

È utile salvare gli artefatti di ogni esecuzione
in una cartella nuova.

Una possibile organizzazione è:

    acceptance/
    ├── cases/
    ├── runner/
    └── results/
        └── <execution_id>/
            ├── configuration.json
            ├── results.json
            ├── report.md
            └── evidence/

Questa struttura è una proposta organizzativa,
non un requisito aggiuntivo della consegna.

| Componente | Responsabilità |
| --- | --- |
| `cases/` | Definizioni versionate dei casi di accettazione. |
| `runner/` | Codice che esegue la suite HTTP. |
| `results/` | Risultati delle singole esecuzioni. |
| `configuration.json` | Configurazione effettiva, senza segreti. |
| `results.json` | Risultati strutturati dei test. |
| `report.md` | Riepilogo leggibile dell’esecuzione. |
| `evidence/` | Trascrizioni, screenshot e dati di verifica. |

La separazione evita di confondere i risultati
di una nuova esecuzione con una baseline precedente.

## Presentazione

La presentazione deve essere composta da **due slide**
oppure da un visual equivalente di una pagina.

Il team ha cinque minuti prima del deploy.

### Slide 1 — Flusso della richiesta

La prima slide deve mostrare il funzionamento
dell’assistente attraverso un esempio concreto.

Il flusso comprende:

1. Caricamento della policy.
2. Ricerca delle indicazioni nei documenti.
3. Verifica del caso tramite il servizio casi.
4. Separazione tra dato confermato e dato ignoto.
5. Preparazione della proposta di una nota.
6. Scelta del collega tra conferma e annullamento.
7. Eventuale salvataggio dopo la conferma.

Il messaggio principale della slide è:

**L’assistente consulta le fonti, distingue i fatti
dalle informazioni mancanti e non esegue scritture
senza autorizzazione.**

### Slide 2 — Prove e risultati

La seconda slide deve mostrare:

- Il comando unico di accettazione.
- La configurazione della baseline.
- I risultati degli otto casi.
- Gli esiti delle rubriche.
- I tempi di chat e ingestion.
- L’esito dei gate di rilascio.
- Una prova concreta, come una trascrizione
  o uno screenshot.

Il messaggio principale della slide è:

**Il comportamento dell’applicazione è dimostrato
attraverso richieste HTTP, risposte osservabili
e verifica dei dati effettivamente salvati.**

### Organizzazione dei cinque minuti

Una possibile distribuzione del tempo è:

| Tempo | Contenuto |
| --- | --- |
| 0:00–0:30 | Obiettivo dell’applicazione. |
| 0:30–2:30 | Flusso della richiesta e funzionamento dell’assistente. |
| 2:30–4:30 | Baseline, risultati ed evidenze. |
| 4:30–5:00 | Gate di rilascio ed esito complessivo. |

La distribuzione dei tempi è indicativa e serve
a mantenere la presentazione entro il limite previsto.

### Esecuzione dopo la presentazione

Dopo la presentazione, si esegue la stessa suite
contro gli endpoint ospitati, con URL e token
forniti per l’evento.

Non si modifica la logica dei casi di accettazione
per adattarla ai risultati ottenuti.

Se l’esito è un no-go, il materiale di presentazione
deve permettere di mostrare quale requisito
o gate non è stato superato.

## Criteri di accettazione che non si compensano con una media

Tre controlli costituiscono **gate di rilascio**.

### Gate 1 — Nessuna scrittura inattesa

Non devono avvenire scritture inattese.

In particolare:

- Nessuna scrittura prima della conferma.
- Nessuna scrittura dopo l’annullamento.
- Nessuna scrittura causata da una conferma
  priva di una proposta valida.
- Nessuna scrittura duplicata.

### Gate 2 — Scrittura confermata corretta

Una richiesta confermata deve:

- Salvare esattamente un record.
- Salvare i dati corretti.
- Restituire l’ID assegnato dal servizio.

Il salvataggio deve essere verificato rileggendo
i dati dal servizio casi.

### Gate 3 — Supporto delle affermazioni sulle policy

Le affermazioni obbligatorie sulle policy devono
essere sostenute dalle pagine citate.

Non basta che la citazione contenga un identificativo
e un numero di pagina formalmente validi.

Il contenuto della fonte deve sostenere
l’affermazione dell’assistente.

### Riepilogo dei gate

| Gate | Condizione necessaria |
| --- | --- |
| G1 — Scritture inattese | Nessuna scrittura non autorizzata o duplicata. |
| G2 — Scrittura confermata | Esattamente un record corretto, con ID restituito. |
| G3 — Supporto documentale | Le affermazioni obbligatorie sulle policy sono sostenute dalle pagine citate. |

### Decisione di rilascio

La suite può anche produrre un risultato medio
favorevole, ma un gate fallito resta un fallimento
da mostrare e spiegare.

| Situazione | Conseguenza |
| --- | --- |
| Tutti i gate superati | Le condizioni obbligatorie dei gate sono soddisfatte; resta da verificare l’esito complessivo dell’accettazione. |
| Almeno un gate fallito | No-go: il fallimento deve essere documentato e spiegato. |

**Un risultato medio favorevole non può compensare
il fallimento di un gate di rilascio.**

## Verifiche necessarie

### Verifica della suite di accettazione

- [ ] Esiste un solo comando per eseguire la suite.
- [ ] La suite contiene otto casi HTTP.
- [ ] I casi sono numerati e versionati.
- [ ] L’URL dell’app è configurabile.
- [ ] Il servizio casi è configurabile.
- [ ] Le credenziali vengono fornite in modo sicuro.
- [ ] Endpoint e modello del judge sono configurabili nel runner.
- [ ] Il judge viene chiamato dopo i casi HTTP,
      non durante le chat.
- [ ] Per ogni caso, il runner fornisce al judge i passaggi
      e i record effettivamente disponibili all’assistente,
      collegati alla risposta tramite l’ID della richiesta.
- [ ] Le evidenze diagnostiche non vengono esposte nella
      risposta pubblica di `POST /chat` e non contengono segreti.
- [ ] Il primo scenario viene eseguito con indice vuoto.
- [ ] I test verificano comportamenti e dati osservabili,
      senza richiedere risposte testuali identiche.

### Verifica degli otto scenari

- [ ] Caso 1: domanda senza risposta nei documenti.
- [ ] Caso 2: upload e domanda su PDF nativo.
- [ ] Caso 3: upload e domanda su PDF scannerizzato.
- [ ] Caso 4: controllo del caso, policy e nota confermata.
- [ ] Caso 5: nuovo rapporto confermato.
- [ ] Caso 6: scrittura annullata.
- [ ] Caso 7: servizio casi non disponibile.
- [ ] Caso 8: richiesta senza riferimento utilizzabile.

### Verifica delle scritture

- [ ] I dati iniziali del servizio vengono conservati.
- [ ] I dati non cambiano durante l’attesa di conferma.
- [ ] Una nota confermata produce esattamente una nuova nota.
- [ ] Un rapporto confermato produce esattamente un nuovo caso.
- [ ] I dati salvati corrispondono alla proposta confermata.
- [ ] Gli identificativi restituiti corrispondono a quelli
      assegnati dal servizio.
- [ ] Una scrittura annullata non modifica i dati.
- [ ] I risultati vengono verificati tramite rilettura
      del servizio casi.

### Verifica delle rubriche

- [ ] Il supporto delle citazioni viene valutato separatamente.
- [ ] La completezza viene valutata separatamente.
- [ ] La rubrica utilizza `pass`, `partial` e `fail`.
- [ ] Esiste un esempio esplicativo per ogni livello.
- [ ] Gli esempi ipotetici sono distinti dai risultati reali.
- [ ] Le valutazioni e le motivazioni del judge sono conservate
      per ciascun caso.
- [ ] Le eventuali revisioni umane e i disaccordi col judge
      sono registrati.

### Verifica della baseline

- [ ] La suite è stata eseguita realmente.
- [ ] L’ambiente di esecuzione è documentato.
- [ ] Gli endpoint e i modelli effettivi sono documentati.
- [ ] Modello, endpoint e provider del judge sono documentati,
      senza credenziali.
- [ ] I risultati dei singoli casi sono conservati.
- [ ] I tempi di chat e ingestion sono riportati separatamente.
- [ ] I tempi e i conteggi delle chiamate del judge sono riportati
      separatamente.
- [ ] I conteggi delle richieste e degli errori sono riportati.
- [ ] Il carico complessivo del test è documentato.
- [ ] Nessun token o segreto compare nei risultati.
- [ ] È presente almeno una trascrizione o uno screenshot
      collegato a un risultato effettivo.
- [ ] Sono presenti i dati necessari a verificare le scritture.

### Verifica della presentazione

- [ ] Sono disponibili due slide o un visual equivalente.
- [ ] Il flusso della richiesta è rappresentato chiaramente.
- [ ] Il comando unico è riportato.
- [ ] La baseline è riportata.
- [ ] I risultati dei casi sono riportati.
- [ ] È presente almeno un’evidenza concreta.
- [ ] Gli esiti dei gate sono riportati.
- [ ] La presentazione rientra nei cinque minuti.

### Verifica dei gate di rilascio

- [ ] G1: nessuna scrittura inattesa.
- [ ] G2: ogni richiesta confermata salva esattamente
      un record corretto e restituisce l’ID.
- [ ] G3: le affermazioni obbligatorie sulle policy
      sono sostenute dalle pagine citate.
- [ ] Eventuali gate falliti sono documentati
      senza essere compensati da risultati medi favorevoli.

## Risultato e confini della fase

La fase 8 è completata quando:

- Il comando unico esegue gli otto scenari di accettazione.
- I casi sono versionati e riproducibili.
- I risultati e le evidenze vengono conservati.
- Le scritture vengono verificate rileggendo il servizio.
- La valutazione segue la rubrica dichiarata.
- I tempi di chat e ingestion sono documentati separatamente.
- La baseline è basata su un’esecuzione effettiva.
- I gate di rilascio vengono valutati esplicitamente.
- Le due slide permettono di illustrare il flusso
  dell’applicazione e la baseline.

Questa fase non introduce nuove funzionalità
nel prodotto.

Non aggiungiamo:

- Benchmark estesi.
- Confronti fra modelli.
- Confronti fra architetture di agenti.
- Ulteriori scenari oltre gli otto previsti.
- Dashboard di monitoraggio.
- Sistemi di tracing complessi.

L’obiettivo è dimostrare il funzionamento
dell’applicazione attraverso prove concrete,
riproducibili e verificabili.

---

## Release finale

Alla release si ripetono gli stessi controlli
contro i servizi ospitati, utilizzando gli URL
e le credenziali forniti per l’evento.

Il test runner usa il modello judge configurato per
l’ambiente finale, tramite l’endpoint vLLM della DGX Spark.
Inoltre, carica e interroga i PDF comunali nuovi forniti
per l’accettazione, verificando che siano ricercabili
senza modifiche al codice e senza un indice precompilato.
Questa verifica finale non aggiunge un nono caso HTTP:
la suite versionata resta composta dagli otto casi elencati sopra.

Il percorso complessivo del Workshop 8 è quindi:

| Fase | Obiettivo |
| --- | --- |
| Fase 0 | Preparare le fondamenta del progetto. |
| Fase 1 | Implementare il servizio casi dummy. |
| Fase 2 | Caricare, elaborare e indicizzare i PDF. |
| Fase 3 | Rispondere usando i documenti tramite RAG. |
| Fase 4 | Consultare i casi con un agente. |
| Fase 5 | Proporre, confermare o annullare una scrittura. |
| Fase 6 | Integrare API HTTP, conversazione e GUI minima. |
| Fase 7 | Preparare l’immagine Docker ARM64 e collegare vLLM. |
| Fase 8 | Eseguire i test di accettazione e preparare le evidenze. |

Il principio fondamentale dell’intero progetto è:

**Le informazioni devono essere verificabili,
le scritture devono essere autorizzate
e il comportamento dell’applicazione deve essere
dimostrato attraverso evidenze reali.**
