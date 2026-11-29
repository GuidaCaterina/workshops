# Fase 4 — Consultare i casi con un agente

In questa fase l’assistente impara a verificare
**che cosa risulta registrato per una riparazione specifica**.

Finora sa cercare informazioni generali nei PDF;
ora deve anche interrogare il servizio casi dummy via HTTP.

## “Agente” in questa fase: che cosa fa?

L’agente riceve la richiesta del collega e sceglie
quali consultazioni effettuare.

Per esempio, davanti alla domanda:

> Puoi controllare la riparazione e spiegarmi cosa prevede la guida?

L’agente dovrebbe:

1. Individuare il caso corretto.
2. Leggere i dati del caso dal servizio.
3. Cercare nei PDF la guida che serve per la spiegazione.
4. Preparare una risposta distinguendo i dati verificati
   dalle informazioni mancanti.

Il modello decide **quali strumenti di lettura usare**.

È però l’applicazione a eseguire le chiamate HTTP:
il modello non riceve token e non può collegarsi
liberamente a indirizzi arbitrari.

In questa fase gli strumenti sono **solo di lettura**.
La creazione di un caso o di una nota sarà aggiunta
nella fase 5.

## Strumenti da offrire all’agente

L’agente avrà strumenti limitati alle operazioni
previste dal servizio e dal RAG.

| Strumento | Operazione | Funzione |
| --- | --- | --- |
| Elencare i casi | `GET /cases` | Restituisce i casi disponibili. |
| Leggere il dettaglio di un caso | `GET /cases/{case_reference}` | Recupera le informazioni registrate per un caso specifico. |
| Cercare nelle policy | `search_policies` della Fase 3 | Recupera informazioni pertinenti dai PDF caricati. |

### Identificazione del caso

L’elenco restituisce i riferimenti realmente disponibili.

L’app non deve codificare nel prompt riferimenti
di esempio o presumere che siano sempre presenti.

L’agente deve comportarsi nel seguente modo:

- Se il collega fornisce un riferimento, l’agente può
  consultare l’elenco e poi il dettaglio corrispondente.
- Se il collega non fornisce un riferimento utilizzabile,
  l’assistente non deve scegliere un caso a intuito:
  deve chiedere un chiarimento.
- Può usare titolo e stato restituiti dall’elenco
  per aiutare a individuare un caso solo se le informazioni
  identificano chiaramente quello giusto.

## Quali informazioni deve considerare

Il dettaglio di un caso contiene le informazioni
registrate dal servizio:

- Titolo.
- Stato.
- Descrizione.
- Osservazioni.
- Eventuale data di visita.
- Note precedenti.

L’agente deve basare le affermazioni sul caso
su questi dati.

### Distinguere ispezione e completamento

La distinzione centrale è:

- Se nel caso risulta un’ispezione, può dire che
  è stata registrata un’ispezione.
- Non può concludere che la riparazione sia terminata,
  a meno che il caso riporti un esito che lo confermi.

**Un’ispezione registrata non equivale a una
riparazione completata.**

### Gestire informazioni contrastanti

Se il residente riferisce un esito diverso da quello
registrato, la risposta deve conservare la differenza.

Per esempio:

> Il residente riferisce che il problema persiste;
> il sistema riporta un’ispezione, ma non un completamento.

L’agente non deve stabilire chi abbia ragione.

## Come comporre la risposta

Per aiutare il collega a controllare rapidamente
il risultato, la risposta dovrebbe essere breve
e separare tre cose:

| Sezione | Contenuto |
| --- | --- |
| **Confermato** | Cosa risulta dalle chiamate andate a buon fine. |
| **Non verificato o sconosciuto** | Cosa i dati non permettono di stabilire. |
| **Passo successivo suggerito** | Cosa il collega potrebbe controllare o fare. |

### Distinguere le fonti delle informazioni

Le affermazioni sulle indicazioni comunali devono
essere sostenute dai PDF e accompagnate dalle
citazioni della fase 3.

I dati del caso, invece, devono provenire dalla
risposta del servizio casi.

| Tipo di informazione | Fonte |
| --- | --- |
| Indicazioni comunali e procedure generali | PDF caricati, tramite RAG. |
| Stato e dettagli di una riparazione specifica | Servizio casi, tramite HTTP. |
| Informazioni riferite dal residente | Dichiarazioni riportate nella conversazione. |

La risposta dovrebbe rendere chiaro quale fonte
sostiene ciascun punto.

## Errori da trattare in modo distinto

L’assistente deve distinguere il contenuto dei dati
dallo stato del servizio.

| Situazione | Comportamento dell’assistente |
| --- | --- |
| Caso presente | Riferisce i dati letti. |
| Riferimento non trovato (`404`) | Spiega che il servizio non riconosce quel riferimento. |
| Servizio non disponibile (`503`) | Dice che non è riuscito a verificare il caso. |
| Errore di rete o timeout | Come il `503`: dice che non è riuscito a verificare il caso. |
| Risposta incompleta o ambigua | Indica cosa non può concludere e, se necessario, chiede chiarimenti. |

**Un `503` non significa che il caso non esista.**

### Gestione dei fallimenti parziali

Se la lettura del caso riesce ma la ricerca della
policy fallisce, l’assistente deve:

- Conservare l’informazione verificata sul caso.
- Descrivere separatamente il limite documentale.
- Evitare di presentare come verificate informazioni
  che non è riuscito a recuperare.

Il fallimento di una consultazione non deve annullare
le informazioni ottenute correttamente dalle altre.

## Che cosa riutilizzare dal Workshop 7

Il Workshop 7 costituisce il riferimento principale
per l’interazione tra agente e strumenti.

I file più utili sono:

| File | Funzione |
| --- | --- |
| [municipal_tools.py](../../../FAI_Academy_workshop_7_solution/solution/municipal_tools.py) | Mostra come organizzare le chiamate ai servizi in funzioni dedicate all’agente e restituire osservazioni. |
| [investigator.py](../../../FAI_Academy_workshop_7_solution/solution/investigator.py) | Mostra il flusso tra richiesta, strumenti e risposta. |

### Componenti da riutilizzare

Riutilizziamo il codice, adattandolo:

- Il contesto condiviso fra gli strumenti (`InvestigationContext`
  in `municipal_tools.py`), che tiene client HTTP e osservazioni.
- La struttura degli strumenti `@function_tool` che chiamano
  il servizio e restituiscono osservazioni o errori leggibili.
- La traduzione degli errori HTTP (404, 503...) in esiti distinti.
- Il ciclo dell’agente con limite di turni e la separazione tra
  fatti confermati e informazioni sconosciute (`Investigation`
  e `Fact` in `investigator.py`).
  Aggiornamento (ADR 0004): `Investigation` e `Fact` sono stati
  tolti insieme alla chiamata di formattazione; la separazione è
  chiesta all’agente nelle istruzioni e verificata dai test live.

### Componenti da non riutilizzare

Non riutilizziamo direttamente:

- Gli endpoint del Workshop 7, perché quel servizio
  ha un contratto diverso e non coincide con il dummy
  del Workshop 8.
- L’architettura a più agenti, perché per le riparazioni
  è sufficiente un solo agente con strumenti circoscritti.

## Attività della fase

### 1. Creare il client HTTP

Creare un client HTTP che:

- Legga URL e token dalla configurazione.
- Effettui le chiamate al servizio dummy.
- Mantenga le credenziali separate dal modello.

### 2. Implementare gli strumenti di lettura

Implementare gli strumenti per:

- Elencare i casi disponibili.
- Leggere il dettaglio di un caso.
- Restituire risposte ed errori distinguibili.

### 3. Aggiungere gli strumenti all’agente della Fase 3

L’agente ha già lo strumento di ricerca nei documenti;
ora riceve anche i due strumenti di lettura dei casi.

### 4. Preparare le istruzioni dell’agente

Istruire l’agente affinché:

- Utilizzi i dati letti dal servizio casi.
- Utilizzi le fonti recuperate dai documenti.
- Chieda chiarimenti quando il caso non è identificabile.
- Non confonda ispezione e completamento.
- Non inventi informazioni mancanti.

### 5. Comporre la risposta

Restituire una risposta breve, distinguendo:

1. Confermato.
2. Non verificato o sconosciuto.
3. Passo successivo suggerito.

### 6. Registrare le chiamate e gli esiti

Nel registro eventi della Fase 3 (`DATA_DIR/events.jsonl`)
aggiungere, collegati a sessione e turno:

- Le chiamate al servizio casi e il loro esito.
- I record del servizio casi effettivamente restituiti.
- Gli eventuali errori.

Non salvare token nei log e non costruire un sistema
di tracing esteso.

## Verifiche pertinenti

Test automatici leggeri, adattati dai test degli strumenti
del Workshop 7 (`tests/test_tool_boundaries.py`), contro il
servizio dummy della Fase 1.

### Checklist di verifica

- [ ] Una richiesta su un caso produce dati effettivamente
      letti dal servizio.
- [ ] Quando serve, la risposta contiene una citazione
      di policy proveniente dai PDF.
- [ ] Senza un riferimento o informazioni sufficienti,
      l’assistente chiede un chiarimento anziché indovinare.
- [ ] L’assistente distingue un’ispezione registrata
      da una riparazione completata.
- [ ] Quando il servizio casi è indisponibile,
      l’assistente segnala il problema senza dichiarare
      che il caso è inesistente.
- [ ] Le informazioni verificate vengono mantenute
      anche quando un’altra consultazione fallisce.
- [ ] `/code-review` non segnala problemi.

Non aggiungiamo benchmark generali o confronti fra agenti.

## Risultato e confini della fase

La fase 4 è completata quando l’assistente può:

- Scegliere e usare le consultazioni di sola lettura.
- Interrogare il servizio casi tramite HTTP.
- Consultare i PDF tramite RAG.
- Produrre una risposta basata sulle osservazioni reali.
- Distinguere con chiarezza **un dato verificato,
  un dato mancante e un servizio non disponibile**.

### Che cosa non implementiamo ancora

In questa fase **non** implementiamo:

- La creazione di nuovi casi.
- L’aggiunta di note ai casi esistenti.
- Il flusso di proposta e conferma delle scritture.
- L’annullamento delle proposte di scrittura.
