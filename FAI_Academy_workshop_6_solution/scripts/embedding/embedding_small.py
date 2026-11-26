"""Small: all chunks in collection embedding_small."""
from .embedding_comune import esegui

if __name__ == '__main__':
    raise SystemExit(esegui('openai/text-embedding-3-small', 'embedding_small', 1536))
