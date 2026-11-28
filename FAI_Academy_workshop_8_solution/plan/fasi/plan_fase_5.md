# Fase 5 — Proporre, confermare o annullare una scrittura

In questa fase l’assistente può **preparare** un nuovo rapporto
di riparazione o una nota per un caso esistente.

Può però inviarli al servizio casi soltanto dopo una conferma
esplicita del collega.

Questa separazione è il punto essenziale della fase:

**Il modello prepara una proposta; è l’applicazione che decide
quando eseguirla.**

## Le due scritture previste

| Operazione | Endpoint | Funzione |
| --- | --- | --- |
| Creare un caso | `POST /cases` | Riceve un titolo e una descrizione del problema. Genera il riferimento del caso e lo restituisce. |
| Aggiungere una nota | `POST /cases/{case_reference}/follow-ups` | Riceve il riferimento di un caso esistente e il testo della nota. |

### Validazione dei campi

L’app deve rispettare i limiti del contratto:

| Campo | Lunghezza minima | Lunghezza massima |
| --- | --- | --- |
| Titolo | 1 carattere | 120 caratteri |
| Descrizione | 1 carattere | 2.000 caratteri |
| Nota | 1 carattere | 1.000 caratteri |

Questi campi vengono validati anche dall’app prima della
conferma, così da poter chiedere una correzione senza inviare
una richiesta che il servizio rifiuterebbe.

### Limiti delle operazioni di scrittura

Una scrittura non deve mai:

- Prenotare una visita.
- Contattare il residente.
- Chiudere il caso.

Inoltre, l’aggiunta di una nota **non deve cambiare
lo stato del caso**.

## Flusso con conferma

Prendiamo come esempio un residente che segnala che
il cancello di casa non si chiude.

1. Il collega chiede di registrare il problema.
2. L’assistente raccoglie le informazioni necessarie:
   - Per un nuovo caso, titolo e descrizione.
   - Per una nota, riferimento del caso e testo da aggiungere.
3. L’app mostra una proposta con i campi esatti da salvare
   e chiede se il collega vuole confermare o annullare.
4. Finché la proposta è in attesa, non viene effettuata
   alcuna chiamata di scrittura al servizio casi.
5. Se il collega conferma, l’app invia una sola richiesta
   di scrittura e mostra il risultato restituito dal servizio.
6. Se il collega annulla, l’app elimina la proposta
   e non invia alcuna richiesta di scrittura.

Il flusso è quindi:

**Richiesta → raccolta delle informazioni → validazione →
proposta → conferma o annullamento**

### Conferma e annullamento tramite chat

L’API considera conferma e annullamento come messaggi testuali
(la GUI della Fase 8 potrà offrire due pulsanti che li inviano).

| Azione | Messaggio | Comportamento |
| --- | --- | --- |
| Conferma | `confirm` | Esegue la scrittura proposta. |
| Annullamento | `cancel` | Elimina la proposta senza effettuare scritture. |

Il riconoscimento di `confirm` e `cancel` è deterministico:
lo fa l’app, non il modello.

## La proposta deve essere precisa e legata alla conversazione

La proposta va conservata lato server nella sessione
associata al cookie della chat.

Quando arriva `confirm`, l’app recupera quella proposta
e invia **quei dati esatti**.

Non deve chiedere al modello di ricostruirli, perché
potrebbe cambiare il titolo o il contenuto della nota.

### Gestione dello stato della proposta

L’app deve gestire questi casi in modo semplice
e prevedibile:

| Situazione | Comportamento dell’app |
| --- | --- |
| `confirm` senza una proposta in attesa | Non crea nulla. |
| `cancel` con una proposta in attesa | Cancella soltanto la proposta di quella chat. |
| Messaggio diverso da conferma o annullamento | Non conferma implicitamente la scrittura. |
| Nuova proposta | Sostituisce o chiude in modo chiaro quella precedente, senza mescolare i contenuti. |
| Conferma da una sessione diversa | Non permette di confermare la proposta di un’altra chat. |
| Campi obbligatori mancanti | Chiede un chiarimento senza presentare una proposta incompleta. |

La proposta deve rimanere associata alla conversazione
in cui è stata generata.

**Una sessione non deve poter confermare o annullare
le proposte appartenenti a un’altra sessione.**

## Conferma tecnica e verifica del salvataggio

Dopo la conferma:

- La richiesta usa il token Bearer configurato lato server.
- Il client invia JSON all’endpoint corretto.
- L’app considera la scrittura confermata dal servizio
  solo dopo una risposta valida con il nuovo riferimento
  o ID.
- L’app non registra nei log il token.

### Verificare che la scrittura sia avvenuta realmente

La risposta in chat non basta a provare che il dato
sia stato salvato.

Per verificarlo, l’app o la suite di accettazione
deve rileggere i dati dal servizio.

#### Verifica della creazione di un caso

1. Chiamare `GET /cases` prima della scrittura.
2. Eseguire la scrittura dopo la conferma.
3. Chiamare nuovamente `GET /cases`.
4. Confrontare i riferimenti prima e dopo la scrittura.
5. Leggere il dettaglio del nuovo caso tramite
   `GET /cases/{case_reference}`.
6. Verificare che titolo e descrizione corrispondano
   ai dati della proposta confermata.

#### Verifica dell’aggiunta di una nota

1. Leggere il dettaglio del caso prima della scrittura.
2. Eseguire la scrittura dopo la conferma.
3. Leggere nuovamente il dettaglio del caso.
4. Controllare che la nuova nota compaia in `follow_ups`.

**La verifica deve basarsi sui dati effettivamente
salvati nel servizio, non soltanto sulla risposta
dell’assistente.**

## Timeout o esito incerto

Un timeout significa che l’app non ha ricevuto risposta
in tempo.

Non dimostra se il servizio abbia salvato la scrittura.

### Come evitare duplicati

In caso di timeout:

1. L’app **non ripete automaticamente** la richiesta
   di scrittura.
2. Rilegge l’elenco dei casi o il dettaglio del caso
   interessato.
3. Se riesce a identificare il nuovo record o la nota
   come risultato della scrittura, comunica che
   l’operazione è riuscita.
4. Se non riesce a verificare l’esito, lo dice chiaramente
   e non invia una seconda scrittura alla cieca.

### Distinguere gli esiti della scrittura

| Esito | Comportamento dell’app |
| --- | --- |
| Scrittura confermata | Comunica il salvataggio e il riferimento o ID restituito. |
| Scrittura rifiutata dal servizio | Comunica il fallimento dell’operazione. |
| Timeout con salvataggio verificato | Comunica che la scrittura è riuscita dopo aver riletto i dati. |
| Timeout con esito non verificabile | Comunica che non è stato possibile verificare il salvataggio, senza ripetere automaticamente la richiesta. |

L’esito incerto non deve essere presentato come
“salvato” né come “sicuramente non salvato”.

Così il collega può controllare prima di decidere
se serva un nuovo tentativo.

## Che cosa riutilizzare dai workshop precedenti

### Workshop 4–6 — Stato della conversazione

I Workshop 4–6 conservano uno stato strutturato della
conversazione (`ConversationState` e `RequestRecord` in
`triage.py`): i dati raccolti restano nello stato e le
correzioni aggiornano quei dati invece di ricostruirli dal testo.

Non copiamo il triage e le sue categorie: prendiamo solo
il principio di conservare la proposta come dato strutturato
nella sessione.

### Workshop 7 — Separazione tra agente e operazioni

Dal Workshop 7 riutilizziamo l’idea di mantenere
le scritture fuori dagli strumenti che il modello
può chiamare liberamente.

Il suo investigatore era di sola lettura;
qui manteniamo quella cautela.

La separazione delle responsabilità è quindi:

| Componente | Responsabilità |
| --- | --- |
| Modello | Raccoglie le informazioni e prepara la proposta. |
| Applicazione | Valida e conserva la proposta nella sessione. |
| Collega | Conferma o annulla la proposta. |
| Client HTTP | Esegue la scrittura soltanto dopo la conferma. |
| Servizio casi | Salva i dati e restituisce il risultato. |

Non trasferiamo il contratto API del Workshop 7,
perché è diverso da quello del Workshop 8.

## Verifiche richieste per questa fase

Test automatici leggeri contro il servizio dummy coprono
i seguenti scenari, che entreranno anche nella suite finale.

### 1. Nota confermata

- Prima della conferma il caso non cambia.
- Durante l’attesa la nota non è presente nel servizio.
- Dopo la conferma la nota compare nel dettaglio del caso.

### 2. Nuovo rapporto confermato

- Prima della conferma non compare alcun nuovo caso.
- Durante l’attesa il servizio non riceve scritture.
- Dopo la conferma il nuovo riferimento compare nell’elenco.
- Il dettaglio contiene titolo e descrizione inviati.

### 3. Scrittura annullata

- L’assistente prepara e mostra una proposta.
- Il collega annulla la proposta.
- Nessun nuovo caso o nota compare nel servizio.

### Metodo di verifica

Per ogni scenario si confrontano i dati:

| Momento | Verifica |
| --- | --- |
| Prima della proposta | Registrare lo stato iniziale dei dati. |
| Durante l’attesa di conferma | Verificare che i dati non siano cambiati. |
| Dopo la conferma | Verificare che la scrittura corrisponda alla proposta. |
| Dopo l’annullamento | Verificare che i dati siano rimasti invariati. |

In questo modo il test verifica il comportamento reale
dell’app, non soltanto il testo mostrato all’utente.

### Checklist di verifica

- [ ] L’assistente prepara una proposta di nuovo caso.
- [ ] L’assistente prepara una proposta di aggiunta di nota.
- [ ] I campi vengono validati prima della conferma.
- [ ] La proposta contiene esattamente i dati da salvare.
- [ ] La proposta è associata alla sessione della chat.
- [ ] Nessuna scrittura avviene prima della conferma.
- [ ] La conferma produce una sola richiesta di scrittura.
- [ ] Una nota confermata compare in `follow_ups`.
- [ ] Un nuovo caso confermato compare in `GET /cases`.
- [ ] Il dettaglio del nuovo caso contiene titolo
      e descrizione corretti.
- [ ] L’annullamento non produce alcuna scrittura.
- [ ] Una sessione non può confermare proposte di altre chat.
- [ ] Un timeout non provoca una ripetizione automatica
      della scrittura.
- [ ] Un esito incerto viene comunicato esplicitamente.
- [ ] L’aggiunta di una nota non modifica lo stato del caso.
- [ ] Il token Bearer non viene registrato nei log.
- [ ] `/code-review` non segnala problemi.

## Risultato e confini della fase

La fase 5 è conclusa quando l’assistente sa:

- Preparare un nuovo rapporto di riparazione.
- Preparare una nota per un caso esistente.
- Mostrare esattamente che cosa verrà salvato.
- Attendere una conferma o un annullamento esplicito.
- Eseguire la scrittura soltanto dopo la conferma.
- Far verificare la scrittura rileggendo il servizio.
- Gestire eventuali esiti incerti senza generare duplicati.

Il principio fondamentale rimane:

**Il modello propone, il collega autorizza,
l’applicazione esegue e il servizio conserva i dati.