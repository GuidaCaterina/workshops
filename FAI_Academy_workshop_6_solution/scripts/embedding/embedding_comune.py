"""Reads the Workshop 5 chunks, embeds them and stores them in local Qdrant."""

import argparse
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import httpx
import tiktoken
from dotenv import dotenv_values
from openai import OpenAI
from qdrant_client import QdrantClient, models
from municipal_assistant.citations import source_metadata

WORKSHOP = Path(__file__).resolve().parents[2]


def leggi_chunk():
    pointer_path = WORKSHOP / "output/latentia-documents/exports/all/current.json"
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    path = pointer_path.parent / pointer["run_path"] / "chunks.jsonl"
    chunks = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
              if line.strip()]
    if not chunks or len({c['chunk_id'] for c in chunks}) != len(chunks):
        raise ValueError("Empty export or duplicate IDs: check fase_1.py.")
    for chunk in chunks:
        if not chunk['text'].strip() or chunk['metadata']['extraction_status'] != 'ok':
            raise ValueError("The export contains unusable chunks.")
    return chunks


def crea_punti(batch, response, model, dimensions):
    # The API response index maps each vector to its input text.
    vectors = {item.index: item.embedding for item in response.data}
    if len(response.data) != len(batch) or set(vectors) != set(range(len(batch))):
        raise ValueError("Incomplete API response: batch not saved.")
    if any(len(vector) != dimensions for vector in vectors.values()):
        raise ValueError("Unexpected vector dimensions: batch not saved.")
    return [models.PointStruct(
        id=str(uuid5(NAMESPACE_URL, chunk['chunk_id'])),
        vector=vectors[i],
        payload={**chunk, 'metadata': source_metadata(chunk['metadata'], WORKSHOP),
                 'embedding_model': model},
    ) for i, chunk in enumerate(batch)]


def esegui(model, collection, dimensions):
    parser = argparse.ArgumentParser(description=f"Index all chunks with {model}.")
    parser.add_argument('--check', '--verifica', dest='verifica', action='store_true',
                        help='Check the export and model access without generating vectors.')
    args = parser.parse_args()
    db = None
    try:
        chunks = leggi_chunk()
        cfg = dotenv_values(WORKSHOP / '.env')
        key = cfg.get('OPENAI_API_KEY')
        if not key:
            raise ValueError('Set OPENAI_API_KEY in workshop_6/.env.')
        base = cfg.get('OPENAI_BASE_URL') or 'https://openrouter.ai/api/v1'
        catalog = httpx.get(base + '/models/user',
                            params={'output_modalities': 'embeddings'},
                            headers={'Authorization': f'Bearer {key}'}, timeout=30)
        catalog.raise_for_status()
        available = {m['id']: m for m in catalog.json()['data']}
        if model not in available:
            raise ValueError(f'{model} is not listed among the models allowed for this key.')

        # MiniLM uses a different tokenizer from the Workshop 5 token counts.
        if 'minilm' in model:
            from tokenizers import Tokenizer
            tokenizer = Tokenizer.from_pretrained('sentence-transformers/all-MiniLM-L6-v2')
            tokenizer.no_truncation()
            counts = [len(tokenizer.encode(c['text']).ids) for c in chunks]
        else:
            tokenizer = tiktoken.get_encoding('cl100k_base')
            counts = [len(tokenizer.encode(c['text'])) for c in chunks]
        limit = available[model]['context_length']
        too_long = [c['chunk_id'] for c, n in zip(chunks, counts) if n > limit]
        if too_long:
            raise ValueError(f'{len(too_long)} chunks exceed {limit} tokens. '
                             'No text was truncated; review the inputs before continuing.')
        print(f'{model}: {len(chunks)} chunks, maximum {max(counts)} tokens; '
              f'destination {WORKSHOP / "qdrant_db"} / {collection}', flush=True)
        if args.verifica:
            print('Check complete. No vectors generated or data written.')
            return 0

        db = QdrantClient(path=str(WORKSHOP / 'qdrant_db'))
        if not db.collection_exists(collection):
            db.create_collection(collection, vectors_config=models.VectorParams(
                size=dimensions, distance=models.Distance.COSINE))
        config = db.get_collection(collection).config.params.vectors
        if config.size != dimensions or config.distance != models.Distance.COSINE:
            raise ValueError('The collection configuration does not match the model.')
        if db.count(collection, exact=True).count:
            raise ValueError('Collection already populated: stopping to avoid repeated costs '
                             'or mixing exports. No data deleted.')

        with OpenAI(api_key=key, base_url=base, max_retries=2, timeout=60) as api:
            for start in range(0, len(chunks), 16):
                batch = chunks[start:start + 16]
                response = api.embeddings.create(model=model,
                    input=[c['text'] for c in batch], encoding_format='float')
                points = crea_punti(batch, response, model, dimensions)
                db.upsert(collection_name=collection, points=points, wait=True)
                print(f'Saved {start + len(batch)}/{len(chunks)} chunks', flush=True)
        count = db.count(collection, exact=True).count
        if count != len(chunks):
            raise ValueError('Final count does not match the corpus.')
        print(f'Indexed {count} chunks in {collection}.')
        return 0
    finally:
        if db is not None:
            db.close()
