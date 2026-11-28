"""Policy document ingestion: one uploaded PDF becomes searchable chunks.

Adapted from the workshop 5 document pipeline (native extraction, OCR
routing, OCR, tables, normalisation, chunking with provenance) and the
workshop 6 embeddings and local Qdrant index, with a new entry point for a
single PDF received over HTTP instead of a manifest-driven corpus.
"""
