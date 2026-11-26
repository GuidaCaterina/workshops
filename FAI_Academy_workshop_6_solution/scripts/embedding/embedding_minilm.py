"""MiniLM: all chunks in collection embedding_minilm."""
from .embedding_comune import esegui

if __name__ == '__main__':
    raise SystemExit(esegui('sentence-transformers/all-minilm-l6-v2', 'embedding_minilm', 384))
