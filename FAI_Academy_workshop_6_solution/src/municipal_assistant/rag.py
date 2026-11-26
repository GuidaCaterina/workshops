"""Phase 4: retrieval, reranking and grounded answers in the existing chat."""
import json
from functools import lru_cache
import os
import threading
import time
from pathlib import Path
from typing import Any

from openai import OpenAI
from qdrant_client import QdrantClient

from .client import AssistantError, call_model
from .citations import cite_answer
from .config import (PROJECT_ROOT, OPENAI_API_KEY, OPENAI_BASE_URL, MODEL_NAME,
                     ConfigurationError)
from .context import estimate_input_tokens, prepare_context
from .triage import state_from_input
from scripts.retrieval.fase_2 import MODELLI, vettori_ordinati
from scripts.rerank.fase_3 import RERANKER, associa_risultati, verifica_collezione

PROMPT = Path(__file__).with_name("prompts").joinpath("rag_answer_v1.txt").read_text(encoding="utf-8")
REWRITE = """Rewrite the current request as a standalone search question in its language.
First interpret its communicative intent in conversation context, regardless of language.
Resolve genuine references and retain resident details and corrections. Do not answer,
add facts or treat previous assistant answers as authoritative evidence.
If a necessary referent remains unclear, preserve the ambiguity instead of choosing
an arbitrary topic. Social exchanges, acknowledgements and system checks do not become
service questions just because an earlier turn discussed a service: preserve their intent.
For example, a duration question can refer to the procedure just discussed, whereas
an acknowledgement of the previous answer does not request more facts about it.
Return only the rewritten request, or the original message if no rewrite is needed."""

NO_INFO = "I do not have enough information in the supplied documents to answer this question."
OUTPUT_LIMIT = int(os.getenv("RAG_OUTPUT_TOKENS", "4096"))
CONTEXT_LIMIT = int(os.getenv("RAG_CONTEXT_TOKENS", "8192"))
DB_LOCK = threading.Lock()  # Local Qdrant allows only one client per storage path.


def settings():
    name = os.getenv("RAG_EMBEDDING", "Small")
    k, n = int(os.getenv("RAG_CANDIDATES", "10")), int(os.getenv("RAG_FINAL", "3"))
    if name not in MODELLI or not 1 <= n <= k:
        raise ConfigurationError("RAG: choose Small/Large/MiniLM and 1 <= final chunks <= candidates.")
    return name, k, n


@lru_cache(maxsize=None)
def validate_index(path, model, collection, dimensions):
    """Scan each collection once per process; restart after rebuilding the index."""
    if not path.is_dir():
        raise ConfigurationError("Database missing: complete phase 1 first.")
    with DB_LOCK:
        db = QdrantClient(path=str(path))
        try:
            return verifica_collezione(db, model, collection, dimensions, 1)
        finally:
            db.close()


def initialize_retrieval():
    """Validate the selected index at startup, before any paid requests."""
    name, k, _ = settings()
    count = validate_index(PROJECT_ROOT / "qdrant_db", *MODELLI[name])
    if count < k:
        raise ConfigurationError("The collection has fewer chunks than requested candidates.")
    return count


def retrieve(question, *, api_client=None):
    name, k, n = settings()
    initialize_retrieval()
    model, collection, dimensions = MODELLI[name]
    path = PROJECT_ROOT / "qdrant_db"
    if not path.is_dir():
        raise ConfigurationError("Database missing: complete phase 1.")
    # Reuse an injected client for these API calls.
    own = api_client is None
    api = api_client or OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL,
                              max_retries=2, timeout=60)
    try:
        with DB_LOCK:
            db = QdrantClient(path=str(path))
            try:
                response = api.embeddings.create(model=model, input=[question], encoding_format="float")
                vector = vettori_ordinati([x.model_dump() for x in response.data], 1, dimensions)[0]
                points = db.query_points(collection_name=collection, query=vector,
                                         limit=k, with_payload=True).points
                candidates = [{"chunk_id": p.payload["chunk_id"], "text": p.payload["text"],
                               "metadata": p.payload["metadata"], "score": p.score} for p in points]
            finally:
                db.close()
        if not candidates:
            return []
        response = api.post("/rerank", cast_to=dict[str, Any], body={
            "model": RERANKER, "query": question,
            "documents": [h["text"] for h in candidates], "top_n": len(candidates)})
        if response.get("model") not in (RERANKER, RERANKER.split("/")[-1]):
            raise ValueError("Unexpected reranker model")
        return associa_risultati(candidates, response)[:n]
    finally:
        if own:
            api.close()


def pack_context(question, hits, budget):
    """Keeps whole chunks without truncating conditions or exceptions."""
    selected = []
    def messages(rows):
        return [{"role": "user", "content": json.dumps({
            "question": question,
            "evidence": [{"citation": i, "chunk_id": h["chunk_id"], "text": h["text"],
                          "source": h["metadata"]} for i, h in enumerate(rows, 1)]}, ensure_ascii=False)}]
    if estimate_input_tokens(PROMPT, messages([]), MODEL_NAME) > budget:
        raise AssistantError("context_overflow", "The question exceeds the context budget.")
    for hit in hits:
        if estimate_input_tokens(PROMPT, messages([*selected, hit]), MODEL_NAME) <= budget:
            selected.append(hit)
    return messages(selected), selected


def rag_turn(query, history, request_id, *, prior_state=None, conversation_id=None,
             turn_number=None, api_client=None, **unused):
    started = time.perf_counter()
    budget = CONTEXT_LIMIT - OUTPUT_LIMIT
    if OUTPUT_LIMIT <= 0 or budget <= 0:
        raise ConfigurationError("The RAG budget must leave room for both input and output.")
    if len(history) % 2:
        raise ConfigurationError("History must contain complete turns.")
    old_id = prior_state.get("conversation_id") if isinstance(prior_state, dict) else getattr(prior_state, "conversation_id", None)
    cid = conversation_id or old_id or request_id
    state = state_from_input(prior_state, cid)
    turn = turn_number if turn_number is not None else max(state.turn_number, len(history)//2) + 1
    if state.conversation_id != cid or turn <= state.turn_number:
        raise ConfigurationError("Inconsistent conversation state.")
    standalone = query
    if history:
        messages, _, _, _ = prepare_context(REWRITE, history, query, budget,
                                            MODEL_NAME, "trim", api_client)
        rewrite = call_model(REWRITE, messages, api_client=api_client,
                             max_output_tokens=OUTPUT_LIMIT)
        standalone = rewrite.output_text
    hits = retrieve(standalone, api_client=api_client)
    messages, selected = pack_context(standalone, hits, budget)
    if hits and not selected:
        raise AssistantError("context_overflow", "No chunk fits the context budget: increase it or shorten the question.")
    answer, status = NO_INFO, "insufficient"
    sources = []
    if selected:
        response = call_model(PROMPT, messages, api_client=api_client,
                              max_output_tokens=OUTPUT_LIMIT)
        answer, status = response.output_text, "generated"
        if answer.startswith("NO_EVIDENCE:"):
            answer = answer.removeprefix("NO_EVIDENCE:").strip()
            if not answer:
                answer = NO_INFO
            status = "insufficient"
        else:
            answer, sources = cite_answer(answer, selected)
            if not sources:
                raise ValueError("Document-based answer has no citations: retry.")
    # Document mode does not create or submit administrative requests.
    state = state.model_copy(update={"turn_number": turn, "active_request": None})
    output = {"answer": answer, "fields": None, "urgency_level": None,
              "urgency_rationale": None, "request": None}
    return {"answer": answer, "state": state.model_dump(),
            "messages": [*history, {"role": "user", "content": query}],
            "raw_output": json.dumps(output, ensure_ascii=False), "structured_output": output,
            "estimated_tokens": estimate_input_tokens(PROMPT, messages, MODEL_NAME),
            "removed_turns": 0, "usage": None, "summary_usage": None,
            "attempts": [], "recovery_used": False,
            "latency_ms": round((time.perf_counter()-started)*1000, 3),
            "rag": {"status": status, "search_question": standalone,
                    "sources": sources, "selected_chunks": selected, "omitted_for_budget": len(hits)-len(selected)}}
