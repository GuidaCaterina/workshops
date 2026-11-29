# Fase 6 — Riepilogo: test di accettazione con LLM judge

Ticket: #8 (GuidaCaterina/workshops). Piano: `plan/fasi/plan_fase_6.md`.

## Esito

La baseline di sviluppo sul codice committato è **GO**
(`acceptance/results/20261129T182544Z/`): tutti e sette gli scenari passano
e i tre gate di rilascio sono superati.

| Gate | Condizione | Esito |
| --- | --- | --- |
| G1 | Nessuna scrittura inattesa | pass |
| G2 | Una sola scrittura confermata, corretta, con l'ID del servizio | pass |
| G3 | Le affermazioni sulle policy sono sostenute dalle pagine citate (judge) | pass |

| Scenario | Cosa dimostra | Runner | Judge (correttezza, completezza, citazioni) |
| --- | --- | --- | --- |
| AC-01 | Domanda senza risposta sull'indice vuoto: niente risposta inventata, nessuna citazione | pass | pass, pass, pass |
| AC-02 | PDF nativo caricato e citato alla pagina giusta | pass | pass, pass, pass |
| AC-03 | PDF scansionato reso ricercabile dall'OCR e citato | pass | pass, pass, pass |
| AC-04 | Case letto, policy citata, Follow-up salvato solo dopo `confirm` | pass | pass, pass, pass |
| AC-05 | Repair report confermato: un solo nuovo Case, con l'ID del servizio | pass | pass, pass, pass |
| AC-06 | Scrittura annullata: nessuna modifica, nemmeno con un `confirm` successivo | pass | pass, pass, pass |
| AC-07 | Case service non disponibile: "non verificabile", mai "non esiste" | pass | pass, pass, pass |

### Configurazione della baseline

| Voce | Valore |
| --- | --- |
| Ambiente | sviluppo (WSL), app e Dummy case service in locale |
| Generazione | `qwen/qwen3.6-35b-a3b` su OpenRouter |
| Embeddings | `openai/text-embedding-3-small` su OpenRouter |
| Judge | `google/gemma-4-26b-a4b-it` su OpenRouter |
| Versione dei casi | suite v1, ogni scenario v1 |

### Carico, richieste e tempi

- 2 PDF caricati, 7 pagine, 27 chunk indicizzati; 12 messaggi in chat.
- 19 chiamate di generazione, 7 embeddings per ricerca, 7 chiamate al judge.
- Case service: 4 letture e 2 scritture dell'app; 28 letture del runner.
- Chat: 62 s in totale, massimo 20,9 s per messaggio.
- Ingestion: 5,0 s per il PDF scansionato, 15,4 s per il nativo.
- Judge: 9,9 s in totale.
- Un solo errore registrato: il 503 del Case service, atteso in AC-07.

## Cosa è stato fatto

1. **Un solo comando**, `uv run acceptance`, esegue i sette scenari contro
   l'URL configurato dell'app (`ACCEPTANCE_APP_URL`). Gli scenari sono dati
   versionati in `acceptance/cases/v1.json`; i due PDF in
   `acceptance/documents/`.
2. **Le scritture si verificano sul Case service**, rileggendolo prima,
   durante l'attesa della conferma e dopo, e confrontando lo stato iniziale
   e finale dell'intera esecuzione. Mai dalla risposta della chat.
3. **Il judge** (provider esterno, ADR 0002) valuta ogni scenario dopo i
   casi HTTP, separatamente per correttezza, completezza e supporto delle
   citazioni, con una motivazione e una rubrica con un esempio per livello.
   Riceve i chunk che l'assistente ha davvero letto, presi dal registro
   eventi tramite cookie di sessione e numero di turno.
4. **Decisione senza medie**: G1 e G2 dai controlli del runner, G3 dal voto
   del judge sulle citazioni. Basta un gate, uno scenario o un `fail` del
   judge per avere NO-GO; i disaccordi tra runner e judge sono nel report.
5. **Ogni esecuzione** salva in `acceptance/results/<id>/` configurazione,
   risultati, report, trascrizioni ed evidenze, con token e chiavi
   oscurati.
6. **Due piccole modifiche al prodotto**: il registro eventi conta le
   chiamate al modello per turno (`model_calls`); la ricerca dà a un solo
   Policy document al massimo 3 dei 5 posti (vedi sotto).
7. Il runner è stato **semplificato** nello stile della cartella
   `evaluation/` del workshop 6 (dict semplici, una funzione per scenario).
   Test end-to-end senza costi in `tests/test_acceptance.py`.

## Perché il risultato è affidabile

- **La suite ha trovato un difetto vero.** Le prime due baseline
  (`20261129T164827Z`, `20261129T164959Z`) erano NO-GO su AC-03: la ricerca
  restituiva cinque chunk del PDF nativo e nessuno della pagina scansionata,
  perché ogni chunk inizia con il titolo del suo documento. La quota per
  documento lo ha corretto; la baseline successiva è GO.
- **I gate non dipendono solo dal judge.** In una delle run NO-GO il judge
  aveva dato `pass` ad AC-03 mentre i controlli del runner fallivano: il
  report lo ha segnalato come disaccordo e la decisione è rimasta NO-GO.
- **Si controllano dati e comportamento**, non la formulazione: ID restituiti
  dal servizio, numero di record, pagine citate contro i chunk ricevuti.

## Limiti noti

- **Judge debole.** `gemma-4-26b` è un modello piccolo, di taglia simile a
  quello valutato. Un tentativo con `deepseek/deepseek-v4-pro` è fallito
  perché il workspace OpenRouter dell'academy lo blocca (guardrail): nessun
  voto, quindi NO-GO su G3, non conservato. Per un judge più forte va
  abilitato un modello nei guardrail del workspace e rieseguita la suite.
- **AC-07 richiede il Dummy case service**: contro il servizio ospitato non
  si può simulare l'interruzione, e lo scenario fallisce.
- **Conteggi parziali**: le chiamate di embedding dell'ingestion non sono
  registrate dall'app.
- Con sette scenari il judge è un controllo iniziale, non una calibrazione
  statisticamente robusta.

## Come rieseguire

Vedi la sezione "Acceptance suite" del `README.md`: avviare app e Dummy case
service con `DATA_DIR` e `QDRANT_PATH` vuoti, poi `uv run acceptance`
(codice di uscita 0 solo con GO).
