"""Bonus: links come from metadata, never from model-generated URLs."""
from pathlib import Path
import re
from urllib.parse import quote


def source_metadata(metadata, root):
    meta = dict(metadata)
    relative = Path(meta.get("source_path", ""))
    root = Path(root).resolve()
    path = (root / relative).resolve()
    allowed = (root / "data/latentia/documents").resolve()
    pages = meta.get("page_numbers", [])
    if (not path.is_relative_to(allowed) or not path.is_file()
            or path.suffix.lower() != ".pdf" or not pages
            or any(type(p) is not int or p < 1 for p in pages)):
        raise ValueError("Missing or invalid source/pages: check the Workshop 5 export.")
    url = "/artifacts/" + quote(path.relative_to(root).as_posix(), safe="/")
    meta.update(source_file=path.name, document_link=url,
                page_links=[{"page": p, "url": f"{url}#page={p}"} for p in sorted(set(pages))])
    return meta


def cite_answer(answer, selected):
    """Validates [n] references and adds only sources actually cited."""
    numbers = list(dict.fromkeys(int(n) for n in re.findall(r"\[(\d+)\]", answer)))
    if any(n < 1 or n > len(selected) for n in numbers):
        raise ValueError("The answer cites a source that is not in the context.")
    sources, lines = [], []
    for n in numbers:
        meta = selected[n-1]["metadata"]
        if not meta.get("source_file") or not meta.get("page_links"):
            raise ValueError("Source-link metadata missing: run fase_bonus.py.")
        sources.append({"number": n, "file": meta["source_file"], "pages": meta["page_links"]})
        for link in meta["page_links"]:
            lines.append(f"[{n}] [{meta['source_file']} — p. {link['page']}]({link['url']})")
    if lines:
        answer += "\n\nSources:\n" + "\n".join(lines)
    return answer, sources
