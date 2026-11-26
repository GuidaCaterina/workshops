# Workshop 5 — Analisi documentale e preparazione del corpus per il RAG

Il Workshop 5 affronta la preparazione dei documenti che alimenteranno una
successiva pipeline di Retrieval-Augmented Generation (RAG). Gli studenti
lavorano sul corpus didattico di Latentia, adattato dalle fonti di Fife Council,
e costruiscono una pipeline Python
per analizzare le fonti, estrarre i contenuti, normalizzarli e produrre chunk
verificabili con provenienza completa.

L'obiettivo è ottenere un pacchetto documentale strutturato, validato ed
esportabile, preservando il significato delle fonti. Embedding, indicizzazione
vettoriale, retrieval e generazione delle risposte appartengono alla fase
successiva al workshop.

## Obiettivi di apprendimento

Al termine del percorso gli studenti dovranno saper:

- Inventariare e versionare un corpus, riconoscendo file mancanti, inattesi o modificati.
- Distinguere testo nativo, contenuti rasterizzati, pagine miste e tabelle, scegliendo la strategia di estrazione per pagina e blocco.
- Recuperare testo informativo e tabelle anche dalle immagini, documentando esclusioni, errori e revisioni.
- Pulire e normalizzare il contenuto preservando lingua, numeri, unità, condizioni, eccezioni e responsabilità.
- Collegare documenti, elementi e chunk alla fonte, alla versione, alle pagine e alla sezione di origine.
- Costruire chunk con struttura comprensibile e budget misurato in token, conservando le relazioni tra celle delle tabelle.
- Gestire duplicati esatti, verificare la qualità e rendere riproducibile l'esportazione.

## Corpus di lavoro

Il corpus per gli studenti comprende **12 PDF e 46 pagine** sui servizi di
Latentia. I file sono inclusi in [data/latentia/documents](data/latentia/documents)
e devono rimanere immutati. Un clone della repository contiene quindi tutti
i PDF necessari. [Provenienza e annotazioni](data/latentia/README.md) descrive
l'adattamento delle fonti Fife, gli hash e le revisioni.

Il materiale include testo e tabelle nativi, due PDF interamente rasterizzati
(contatti telefonici e centro di riciclo) e una pagina mista nel Written
Statement of Services, con testo informativo in un'immagine a pagina 12.
Questi casi richiedono strategie diverse e controlli sulla completezza
dell'estrazione.

Il [manifest Latentia](data/latentia/manifest.expected.json) contiene file,
hash SHA-256, versioni, pagine e trattamento previsto. Gli indirizzi
`civic.latentia.example` sono didattici; i riferimenti alle fonti originali
sono conservati in `data/latentia/provenance.json`.

Rimane disponibile il profilo storico Fife in `config/document-preparation.json`,
che richiede gli originali del docente in `tmp/pdfs/dunfermline2` (ignorata da Git).
Il frontend usa invece `config/latentia-document-preparation.json` e salva i
risultati separatamente in `output/latentia-documents`.

## Frontend: eseguire le fasi con i pulsanti

Dalla radice della repository, installare le dipendenze e avviare il server:

```powershell
uv sync --frozen
uv run --frozen python -m municipal_assistant.frontend --open
```

Si apre `http://localhost:8000/#workshop-5`. La prima tab mantiene la chat del
Workshop 4; la seconda usa lo stesso logo, colori e caratteri per la preparazione
documentale. Selezionare una delle dieci fasi e premere **Esegui fase**:
il server esegue il comando Python corrispondente e mostra nella stessa pagina
stato, metriche, report, galleria e log. I pulsanti **Vedi PDF** aprono anche
le fonti nella pagina. Non occorre copiare comandi per eseguire le fasi.

Le fasi 2–9 ricalcolano gli input necessari: si possono avviare singolarmente.
La fase 10 ha il pulsante **Esegui pipeline ed export** e pubblica il pacchetto
solo dopo i controlli di qualità. Si esegue una fase alla volta; i risultati
salvati restano consultabili dopo un riavvio. Mantenere aperto il server mentre
si usa la pagina. `--port` cambia la porta e `--config` seleziona un altro profilo.

**Solo nella fase 3 — Testo nativo** compare **Controllo manuale** per le
annotazioni native. Dopo l'estrazione, aprire il controllo e confrontare le
pagine sorgente con le decisioni proposte: confermare una tabella o un falso
positivo e, nei casi ambigui, correggere l'ordine delle righe con i pulsanti.
Le annotazioni della soluzione sono già precompilate; il controllo svolto
dall'utente viene registrato separatamente premendo **Salva controllo** dopo
aver confermato il confronto con la fonte.

Le correzioni aggiornano `native_annotations.json` del profilo scelto; hash,
coordinate e riferimenti sono compilati dal server. Il registro dei controlli
è `output/latentia-documents/native/all/manual_review.json` per Latentia
(`output/documents/native/all/manual_review.json` per Fife), locale e ignorato da Git.
Un controllo senza correzioni conserva i byte delle annotazioni originali.
Quando si modificano le decisioni, rieseguire la fase 3 per aggiornare i suoi
risultati. Durante un'elaborazione il controllo è disabilitato; PDF o risultati
cambiati richiedono una nuova revisione prima del salvataggio.

L'elaborazione documentale non richiede credenziali del modello. Dal primo
avvio della fase 4 i modelli OCR vengono predisposti e verificati automaticamente;
installazione, primo download OCR e primo uso del tokenizer possono richiedere
rete. La chat del Workshop 4 conserva la propria configurazione.

Accettazione Latentia: **12/12 PDF, 46/46 pagine, 7 tabelle, 119 righe,
387 celle, 677/677 elementi informativi coperti, 211 chunk utilizzabili e
20/20 evidenze**. Gli hash degli originali restano invariati. I dettagli
storici Fife nelle sezioni successive si riferiscono al profilo originale.

## Percorso del workshop

| Step | Attività | Stato |
| --- | --- | --- |
| 1 | Fissare corpus, configurazione e schemi comuni. | Implementato e verificato. |
| 2 | Inventariare pagine e blocchi e scegliere le strategie di estrazione. | Implementato e verificato. |
| 3 | Estrarre il testo nativo con ordine di lettura e riferimenti alla fonte. | Implementato e verificato. |
| 4 | Estrarre testo e coordinate dalle immagini con RapidOCR, gestendo pagine miste. | Implementato e verificato. |
| 5 | Ricostruire e serializzare le tabelle, incluse le continuazioni tra pagine. | Implementato e verificato. |
| 6 | Pulire, normalizzare e arricchire gli elementi con metadati coerenti. | Implementato e verificato. |
| 7 | Costruire chunk leggibili, citabili e misurati in token. | Implementato e verificato. |
| 8 | Gestire duplicati, versioni e ripetibilità delle esecuzioni. | Implementato e verificato. |
| 9 | Verificare la fedeltà dei contenuti, produrre il report di qualità e misurare la baseline. | Implementato e verificato. |
| 10 | Esportare il pacchetto documentale e documentarne la riproduzione. | Implementato e verificato. |

Il [piano di implementazione](tmp/piano_implementazione_preparazione_documentale.md)
contiene criteri di accettazione, riferimenti alle lezioni e organizzazione dei
materiali didattici. Il percorso previsto dura otto ore; i tempi dovranno essere
verificati con una prova del pacchetto iniziale.

## Implementazione disponibile

La preparazione documentale è integrata nel package `municipal_assistant`, insieme
alla chat, al server web e alle valutazioni. Un solo `pyproject.toml`, `uv.lock`
e ambiente `.venv` alla radice gestiscono l'intero progetto.

Sono completi gli **step 1–10**: inventario, ispezione/routing, struttura nativa,
OCR inglese RapidOCR CPU, ricostruzione delle tabelle e normalizzazione con metadati. La baseline della fase 4
conserva 704 elementi nativi e 721 combinati. La fase 5 ricostruisce i 12 frammenti
pendenti in **7 tabelle con 119 righe**, incorpora una nota e produce **715 elementi**:
708 non tabellari preservati e 7 tabelle. Le fonti native e OCR rimangono nel bundle.
Tutte le 11 regioni OCR sono contabilizzate e i PDF restano immutati. La fase 6
conserva i 715 record (555 ok, 160 esclusi); la fase 7 produce 171 chunk con
555 elementi e tutte le 119 righe tabellari. La fase 8 conserva i 171 chunk,
riconosce alias/duplicati esatti e confronta le versioni tramite registro JSON.
Qualità, baseline ed export sono implementati nelle fasi 9 e 10. Il RAG
appartiene al workshop successivo.

```text
src/municipal_assistant/
  cli.py                   # dispatch comune: chat e documents
  chat_cli.py              # conversazione e richieste al modello
  ingestion/
    commands.py
    config.py
    schemas.py
    inspection_schemas.py
    native_schemas.py
    inventory.py
    inspection.py
    routing.py
    extract_native.py
    extract_tables.py
    table_schemas.py
    normalize.py
    normalization_schemas.py
    chunking.py
    chunking_schemas.py
    deduplicate.py
    deduplication_schemas.py
    ocr_backend.py
    ocr_schemas.py
    extract_ocr.py
    README.md
  reporting/
    artifacts.py
    inspection.py
    native.py
    ocr.py
    tables.py
    normalization.py
    chunking.py
    deduplication.py
  frontend/                # chat Workshop 4 e pulsanti Workshop 5
    web.py
    documents.py
    static/
  web/
  evaluation/
config/document-preparation.json
config/latentia-document-preparation.json
data/fife/                 # manifest, annotazioni e fixture
data/latentia/             # PDF studenti, manifest, provenienza e revisioni
tests/
  ingestion/
output/documents/          # generato, ignorato
output/latentia-documents/ # generato dal frontend, ignorato
work/documents/            # rendering e lavoro, ignorati
tmp/pdfs/dunfermline2/     # originali del docente, ignorati
main.py
pyproject.toml
uv.lock
```

La configurazione documentale è distinta dalle impostazioni di ambiente della
chat. I comandi `documents` caricano soltanto i moduli offline; non richiedono
API key, `.env`, Phoenix o servizi remoti. Il collegamento delle risposte ai PDF
arriverà con chunking, indicizzazione e retrieval.

## Avvio e verifiche

Prerequisiti: **Python 3.12**, **uv** e i 12 PDF originali nella cartella prevista.
Eseguire dalla radice della repository:

```powershell
uv sync --frozen
uv run --frozen python main.py documents check
uv run --frozen python main.py documents inspect --open
uv run --frozen python main.py documents extract-native --open
uv run --frozen pytest -q
uv run --frozen ruff check src tests main.py
uv run --frozen ruff check --select E,F,I src/municipal_assistant/ingestion src/municipal_assistant/reporting tests/ingestion
```

`check` deve riportare **12/12 PDF**, **46/46 pagine** e stato `ok`;
salva `output/documents/inventory_report.json`. File mancanti, inattesi,
modificati o illeggibili bloccano il controllo.

Le gallerie sono in `output/documents/inspection/all/index.html` e
`output/documents/native/all/index.html`: confrontano testo, struttura,
immagini, rendering a 300 DPI e provenienza con i dati completi.
Routing atteso: **39 native, 4 OCR, 1 mista, 2 escluse**.

```powershell
uv run --frozen python main.py documents inspect --document factoring-written-statement --page 12 --open
uv run --frozen python main.py documents inspect --document dunfermline-recycling --open
uv run --frozen python main.py documents extract-native --document housing-repairs --open
uv run --frozen python main.py documents validate-records output/documents/native/all/records.json
uv run --frozen python main.py documents export-schemas
```

I filtri salvano report separati e preservano `all/`. `--summary` riduce solo
il terminale; JSON/JSONL e log UTF-8 restano completi. `--no-render` evita i PNG,
`--dpi` accetta 72–600 (default 300).

La chat mantiene gli argomenti esistenti e si può selezionare esplicitamente:

```powershell
uv run --frozen python main.py chat --help
uv run --frozen python main.py chat "I need a birth certificate" --no-tracing
uv run --frozen python main.py --help
```

Anche `uv run --frozen municipal-assistant documents check` e
`uv run --frozen python -m municipal_assistant documents check` usano lo stesso
ingresso. Il server web e le CLI di valutazione esistenti rimangono disponibili.

| Codice di uscita documentale | Significato |
| --- | --- |
| `0` | Fase superata. |
| `1` | Corpus bloccato o revisione necessaria; consultare il report. |
| `2` | Configurazione, schema, scope o percorso invalido. |

Il [README tecnico](src/municipal_assistant/ingestion/README.md) descrive
configurazione, contratti, annotazioni, formati e criteri di verifica.
I test live dell'assistente sono saltati per default; `--run-live` li abilita
esplicitamente e richiede le credenziali del modello.

Verifica della fase 4, 8 ottobre 2026: **318 test superati, 14 saltati**
(12 live, un symlink Windows e il test OCR reale opt-in). Il test opt-in sul
corpus passa separatamente: modelli locali, 11 regioni, identificativi e contenuti
ripetibili, originali invariati. Ruff, 20 schemi validati e build della wheel
superati. Galleria OCR verificata nel browser su desktop e a 390 px: 46 pagine,
63 immagini, ricerca, filtri, link e overlay. Il confronto con i rendering
conferma recapiti, orari e condizioni; alcuni simboli grafici restano artefatti
nel testo grezzo e attendono la pulizia documentata dello step 6.

## OCR locale con RapidOCR

Il progetto usa `rapidocr==3.9.2` e ONNX Runtime CPU, fissato a 1.30.0 nel lockfile.
Il riconoscitore è **inglese PP-OCRv5 mobile**. Detector inglese e classificatore
di orientamento sono selezionati esplicitamente dal
[catalogo ufficiale v3.9.2](https://github.com/RapidAI/RapidOCR/blob/v3.9.2/python/rapidocr/default_models.yaml).
Nomi, SHA-256 e URL dei tre modelli sono nel codice, nel manifest locale
`work/documents/models/rapidocr-3.9.2/models.json` e nel report OCR.

```powershell
uv run --frozen python main.py documents prepare-ocr
uv run --frozen python main.py documents extract-ocr --open
uv run --frozen python main.py documents extract-ocr --document factoring-written-statement --page 12 --open
uv run --frozen python main.py documents extract-ocr --no-cache --summary
uv run --frozen python main.py documents validate-ocr output/documents/ocr/all/ocr_bundle.json
uv run --frozen python main.py documents validate-records output/documents/ocr/all/records.json
```

`prepare-ocr` scarica e verifica i modelli; l'estrazione successiva usa soltanto
file locali e blocca modelli mancanti o incompatibili. RapidOCR viene importato
nel processo OCR, terminato al timeout di 60 secondi. È consentito un retry per
timeout o errori di esecuzione; score bassi e risposte vuote richiedono revisione.
La soglia 0.90 è un criterio di controllo, non una garanzia di correttezza.

`extract-ocr` conserva `--document`, `--page`, `--dpi`, `--summary`, `--open` e
`--no-render`; aggiunge `--no-cache`. Il documento completo viene elaborato prima
del filtro pagina. `--no-render` genera i ritagli necessari in memoria senza
salvare anteprime. La cache verifica fonte, geometria, pixel, DPI, modelli,
versioni e parametri, oltre al checksum della risposta; dati corrotti vengono
rigenerati. Numeri e telefoni restano stringhe, inclusi gli zeri iniziali.

Le righe tabellari aperte al fondo di una pagina e all'inizio della successiva
vengono collegate quando le griglie hanno colonne allineate e non c'è contenuto
informativo interposto. La galleria mostra la riga ricomposta e i riferimenti
alle fonti in `table_continuities.jsonl`; regioni, testo grezzo e inferenza OCR
restano separati per pagina. Il filtro `--page` conserva anche le fonti OCR
delle pagine collegate. Bordi chiusi, crop interni, griglie incompatibili e
abbinamenti non univoci non vengono associati automaticamente; score bassi
richiedono revisione. La struttura finale delle tabelle resta nella fase 5.

Il pannello Language Lines a pagina 12 usa ritagli annotati separati per testo
inglese e cinque bande telefoniche. Le etichette in altre scritture rimangono
visibili nella fonte; non vengono passate al riconoscitore inglese.

In `output/documents/ocr/<scope>/` si trovano record combinati, elementi JSONL,
risultati pagina/regione, report, bundle validabile, log completo e `index.html`.
La galleria copia le proprie immagini e risposte in `assets/` e può essere aperta
o esportata offline insieme alla cartella. `all/` resta separata dai filtri.
Il codice di uscita OCR è `0` quando la fase è completata anche con tabelle
pendenti; `1` per fallimenti/revisioni e `2` per configurazione o scope invalidi.

I test ordinari simulano l'adattatore OCR. Per ripetere l'accettazione reale dopo
aver predisposto corpus e modelli locali:

```powershell
$env:RUN_OCR_CORPUS='1'
uv run --frozen pytest tests/ingestion/test_ocr.py::test_real_corpus_ocr_acceptance_and_repeatability -q
Remove-Item Env:RUN_OCR_CORPUS
```

## Fase 5 — Tabelle ricostruite

La fase 5 riusa il routing, il nativo e RapidOCR inglese della fase 4. Ricostruisce
celle, intestazioni, note e continuazioni verificabili; non produce ancora
normalizzazione finale, chunk o integrazione RAG.

```powershell
uv run --frozen python main.py documents extract-tables --open
uv run --frozen python main.py documents extract-tables --document bulky-items --page 2 --open
uv run --frozen python main.py documents extract-tables --document dunfermline-recycling --open
uv run --frozen python main.py documents validate-tables output/documents/tables/all/table_bundle.json
uv run --frozen python main.py documents validate-records output/documents/tables/all/records.json
```

Per un nuovo ambiente: `uv sync --frozen`, predisporre il corpus del docente e
`documents prepare-ocr`. I modelli già verificati vengono riutilizzati. L'estrazione
lavora offline; `--no-cache` ripete OCR. Sono disponibili anche `--summary`,
`--dpi` e `--no-render`; quest'ultimo evita anteprime salvate, ma la geometria
raster richiede comunque il rendering in memoria. Il filtro pagina viene dopo
l'intero documento: una tabella multipagina mantiene tutti i suoi frammenti.

Output in `output/documents/tables/<scope>/`: `records.json`, `elements.jsonl`,
`tables.jsonl`, `fragments.jsonl`, `cells.jsonl`, `page_results.jsonl`,
`table_report.json`, `table_bundle.json`, `tables.md`, `extraction.txt`,
`index.html` e `assets/`. La galleria affianca fonte e celle, con overlay cliccabili,
filtri e ricerca; può essere aperta offline insieme alla propria cartella.

Le annotazioni strutturali in `data/fife/table_annotations.json` sono legate al
SHA-256 della fonte. Specificano intestazioni e continuazioni, senza trascrivere
valori manualmente. Nativo: celle PyMuPDF; raster: bordi rilevati tramite morfologia
OpenCV. Candidati ambigui, annotazioni obsolete e linee a cavallo dei bordi
richiedono revisione. Una cella vuota vale `""`; una cella illeggibile vale `null`
con motivo. Yes, No e N/A rimangono distinti; telefoni, unità e numeri restano
stringhe. Markdown preserva gli a-capo e protegge pipe, backslash e HTML.

Verifica del 9 ottobre 2026: **12 frammenti → 7 tabelle, 119 righe**, 387 celle
fisiche, due righe ricomposte e una nota incorporata. “Items we collect” contiene
57 righe su cinque pagine. I rettangoli vuoti di fine stampa nelle pagine 2–4 sono
bordi del contenitore, esclusi con evidenza esplicita; non sono righe dati.
Il centro di riciclo contiene 36 righe dei materiali ammessi, 5 degli esclusi e
10 dei veicoli. Il Written Statement contiene le altre tre tabelle, senza
intestazioni stampate: le etichette tecniche sono dichiarate e la prima riga è
conservata. Le 12 regioni pendenti diventano elementi tabellari completati;
715 elementi combinati, 708 non tabellari invariati, fonti originali nel bundle.

Confrontati note/unità, continuazione dei sacchi e di Mattresses, condizioni
Paint e associazioni di ammissione/prenotazione/limiti. Corpus immutato e replay
identico per contenuti, celle e identificativi. **347 test passati / 15 saltati**
(12 live, symlink Windows, due test corpus opt-in); accettazione fase 5 reale
passata separatamente. Ruff, wheel, 26 schemi e bundle validati; browser desktop
1440 px/mobile 390 px, 12 immagini e 387 overlay, filtri e link verificati.
Exit: 0 completato, 1 fallimenti/revisioni, 2 configurazione/scope/schema invalidi.

```powershell
$env:RUN_TABLE_CORPUS='1'
uv run --frozen pytest tests/ingestion/test_tables.py::test_real_tables_acceptance_and_repeatability -q
Remove-Item Env:RUN_TABLE_CORPUS
```

## Fase 6 — Pulizia, normalizzazione e metadati

La pipeline **0.5.0** aggiunge `normalize` dopo `extract-tables`. Elabora il
documento completo e poi applica il filtro pagina. Conserva il TableBundle
originale e produce un record per ogni elemento, inclusi quelli esclusi,
con ID, raw_text, geometrie, ordine e provenienza invariati.

```powershell
uv run --frozen python main.py documents normalize --open
uv run --frozen python main.py documents normalize --document bulky-items --page 2 --summary
uv run --frozen python main.py documents validate-normalized output/documents/normalized/all/normalization_bundle.json
uv run --frozen python main.py documents validate-records output/documents/normalized/all/records.json
uv run --frozen python main.py documents export-schemas
```

Sono disponibili `--document`, `--page` (richiede documento), `--dpi` 72–600,
`--no-render`, `--no-cache`, `--summary` e `--open`. La normalizzazione è
locale e riusa stack, modelli e cache esistenti. `--no-cache` forza l'OCR a monte;
`--no-render` omette anteprime salvate, conservando la geometria.
Exit **0** completato, **1** blocchi/revisioni, **2** configurazione/schema/scope invalidi.

NFC, terminatori di riga e spazi sono puliti con regole idempotenti. Gli a-capo
vengono uniti solo quando struttura e geometria confermano un paragrafo nella
stessa colonna. Elenchi, rubriche e titoli restano distinti. Intestazioni di
stampa, contatori e feedback diventano `excluded` con testo originale e motivo;
recapiti, moduli, responsabilità e informazioni dell'autorità sono preservati.
Nessuna soglia minima di testo, sintesi, traduzione o informazione esterna.

Le [annotazioni](data/fife/normalization_annotations.json) fissano documento,
SHA-256, elemento o sezione, campo/cella, testo atteso, azione ed evidenza.
Nove revisioni coprono OCR/colonne/marker, sovrastampa, link protetto, etichette
senza contenuto e topic per sezione. Annotazioni obsolete/conflittuali o
riferimenti mancanti causano `needs_review`; gli stati upstream non migliorano
automaticamente. Ogni modifica registra prima/dopo, regola e annotazione.

`Element.metadata` eredita argomento, destinatari e ambito dal manifest,
con evidenza per ogni campo. Annotazioni della sezione esatta possono precisarli.
Lingua, autorità, date e versioni conservano le fonti documentate. I record
precedenti senza metadata rimangono validi; i chunk vengono controllati contro
i metadati effettivi di tutti gli elementi citati.

Le tabelle normalizzate sono separate dalle celle fisiche upstream; preservano
ID, associazioni, note, celle vuote `""`, `null`, Yes/No/N/A e intestazioni
tecniche dichiarate. Markdown rigenerato con il serializer esistente.
`validate-normalized` rigioca le trasformazioni e controlla registro, contenuti,
riferimenti, conteggi e stati.

Output `output/documents/normalized/<scope>/`: `records.json`,
`documents.jsonl`, `elements.jsonl`, `tables.jsonl`, `transformations.jsonl`,
`normalization_bundle.json`, `normalization_report.json`, `normalization.txt`,
`index.html` e `assets/`. La galleria mostra fonte, prima/dopo, modifiche,
esclusioni, metadati e provenienza; gli asset sono locali. Il log rimane integrale
con `--summary` e gli scope filtrati conservano `all/`.

Accettazione del 9 ottobre 2026: **12 documenti / 46 pagine / 715 elementi**,
**555 ok / 160 esclusi**, **7 tabelle / 119 righe / 387 celle fisiche upstream**,
1127 trasformazioni, PDF invariati e replay identico per contenuti/ID.
Verificati contatti/orari, Language Lines, tenants/homeowners, condizioni Paint,
limiti veicoli, note e continuazioni. **380 test passati / 16 saltati**;
accettazione reale opt-in passata separatamente. Ruff, 33 schemi, bundle/record
e wheel verificati; galleria desktop 1440/mobile 390 px, 63 immagini,
filtri, ricerca e link senza errori o overflow.

```powershell
$env:RUN_NORMALIZATION_CORPUS='1'
uv run --frozen pytest tests/ingestion/test_normalization.py::test_real_normalization_acceptance_and_repeatability -q
Remove-Item Env:RUN_NORMALIZATION_CORPUS
```

Il test reale usa `output/documents/tables/all/table_bundle.json` già verificato;
eseguire `extract-tables` se manca. Riuso adattato **L13.7**: pulizia e metadati
degli elementi, serializer tabellare. **L12.4**: controlli di qualità, fedeltà
e ripetibilità con replay. Chunking, deduplicazione del corpus, baseline finale,
export completo e RAG appartengono alle fasi successive.

## Fase 7 — Chunking coerente e citabile

La pipeline **0.6.0** aggiunge `documents chunk` dopo la normalizzazione. Il
comando ricalcola il bundle normalizzato dal corpus, poi costruisce chunk con
testo finale misurato da `tiktoken` 0.14.0 (`cl100k_base`). Conserva nel bundle
l'intero `NormalizationBundle`, i record, i riferimenti agli elementi e i
metadati effettivi di ogni fonte citata.

```powershell
uv run --frozen python main.py documents chunk --open
uv run --frozen python main.py documents chunk --document bulky-items --page 2 --summary
uv run --frozen python main.py documents validate-chunks output/documents/chunks/all/chunking_bundle.json
uv run --frozen python main.py documents validate-records output/documents/chunks/all/records.json
uv run --frozen python main.py documents export-schemas
```

Sono disponibili `--document`, `--page` (richiede documento), `--dpi`,
`--no-render`, `--no-cache`, `--summary` e `--open`. `--page` filtra solo dopo
aver elaborato il documento completo. Uscita **0** per completamento, **1** per
blocchi/revisioni, **2** per configurazione/schema/scope invalidi.

Il target è **400**, il massimo **512**. La modalità `text_same_section`
riporta fino a **50 token** dal contenuto nuovo del chunk precedente quando
il budget divide un gruppo testuale nella stessa sezione, anche fra elementi
che singolarmente rientrano nel limite. Preferisce frasi/paragrafi completi;
per frasi troppo lunghe usa parole intere. Riduce la coda quando necessario
per rispettare 512 token, senza troncare il contenuto nuovo. Titolo, sezione
e overlap sono inclusi nel conteggio finale. Gli elementi e le pagine della
coda entrano nella provenienza; le ripetizioni non si propagano a cascata.
Sezioni o metadati incompatibili, esclusioni e tabelle interrompono il flusso.
La modalità precedente `text_fallback_same_section` resta disponibile per
validare i bundle esistenti. Il report distingue `chunk-1.1` dalla modalità
legacy `chunk-1.0`. Le sezioni mantengono vicine regole, condizioni ed eccezioni;
destinazioni con metadati incompatibili non vengono mescolate. Tabelle divise solo tra righe intere,
con titolo, intestazioni e note ripetuti; ogni chunk registra gli ID delle righe
logiche e le pagine delle celle sorgente. Righe troppo lunghe non vengono
troncate. Elementi esclusi sono conteggiati ma non chunkati; errori o revisioni
upstream impediscono la pubblicazione dei chunk del documento.

Artefatti in `output/documents/chunks/<scope>/`: `records.json`,
`documents.jsonl`, `elements.jsonl`, `chunks.jsonl`, `chunking_report.json`,
`chunking_bundle.json`, `chunking.txt` e `index.html`. Il bundle conserva quello
di normalizzazione completo e viene validato con replay deterministico.
`ChunkingReport` registra configurazione, hash, tokenizer, distribuzione,
esclusioni, problemi e integrità dei PDF.

Accettazione reale del 9 ottobre 2026: **12 documenti / 46 pagine / 715
elementi**; 555 eleggibili e chunkati, 160 esclusi, **171 chunk**, **7 tabelle /
11 chunk tabellari / 119 righe su 119**. Conteggio token: minimo 7, massimo
502, media 88,19; un chunk supera il target ma resta sotto il massimo.
Nessun problema o documento bloccato; hash PDF invariati e replay identico per
ID/contenuto dei chunk, timestamp esclusi. Validati bundle e
record e generati **36 schemi**. Riuso adattato L13.7 per raggruppamento e
serializzazione strutturati e L12.4 per metadati verificabili e ripetibilità.
Galleria verificata con Edge a 1440/390 px: filtri, ricerca e 564 link/ancore
funzionano, senza overflow.

Verifica dopo l'estensione dell'overlap: **392 test offline passati**, 4 saltati,
12 live esclusi; Ruff e build wheel riusciti. Validati bundle nuovo e legacy,
record e 36 schemi. I **160 gruppi testuali** producono ciascuno un solo chunk:
non ci sono divisioni interne per budget, quindi il corpus attuale non attiva
l'overlap. Testi e conteggi reali restano invariati; ID/configurazione riflettono
il nuovo criterio. Tutte le 387 celle fisiche upstream restano presenti.

## Fase 8 — Deduplicazione esatta, versioni e ripetibilità

La pipeline **0.7.0** aggiunge `documents deduplicate`: esegue automaticamente
le fasi precedenti usando la cache esistente, poi ricostruisce il risultato
corrente. Lavora su documenti completi; `--page` non è disponibile.

```powershell
uv run --frozen python main.py documents deduplicate --open
uv run --frozen python main.py documents deduplicate --document bulky-items --summary
uv run --frozen python main.py documents validate-deduplicated output/documents/deduplicated/all/deduplication_bundle.json
uv run --frozen python main.py documents validate-records output/documents/deduplicated/all/records.json
```

Supporta `--document`, `--dpi`, `--no-render`, `--no-cache`, `--summary` e
`--open`. Exit code **0** completato, **1** blocchi/revisioni, **2** configurazione,
schema o scope invalidi. Non modifica automaticamente il manifest.

Un PDF aggiuntivo è un alias soltanto se il suo SHA-256 coincide con una fonte
attesa presente e verificata. Il report conserva percorso, hash e documento
logico; la copia non viene estratta. Un alias non sostituisce una fonte
mancante. File aggiuntivi diversi/illeggibili e fonti modificate bloccano il
corpus: prima di accettare una nuova versione occorre aggiornare esplicitamente
manifest e annotazioni coinvolte.

La chiave di deduplicazione comprende `content_hash` del testo finale esatto,
documento/versione, sezione e percorso, argomento, destinatari, ambito, lingua e
tipo; per le tabelle anche `source_row_ids`. Conserva il primo chunk nell'ordine
della fase 7 e registra gli altri ID in `duplicates`. Non cambia il testo e non
elimina sottostringhe o righe distinte. `DeduplicationBundle` conserva l'intero
`ChunkingBundle`; documenti/elementi restano invariati e tutte le provenienze
si risolvono nel bundle sorgente. Overlap intenzionale e contesto ripetuto
restano presenti: una traccia opzionale generata dal chunker misura soltanto
il testo effettivamente sovrapposto, con ID, fonti e token separati dai duplicati.

Artefatti in `output/documents/deduplicated/<scope>/`: `records.json`,
`documents.jsonl`, `elements.jsonl`, `chunks.jsonl`, `deduplication_bundle.json`,
`deduplication_report.json`, `registry.json`, `deduplication.txt`, `index.html`.
La galleria mostra chunk, metadati, alias e link a tutte le provenienze. I file
correnti vengono riscritti integralmente. `registry.json` è l'ultimo registro
valido dello scope: con upstream incompleto si salvano diagnostica e chunk
vuoti, senza avanzarlo. Consultare sempre anche lo stato del report corrente.

Il registro usa `document_version = sha256:<PDF>` e `corpus_version` del
manifest. Confronta aggiunti, modificati, rimossi, rielaborati (stesso PDF,
risultato diverso) e invariati. Il primo avvio considera i documenti aggiunti;
un documento rimosso dal manifest aggiornato non conserva vecchi chunk.
Fingerprint e identità escludono i timestamp di esecuzione/acquisizione.
Il bundle incorpora il registro precedente: il validatore ripete chiavi,
provenienze, overlap, metriche e differenze senza leggere registri dal disco.

Accettazione reale del 9 ottobre 2026: **12 documenti, 46 pagine, 715 elementi,
171 chunk, 7 tabelle, 119 righe, 387 celle fisiche upstream**; zero duplicati
rimossi e PDF invariati. Le riesecuzioni conservano fingerprint, contenuti e ID;
i 12 documenti risultano invariati. Nessun overlap si attiva sul corpus attuale.
Verificati duplicati/overlap reali generati su PDF sintetici, alias, contesti
incompatibili, aggiornamento esplicito del manifest, riferimenti mancanti,
replay alterato e conservazione del registro dopo errori upstream.

**417 test offline passati**, 4 skip e 12 live esclusi; Ruff, bundle/record,
compatibilità legacy, **40 schemi esportati** e build wheel offline riusciti.
Galleria a 1440/390 px: filtri/ricerca corretti, 178 link/ancore validi, nessun
overflow orizzontale; 63 immagini della galleria normalizzata ancora leggibili.
Riuso adattato **L12.3** per SHA-256/versioni, **L13.5** per confronto fra versioni
correnti e **L13.6/L13.8** per deduplicazione esatta e verificabilità. Nessuna
nuova dipendenza, database, similarità semantica o archivio storico completo.
Le fasi 9–10 completano qualità, baseline ed export; RAG successivo.

## Fasi 9–10 — Qualità ed export completo

La soluzione documentale esegue ora tutte le dieci fasi. Per una prima
installazione servono Python 3.12, uv e i PDF del docente nei percorsi del
manifest; un export per documento richiede soltanto il PDF selezionato.

```powershell
uv sync --frozen
uv run --frozen python main.py documents prepare-ocr
uv run --frozen python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
uv run --frozen python main.py documents export
uv run --frozen python main.py documents validate-export output/documents/exports/all/current.json
```

Installazione, preparazione OCR e prima preparazione del tokenizer possono
richiedere rete. Dopo questi prerequisiti, estrazione e validazione sono locali.
Se OneDrive rifiuta gli hardlink, usare `uv sync --frozen --link-mode=copy`.
Per una fonte completa oppure per ripetere l'OCR:

```powershell
uv run --frozen python main.py documents export --document bulky-items
uv run --frozen python main.py documents export --no-cache
uv run --frozen python main.py documents export --set-baseline
uv run --frozen python main.py documents validate-export output/documents/exports/bulky-items/current.json --check-sources
```

Ogni tentativo conserva i propri file sotto
`output/documents/exports/<scope>/runs/<run_id>/`. `current.json` cambia mediante
sostituzione atomica soltanto dopo scrittura, rilettura, replay, qualità e
controllo finale degli originali. Un tentativo fallito conserva il puntatore
precedente e lascia report o `failure.json` nella propria cartella.

L'export contiene i dati, il bundle autosufficiente della fase 8, configurazione,
manifest delle fonti, evidenze, baseline, schemi, cache del tokenizer e README.
I PDF sono distribuiti separatamente. La cartella di un'esecuzione si può
spostare e validare con il comando installato `municipal-assistant documents
validate-export <cartella>`: non servono PDF, modelli OCR, cache globale o rete.
`--check-sources` aggiunge il controllo dei PDF e degli alias sotto `--root`.

La baseline di export è separata per scope. Il primo export del corpus usa
quella della fase 9, se presente; i successivi usano la baseline dell'export
corrente. In assenza di baseline la prima accettazione la crea. Una sostituzione
richiede `--set-baseline` e un nuovo risultato accettato. La baseline usata per
il confronto è conservata nel manifest; il cambio di puntatore attiva insieme
export e baseline. `documents quality` conserva la propria baseline diagnostica
della fase 9.

Accettazione reale: **12 PDF, 46 pagine, 715 elementi, 171 chunk utilizzabili,
555/555 elementi informativi coperti e 20/20 evidenze**. Anche tutti i 12 export
per documento sono accettati, con i propri casi pertinenti; cinque casi dedicati
completano le fonti non presenti nella suite generale. Originali invariati.
I dettagli dei contratti e delle verifiche sono nel [README ingestion](src/municipal_assistant/ingestion/README.md#fase-10--export-completo).

## Regole di trattamento e qualità

Il contenuto informativo e tutte le tabelle devono essere recuperati, comprese
le parti nelle immagini. Mappe, fotografie, grafici, illustrazioni, loghi e icone
sono esclusi dall'interpretazione con una motivazione registrata; le didascalie
utili vengono conservate. Una pagina con testo nativo può contenere anche
blocchi informativi da estrarre tramite OCR.

Ogni trasformazione deve preservare il contenuto delle fonti. La normalizzazione
non deve sintetizzare, tradurre o completare le informazioni con conoscenze
esterne. Le tabelle devono mantenere intestazioni, associazioni tra celle,
valori vuoti, note e condizioni.

Ogni chunk deve risalire al documento, alla versione, alle pagine, alla sezione
e agli elementi di origine. Esclusioni volontarie, contenuti vuoti, fallimenti
e necessità di revisione devono restare distinguibili. Gli elementi falliti o
ancora da revisionare non possono fornire chunk utilizzabili.

La verifica finale deve confrontare estratti e chunk con le evidenze visibili
nei PDF, controllando anche relazioni tra valori e conservazione delle
informazioni. Un'esecuzione tecnicamente riuscita deve essere accompagnata da
controlli sulla fedeltà del risultato.

## Output finali

Ogni esecuzione di `documents export` salva:

| File | Contenuto |
| --- | --- |
| `manifest.json` | Fonti attese e presenti, hash, versioni, pagine e configurazione dell'elaborazione. |
| `records.json` | Record validati congiuntamente e coerenti con i tre JSONL. |
| `documents.jsonl` | Metadati, stato, versione e conteggio pagine per documento. |
| `elements.jsonl` | Blocchi normalizzati di testo e tabelle con provenienza e stato di estrazione. |
| `chunks.jsonl` | Chunk utilizzabili con conteggio dei token e riferimenti agli elementi originali. |
| `quality_report.json` | Esiti dei controlli, anomalie, esclusioni e casi da revisionare. |
| `baseline.json` | Metriche della prima esecuzione accettata e versioni di riferimento. |
| `README.md` | Istruzioni per riprodurre l'elaborazione e verificarne i risultati. |
| `deduplication_bundle.json` | Input intermedi, inventario delle pagine, esclusioni, tabelle e provenienze per il replay. |
| `quality_evidence.json` | Casi utilizzati per lo scope dell'esecuzione. |
| `schemas/`, `tokenizer-cache/` | Contratti e dati verificati per la validazione offline. |

Gli artefatti intermedi restano disponibili: manifest, esempi, schemi,
report di inventario e, per lo step 2,
`page_inventory.jsonl`, `extraction_plan.json`, `routing_report.json`,
`inspection.txt`, gallerie HTML e rendering in `work/documents/renders`. Lo step 3 aggiunge `records.json`, `elements.jsonl`, `page_results.jsonl`, `native_report.json` ed `extraction.txt`.

## Materiali e riuso didattico

Il percorso riprende L10 per i tipi di fonte e le strategie di estrazione, L12
per versionamento e qualità del corpus, L13 per metadati, ingestion, chunking e
baseline. Il codice riutilizzato deve riportare origine, adattamenti e verifica
eseguita; i dettagli del riuso già implementato sono nel
[README della soluzione](src/municipal_assistant/ingestion/README.md#riuso-didattico).

Il frontend disponibile permette di eseguire e osservare la soluzione completa
fase per fase. I PDF didattici sono inclusi nella repository. Un eventuale
pacchetto iniziale con esercizi e parti da completare rimane una consegna
distinta dalla soluzione attuale.

## Memoria del progetto

Il [router MEX](.mex/ROUTER.md) raccoglie stato, architettura, decisioni e
comandi del Workshop 5. I contesti e i runbook sono versionabili insieme al
codice; gli indici Code Graph e Wiki restano locali.

L'overview, la roadmap e il diario personali sono nel vault Obsidian
esistente, nella cartella `Progetti/Workshop Accademy`. Le tecnologie usate
sono collegate alle note globali dello stack. Aggiornare MEX e il diario
dopo ogni milestone verificata.
