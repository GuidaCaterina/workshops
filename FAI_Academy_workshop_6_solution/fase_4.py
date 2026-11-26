"""Phase 4: start the RAG chat or run client questions."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--question", "--domanda", dest="domanda", nargs="+", help="Benchmark IDs, e.g. 17 18 20")
    parser.add_argument("--embedding", choices=["Small", "Large", "MiniLM"], default="Small")
    parser.add_argument("--candidates", "--candidati", dest="candidati", type=int, default=10)
    parser.add_argument("--final", "--finali", dest="finali", type=int, default=3)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--check", "--verifica", dest="verifica", action="store_true", help="Local checks only; no API calls")
    args = parser.parse_args()
    os.environ.update(RAG_ENABLED="true", RAG_EMBEDDING=args.embedding,
                      RAG_CANDIDATES=str(args.candidati), RAG_FINAL=str(args.finali))
    from municipal_assistant.rag import initialize_retrieval
    count = initialize_retrieval()
    if args.verifica:
        print(f"Ready: {args.embedding}, {count} chunks; k={args.candidati}, n={args.finali}. APIs not checked.")
        return 0
    if args.benchmark or args.domanda:
        from municipal_assistant.assistant import answer_turn
        from scripts.retrieval.fase_2 import cell
        questions = json.loads((ROOT / "scripts/retrieval/domande_cliente.json").read_text(encoding="utf-8"))
        ids = set(args.domanda or [q["id"] for q in questions])
        if ids - {q["id"] for q in questions}:
            raise ValueError("Unknown question ID")
        if "18" in ids:
            ids.add("17")  # Q18 corrects details in the turn after Q17.
        prior17 = None
        print("| Question | Expected behaviour | Answer | Outcome |", flush=True)
        print("| --- | --- | --- | --- |", flush=True)
        for q in questions:
            if q["id"] not in ids:
                continue
            history, state = [], None
            query = q["question"]
            if q["id"] == "18":
                history = [*prior17["messages"], {"role":"assistant", "content":prior17["answer"]}]
                state = prior17["state"]
                query = query.removeprefix("After 17: ")
            result = answer_turn(query, history, f"benchmark-{q['id']}", prior_state=state)
            if q["id"] == "17":
                prior17 = result
            print(f"| {q['id']}: {cell(query)} | {cell(q['expected'])} | {cell(result['answer'])} | Evaluate against the sources |", flush=True)
        return 0
    from municipal_assistant.frontend.web import main as chat_main
    sys.argv = [sys.argv[0], "--port", str(args.port), "--root", str(ROOT)]
    if args.open:
        sys.argv.append("--open")
    print("RAG mode: information from documents; no administrative requests are submitted.", flush=True)
    chat_main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
