"""Large: all chunks in collection embedding_large."""
from .embedding_comune import esegui

if __name__ == '__main__':
    raise SystemExit(esegui('openai/text-embedding-3-large', 'embedding_large', 3072))
