"""Source-bound manual review of the native extraction in phase 3."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

from municipal_assistant.ingestion.config import resolve_path
from municipal_assistant.ingestion.native_schemas import NativeAnnotationSet


class ReviewConflict(ValueError):
    """Inputs changed since the student opened the review."""


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _atomic(path, data):
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _snapshot(workshop):
    root, config = workshop.root, workshop.config
    annotation_path = resolve_path(root, config.native_annotations_path)
    try:
        annotations_raw = annotation_path.read_bytes()
        pages_raw = resolve_path(
            root, f"{config.directories.output}/native/all/page_results.jsonl"
        ).read_bytes()
        report_raw = resolve_path(
            root, f"{config.directories.output}/native/all/native_report.json"
        ).read_bytes()
    except OSError as exc:
        raise ValueError(
            "Esegui prima la fase 3 per preparare i casi da controllare."
        ) from exc
    NativeAnnotationSet.model_validate_json(annotations_raw)
    annotations = json.loads(annotations_raw)
    pages = [json.loads(line) for line in pages_raw.splitlines() if line.strip()]
    report = json.loads(report_raw)
    audit_path = resolve_path(
        root, f"{config.directories.output}/native/all/manual_review.json"
    )
    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        audit = {"reviews": {}}
    if not isinstance(audit, dict) or not isinstance(audit.get("reviews"), dict):
        audit = {"reviews": {}}
    manifest = json.loads(resolve_path(root, config.manifest_path).read_bytes())
    documents = {d["document_id"]: d for d in manifest["documents"]}
    reviews = {}
    for annotation in annotations["annotations"]:
        key = f"{annotation['document_id']}:{annotation['page_number']}"
        if key in reviews:
            raise ValueError(
                "Più annotazioni per la stessa pagina: correggi il conflitto."
            )
        reviews[key] = annotation
    cases, source_hashes = [], {}
    for page in pages:
        key = f"{page['document_id']}:{page['page_number']}"
        annotation = reviews.get(key, {})
        order_review = bool(annotation.get("line_order")) or any(
            i["code"] == "reading_order_ambiguous" for i in page["issues"]
        )
        candidates = page["inspection"]["table_candidates"]
        if not candidates and not order_review and not annotation.get("segments"):
            continue
        document = documents[page["document_id"]]
        source = resolve_path(root, document["source_path"])
        if document["document_id"] not in source_hashes:
            source_hashes[document["document_id"]] = hashlib.sha256(
                source.read_bytes()
            ).hexdigest()
        source_hash = source_hashes[document["document_id"]]
        if source_hash != page["inspection"]["source_sha256"] or (
            annotation and annotation["source_sha256"] != source_hash
        ):
            raise ReviewConflict(
                "Il PDF è cambiato: riesegui la fase 3 prima del controllo."
            )
        tables = {t["candidate_id"]: t for t in annotation.get("tables", [])}
        raw_reviews = {t["candidate_id"]: t for t in page["table_reviews"]}
        lines = {line["line_id"]: line for line in page["lines"]}
        order = annotation.get("line_order") or sorted(
            lines, key=lambda line: (lines[line]["bbox"][1], lines[line]["bbox"][0])
        )
        if len(order) != len(lines) or set(order) != set(lines):
            order = sorted(
                lines, key=lambda line: (lines[line]["bbox"][1], lines[line]["bbox"][0])
            )
        snapshot_hash = _digest(
            {"inspection": page["inspection"], "lines": page["lines"]}
        )
        recorded = audit.get("reviews", {}).get(key, {})
        if not isinstance(recorded, dict):
            recorded = {}
        cases.append(
            {
                "key": key,
                "document_id": document["document_id"],
                "title": document["title"],
                "page_number": page["page_number"],
                "source_sha256": source_hash,
                "pdf_url": workshop._url(source) + f"#page={page['page_number']}",
                "render_url": workshop._url(
                    resolve_path(root, page["inspection"]["render_path"])
                )
                if page["inspection"].get("render_path")
                else None,
                "page_bbox": page["inspection"]["unrotated_bbox"],
                "rotation": page["inspection"]["rotation"],
                "tables": [
                    {
                        "candidate_id": candidate["candidate_id"],
                        "bbox": candidate["bbox"],
                        "classification": tables.get(candidate["candidate_id"], {}).get(
                            "classification", ""
                        ),
                        "reason": tables.get(candidate["candidate_id"], {}).get(
                            "reason", ""
                        ),
                        "text": "\n".join(
                            lines[line]["text"]
                            for line in raw_reviews.get(
                                candidate["candidate_id"], {}
                            ).get("line_ids", [])
                            if line in lines
                        )[:2400],
                    }
                    for candidate in candidates
                ],
                "order_review": order_review,
                "lines": [{"id": line, "text": lines[line]["text"]} for line in order],
                "reason": annotation.get("reason", ""),
                "segments": annotation.get("segments", []),
                "snapshot_sha256": snapshot_hash,
                "reviewed": bool(annotation)
                and recorded.get("annotation_sha256") == _digest(annotation)
                and recorded.get("snapshot_sha256") == snapshot_hash,
                "checked_at": recorded.get("checked_at"),
            }
        )
    return (
        {
            "revision": hashlib.sha256(
                annotations_raw + pages_raw + report_raw
            ).hexdigest(),
            "cases": cases,
            "reviewed_count": sum(case["reviewed"] for case in cases),
            "needs_rerun": hashlib.sha256(annotations_raw).hexdigest()
            != report["annotations_sha256"],
        },
        annotations,
        annotation_path,
        audit,
        audit_path,
    )


def load_review(workshop):
    return _snapshot(workshop)[0]


def save_review(workshop, request):
    fields = {"revision", "page_key", "tables", "line_order", "reason", "confirmed"}
    if (
        not isinstance(request, dict)
        or set(request) != fields
        or request["confirmed"] is not True
    ):
        raise ValueError(
            "Conferma il confronto con la pagina sorgente prima di salvare."
        )
    state, annotations, path, audit, audit_path = _snapshot(workshop)
    if request["revision"] != state["revision"]:
        raise ReviewConflict(
            "I risultati o le annotazioni sono cambiati. Riapri il controllo manuale."
        )
    case = next((c for c in state["cases"] if c["key"] == request["page_key"]), None)
    if case is None:
        raise ValueError("Pagina non disponibile per il controllo.")
    if (
        not isinstance(request["reason"], str)
        or not 1 <= len(request["reason"].strip()) <= 1000
    ):
        raise ValueError(
            "Aggiungi una motivazione del controllo (massimo 1000 caratteri)."
        )
    submitted = request["tables"]
    if not isinstance(submitted, list) or len(submitted) != len(case["tables"]):
        raise ValueError("Controlla tutti i candidati tabellari della pagina.")
    candidates = {t["candidate_id"]: t for t in case["tables"]}
    reviewed_tables = {}
    for table in submitted:
        if not isinstance(table, dict) or set(table) != {
            "candidate_id",
            "classification",
            "reason",
        }:
            raise ValueError("Decisione tabellare non valida.")
        candidate_id = table["candidate_id"]
        if (
            not isinstance(candidate_id, str)
            or candidate_id not in candidates
            or candidate_id in reviewed_tables
        ):
            raise ValueError("Candidato tabellare assente o duplicato.")
        if table["classification"] not in {"table", "not_table"}:
            raise ValueError("Scegli tabella oppure falso positivo per ogni candidato.")
        if (
            not isinstance(table["reason"], str)
            or not 1 <= len(table["reason"].strip()) <= 1000
        ):
            raise ValueError(
                "Motiva ogni decisione tabellare (massimo 1000 caratteri)."
            )
        reviewed_tables[candidate_id] = {
            "candidate_id": candidate_id,
            "bbox": candidates[candidate_id]["bbox"],
            "classification": table["classification"],
            "reason": table["reason"].strip(),
        }
    order = request["line_order"]
    if case["order_review"]:
        ids = {line["id"] for line in case["lines"]}
        if (
            not isinstance(order, list)
            or not all(isinstance(line, str) for line in order)
            or len(order) != len(ids)
            or set(order) != ids
        ):
            raise ValueError("L'ordine deve contenere ogni riga una sola volta.")
    elif order is not None:
        raise ValueError("Questa pagina non richiede una revisione dell'ordine.")
    index = next(
        (
            i
            for i, a in enumerate(annotations["annotations"])
            if (a["document_id"], a["page_number"])
            == (case["document_id"], case["page_number"])
        ),
        None,
    )
    original = annotations["annotations"][index] if index is not None else {}
    annotation = original | {
        "document_id": case["document_id"],
        "source_sha256": case["source_sha256"],
        "page_number": case["page_number"],
        "reason": request["reason"].strip(),
        "evidence": original.get("evidence")
        or f"Confronto con PDF e rendering della fase 3, pagina {case['page_number']}.",
    }
    if reviewed_tables:
        annotation["tables"] = [
            reviewed_tables[t["candidate_id"]] for t in case["tables"]
        ]
    if order is not None:
        annotation["line_order"] = order
    changed = annotation != original
    if index is None:
        annotations["annotations"].append(annotation)
    else:
        annotations["annotations"][index] = annotation
    NativeAnnotationSet.model_validate(annotations)
    audit.setdefault("reviews", {})[case["key"]] = {
        "checked_at": datetime.now(UTC).isoformat(),
        "annotation_sha256": _digest(annotation),
        "snapshot_sha256": case["snapshot_sha256"],
    }
    _atomic(audit_path, audit)
    if changed:
        _atomic(path, annotations)
    return load_review(workshop) | {"saved_page": case["key"], "changed": changed}
