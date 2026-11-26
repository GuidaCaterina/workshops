"""Local execution and result navigation for the document workshop."""

import json
import os
import subprocess
import sys
import threading
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from municipal_assistant.ingestion.config import load_config, resolve_path

# The browser selects a phase number; commands and arguments stay server-owned.
PHASES = (
    (
        1,
        "Corpus e contratti",
        "check",
        "",
        "inventory_report.json",
        "Verifica documenti, hash, pagine e schemi comuni.",
    ),
    (
        2,
        "Ispezione e routing",
        "inspect",
        "inspection/all",
        "routing_report.json",
        "Osserva le pagine e sceglie tra testo nativo, OCR e contenuti misti.",
    ),
    (
        3,
        "Testo nativo",
        "extract-native",
        "native/all",
        "native_report.json",
        "Estrae titoli, paragrafi, elenchi e link. Il controllo manuale di questa "
        "fase conferma i candidati tabellari e risolve l'ordine di lettura ambiguo.",
    ),
    (
        4,
        "Testo dalle immagini",
        "extract-ocr",
        "ocr/all",
        "ocr_report.json",
        "Legge le immagini informative con OCR locale e integra il testo nativo.",
    ),
    (
        5,
        "Ricostruzione tabelle",
        "extract-tables",
        "tables/all",
        "table_report.json",
        "Ricostruisce celle, righe, intestazioni, note e continuazioni.",
    ),
    (
        6,
        "Normalizzazione",
        "normalize",
        "normalized/all",
        "normalization_report.json",
        "Pulisce gli elementi e associa metadati conservando il prima e dopo.",
    ),
    (
        7,
        "Creazione dei chunk",
        "chunk",
        "chunks/all",
        "chunking_report.json",
        "Costruisce blocchi citabili entro il budget di token.",
    ),
    (
        8,
        "Duplicati e versioni",
        "deduplicate",
        "deduplicated/all",
        "deduplication_report.json",
        "Conserva i chunk unici e registra le versioni del corpus.",
    ),
    (
        9,
        "Qualità e baseline",
        "quality",
        "quality/all",
        "quality_report.json",
        "Controlla fedeltà, copertura, evidenze e stabilità dei risultati.",
    ),
    (
        10,
        "Export verificato",
        "export",
        "exports/all",
        "current.json",
        "Esegue la pipeline completa e pubblica il pacchetto solo se accettato.",
    ),
)


class BusyError(ValueError):
    """Only one pipeline may write the corpus results at a time."""


def _json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


class DocumentWorkshop:
    def __init__(self, root: Path, config_path: str):
        self.root = root.resolve()
        self.config_path = config_path
        self.config = load_config(resolve_path(self.root, config_path))
        self.config.resolve_directories(self.root)
        self._lock = threading.RLock()
        self._runs = {}
        self._active = None
        self._process = None
        self._closing = False

    def artifact(self, relative: str) -> Path:
        path = resolve_path(self.root, relative)
        directories = self.config.directories
        allowed = [
            resolve_path(self.root, directories.output),
            resolve_path(self.root, directories.work),
            resolve_path(self.root, directories.corpus),
        ]
        extensions = {
            ".pdf",
            ".html",
            ".json",
            ".jsonl",
            ".txt",
            ".md",
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
            ".gif",
            ".css",
            ".js",
        }
        if (
            not any(path.is_relative_to(base) for base in allowed)
            or not path.is_file()
            or path.suffix.lower() not in extensions
        ):
            raise ValueError("Artefatto non disponibile")
        return path

    def _url(self, path: Path):
        relative = path.relative_to(self.root).as_posix()
        try:
            self.artifact(relative)
        except (OSError, ValueError):
            return None
        return "/artifacts/" + quote(relative, safe="/")

    def _snapshot_run(self, run):
        return {key: value for key, value in run.items() if key != "lines"} | {
            "log": "".join(run["lines"]),
        }

    def run(self, run_id):
        with self._lock:
            if run_id not in self._runs:
                raise KeyError(run_id)
            return self._snapshot_run(self._runs[run_id])

    def start(self, phase):
        if type(phase) is not int or phase not in range(1, 11):
            raise ValueError("Seleziona una fase da 1 a 10")
        with self._lock:
            if self._closing or self._active:
                raise BusyError(
                    "È già in corso un'elaborazione. Attendi il suo risultato."
                )
            run_id = uuid4().hex
            run = {
                "id": run_id,
                "phase": phase,
                "status": "running",
                "started_at": datetime.now(UTC).isoformat(),
                "finished_at": None,
                "exit_code": None,
                "lines": deque(maxlen=600),
            }
            self._runs[run_id] = run
            self._active = run_id
            while len(self._runs) > 20:
                del self._runs[next(iter(self._runs))]
            threading.Thread(target=self._execute, args=(run_id,), daemon=True).start()
            return self._snapshot_run(run)

    def _execute(self, run_id):
        run = self._runs[run_id]
        phase = run["phase"]
        command = PHASES[phase - 1][2]
        commands = (["prepare-ocr"] if phase >= 4 else []) + [command]
        exit_code = 2
        try:
            for name in commands:
                args = [
                    sys.executable,
                    "-u",
                    "-m",
                    "municipal_assistant",
                    "documents",
                    "--root",
                    str(self.root),
                    "--config",
                    self.config_path,
                    name,
                ]
                if name in {p[2] for p in PHASES[1:8]}:
                    args.append("--summary")
                with self._lock:
                    run["lines"].append(f"\n→ {name}\n")
                    if self._closing:
                        break
                    self._process = subprocess.Popen(
                        args,
                        cwd=self.root,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=os.environ | {"PYTHONUNBUFFERED": "1"},
                        creationflags=subprocess.CREATE_NO_WINDOW
                        if os.name == "nt"
                        else 0,
                    )
                    process = self._process
                for line in process.stdout:
                    with self._lock:
                        run["lines"].append(line[-6000:])
                exit_code = process.wait()
                if exit_code:
                    break
        except Exception as exc:
            with self._lock:
                run["lines"].append(f"Esecuzione non completata: {exc}\n")
        finally:
            with self._lock:
                run["exit_code"] = exit_code
                run["status"] = (
                    "completed"
                    if exit_code == 0
                    else "blocked"
                    if exit_code == 1
                    else "failed"
                )
                run["finished_at"] = datetime.now(UTC).isoformat()
                self._active = None
                self._process = None

    def close(self):
        with self._lock:
            self._closing = True
            process = self._process
        if process is not None and process.poll() is None:
            process.terminate()

    def native_review(self, request=None):
        from .native_review import load_review, save_review

        with self._lock:
            if self._closing or self._active:
                raise BusyError(
                    "Attendi la fine dell'elaborazione prima del controllo manuale."
                )
            return load_review(self) if request is None else save_review(self, request)

    def state(self):
        config = self.config
        manifest = _json(resolve_path(self.root, config.manifest_path))
        titles = {d["document_id"]: d["title"] for d in manifest.get("documents", [])}
        output = resolve_path(self.root, config.directories.output)
        phases = []
        for number, title, command, folder, filename, description in PHASES:
            directory = output / folder
            report_path = directory / filename
            # Every path, including an existing symlink, goes through the resolver.
            report_path = resolve_path(
                self.root, report_path.relative_to(self.root).as_posix()
            )
            report = _json(report_path)
            result = (
                self._url(directory / "index.html") if number in range(2, 9) else None
            )
            files = []
            table = []
            if number == 1:
                observed = {d["document_id"]: d for d in report.get("documents", [])}
                table = [
                    {
                        "title": d["title"],
                        "pages": observed.get(d["document_id"], {}).get("page_count"),
                        "status": observed.get(d["document_id"], {}).get(
                            "status", "pending"
                        ),
                        "url": self._url(resolve_path(self.root, d["source_path"])),
                    }
                    for d in manifest.get("documents", [])
                ]
            if number == 9:
                table = [
                    {
                        "title": c.get("description", c.get("check_id")),
                        "status": c.get("status"),
                    }
                    for c in report.get("checks", [])
                ]
            names = (
                filename,
                "records.json",
                "elements.jsonl",
                "chunks.jsonl",
                "tables.md",
                "transformations.jsonl",
                "quality.txt",
                "baseline.json",
            )
            if number == 10 and report:
                from municipal_assistant.ingestion.export_schemas import CurrentExport

                try:
                    current = CurrentExport.model_validate(report)
                    directory = resolve_path(
                        self.root,
                        (directory / current.run_path)
                        .relative_to(self.root)
                        .as_posix(),
                    )
                    report = _json(directory / "quality_report.json")
                    names = (
                        "README.md",
                        "records.json",
                        "documents.jsonl",
                        "elements.jsonl",
                        "chunks.jsonl",
                        "quality.txt",
                        "quality_report.json",
                        "manifest.json",
                    )
                except ValueError:
                    report = {
                        "status": "blocked",
                        "issues": [{"message": "Puntatore export non valido."}],
                    }
            for name in names:
                url = self._url(directory / name)
                if url:
                    files.append({"name": name, "url": url})
            phases.append(
                {
                    "number": number,
                    "title": title,
                    "description": description,
                    "status": report.get("status", "pending"),
                    "checked_at": report.get("checked_at"),
                    "result_url": result,
                    "files": files,
                    "rows": table,
                    "metrics": self._metrics(number, report),
                    "issues": [
                        i.get("message", str(i)) if isinstance(i, dict) else str(i)
                        for i in report.get("issues", [])[:10]
                    ],
                }
            )
        with self._lock:
            active = (
                self._snapshot_run(self._runs[self._active]) if self._active else None
            )
        return {
            "corpus": manifest.get("corpus_version", config.corpus_version),
            "documents": manifest.get("expected_document_count"),
            "pages": manifest.get("expected_page_count"),
            "phases": phases,
            "active_run": active,
            "titles": titles,
        }

    @staticmethod
    def _metrics(number, report):
        if not report:
            return []

        def count(values):
            return sum(values.values()) if isinstance(values, dict) else None

        values = {
            1: [
                ("PDF presenti", report.get("present_document_count")),
                ("Pagine", report.get("observed_page_count")),
            ],
            2: [
                ("Pagine", report.get("page_count")),
                ("Pagine OCR", report.get("route_counts", {}).get("ocr")),
            ],
            3: [
                ("Elementi nativi", count(report.get("element_counts"))),
                ("Pagine", report.get("page_count")),
            ],
            4: [
                ("Regioni OCR", report.get("region_counts", {}).get("ok")),
                ("Elementi combinati", count(report.get("element_counts"))),
            ],
            5: [
                ("Tabelle", report.get("table_counts", {}).get("ok")),
                ("Righe", report.get("row_count")),
                ("Celle", report.get("cell_count")),
            ],
            6: [
                ("Elementi utilizzabili", report.get("element_counts", {}).get("ok")),
                ("Esclusi", report.get("element_counts", {}).get("excluded")),
                ("Trasformazioni", report.get("transformation_count")),
            ],
            7: [
                ("Chunk", report.get("chunk_count")),
                ("Token massimi", report.get("token_max")),
            ],
            8: [
                ("Chunk conservati", report.get("retained_chunk_count")),
                ("Duplicati", report.get("duplicate_chunk_count")),
            ],
        }
        metrics = report.get("metrics", {})
        pairs = values.get(
            number,
            [
                ("Chunk utilizzabili", metrics.get("usable_chunk_count")),
                ("Evidenze superate", metrics.get("evidence_case_passed")),
                ("Evidenze totali", metrics.get("evidence_case_count")),
            ],
        )
        return [
            {"label": label, "value": value}
            for label, value in pairs
            if value is not None
        ]
