"""Knowledge search over offer circulars, policies, manuals, past tickets and staff chats.

Default backend: local BM25 (works offline, used for tests and as fallback).
Optional backend: Gemini Enterprise (Discovery Engine) search, see enterprise_search.py.
Every result carries a validity status so expired or superseded offers are never quoted.
"""
import math, os, re
from datetime import date
from pathlib import Path

DOC_DIR = Path(__file__).resolve().parent.parent / "data" / "docs"
STOP = set("a an the is are of to for and or in on at with what how do does can i it this that".split())


def _tok(s):
    return [t.strip(".") for t in re.findall(r"[a-z0-9₹.]+", s.lower()) if t.strip(".") and t not in STOP]


def _parse(path: Path):
    text = path.read_text(encoding="utf-8")
    meta, body = {}, text
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        for line in fm.strip().splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    return meta, body.strip()


class LocalIndex:
    def __init__(self, today: date):
        self.today = today
        self.chunks = []
        docs = []
        for p in sorted(DOC_DIR.rglob("*.md")):
            meta, body = _parse(p)
            docs.append((meta, body))
        superseded = {m["supersedes"] for m, _ in docs if m.get("supersedes")}
        for meta, body in docs:
            status = self._status(meta, superseded)
            for sec in re.split(r"(?m)^## ", body):
                sec = sec.strip()
                if not sec:
                    continue
                title, _, content = sec.partition("\n")
                self.chunks.append(dict(
                    doc_id=meta.get("id"), doc_title=meta.get("title"), type=meta.get("type"),
                    date=meta.get("date"), status=status, section=title.strip(),
                    text=content.strip(), tokens=_tok(title + " " + content + " " + meta.get("title", "")),
                ))
        n = len(self.chunks)
        df = {}
        for c in self.chunks:
            for t in set(c["tokens"]):
                df[t] = df.get(t, 0) + 1
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self.avgdl = sum(len(c["tokens"]) for c in self.chunks) / max(n, 1)

    def _status(self, meta, superseded):
        if meta.get("id") in superseded:
            return "superseded"
        vf, vt = meta.get("valid_from"), meta.get("valid_to")
        if vt and date.fromisoformat(vt) < self.today:
            return "expired"
        if vf and date.fromisoformat(vf) > self.today:
            return "upcoming"
        return "current"

    def search(self, query, source_type=None, k=4):
        q = _tok(query)
        scored = []
        for c in self.chunks:
            if source_type and c["type"] != source_type:
                continue
            tf = {}
            for t in c["tokens"]:
                tf[t] = tf.get(t, 0) + 1
            s = 0.0
            for t in q:
                if t in tf:
                    s += self.idf.get(t, 0) * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(c["tokens"]) / self.avgdl))
            if s > 0:
                scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        return [dict(c, score=round(s, 2)) for s, c in scored[:k]]


_INDEX = None


def get_index(today: date):
    global _INDEX
    if _INDEX is None or _INDEX.today != today:
        _INDEX = LocalIndex(today)
    return _INDEX


def search_knowledge(query, today: date, source_type=None, k=4):
    backend = "local-bm25"
    results = None
    if os.getenv("GEMINI_ENTERPRISE_ENGINE_ID"):
        try:
            from .enterprise_search import enterprise_search
            results = enterprise_search(query, source_type=source_type, k=k)
            backend = "gemini-enterprise"
        except Exception as e:  # fall back so the demo never dies on a search error
            backend = f"local-bm25 (enterprise search failed: {type(e).__name__})"
    if results is None:
        results = get_index(today).search(query, source_type, k)
    out = []
    for r in results:
        out.append(dict(
            source_id=r["doc_id"], source_title=r["doc_title"], source_type=r["type"],
            source_date=r["date"], status=r["status"], section=r["section"],
            text=r["text"][:700],
        ))
    conflict = None
    statuses = {r["status"] for r in out}
    types = {r["source_type"] for r in out}
    if out and (statuses & {"expired", "superseded"} or ("chats" in types and "offers" in types)):
        conflict = ("Sources disagree or include old material. Use only items with status 'current' from official "
                    "circulars or policies. Mention the conflict briefly and say which source you used.")
    return dict(backend=backend, results=out, conflict_warning=conflict)
