# Bonus — Citations and links

### Approved objectives

1. **Include the correct link in the answer:** add a link to the source supporting the information and verify that it opens the correct document.

### Running and verification

#### Rebuilding the vector DB

From the `workshop_6` folder, with the chat closed:

```powershell
.\.venv\Scripts\python.exe fase_bonus.py
```

1. Reads the export and checks files and page numbers.
2. Reads existing vectors and checks that text, model and identifiers match the corpus.
3. Builds a new DB with the same vectors and completed metadata.
4. Checks counts, metadata and vector directions used for cosine similarity, allowing for rounding tolerance.
5. Replaces the DB only after verification and preserves the original in `qdrant_db_before_bonus_<data>`.

**No new embedding calls:** provenance changes in the payload, not the text being represented. New phase 1 indexing runs also add the same metadata.

```powershell
.\.venv\Scripts\python.exe fase_4.py --open
.\.venv\Scripts\python.exe fase_4.py --question 06
```

Check that every document-based claim has the appropriate citation, that the source at the end of the answer matches, and that the link opens the specified PDF/page. A chunk spanning multiple pages exposes all its pages: we do not attempt to automatically locate the individual sentence.


## How links are built

`citations.py` reuses `source_path` and `page_numbers` from the validated export. Local URLs have the form `/artifacts/data/latentia/documents/file.pdf#page=N`; the existing server serves the PDF. The fictional civic URLs remain provenance, not clickable source destinations. Page navigation depends on the browser PDF viewer.

Each context passage has an ID. The model cites IDs; Python creates document names and URLs from metadata. Only cited passages are listed. Invalid IDs raise an error. The frontend displays local PDF links safely while treating other text as plain text.

New phase 1 indexing already creates source-link metadata. `fase_bonus.py` is a migration utility for older collections, not a required operation on every run. It checks the export, builds a new database reusing vectors, verifies vector directions and metadata, then swaps directories while keeping the original as a backup. Its rollback handler re-raises errors; it does not hide them.

Current state: all three collections contain 211 chunks with valid links. The 12 source PDFs are served successfully, and all 146 source references in the saved benchmark resolve to existing files and page numbers. These checks establish link validity, not that each cited passage entails every claim.
