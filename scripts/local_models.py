#!/usr/bin/env python3
"""The local model catalog (catalog/local-models.json; Frey T-0209, AD182): the weekly draft, the check,
and the reviewed entries promoted into the catalog.

    python3 scripts/local_models.py draft --out draft/            # network: Hugging Face, ModelScope, models.dev
    python3 scripts/local_models.py check catalog/local-models.json
    python3 scripts/local_models.py promote draft/local-models.draft.json --pick ID [--pick ID …] \\
        --into catalog/local-models.json --date YYYY-MM-DD

The draft is a proposal, never the catalog: a person reads draft/review.md (each candidate's downloads,
trend, licence, files, what ModelScope and models.dev say), changes what is wrong in the draft's entries
(the name, the licence class, `recommended`) and promotes the ones to keep. `check` is what the catalog
must pass (the same rules Frey reads it by: `frey_app::local_catalog`) — run it before every commit.

How the draft is made (the decision catalog's way, T-0124's make_catalog.py, for every class):
- the candidates: Hugging Face's models with a GGUF file (`filter=gguf`) of each class's task
  (`pipeline_tag`), the most downloaded first, and the trending ones; a repository split into parts or
  without a single file of a known quantisation is left out (said);
- each candidate read at a commit: the address pinned to that commit, each file's SHA-256 its LFS oid and
  its size from the same tree (never typed by hand); a vision model's projector (`mmproj…`) beside it;
- the memory it needs: the file in memory, the context's cache and the server — an estimate, said as one;
- the licence from the card (`cardData.license`): open (Apache-2.0, MIT, BSD, CC-BY-4.0…), non-commercial
  (CC-BY-NC-…), conditional (anything else — read the licence); only open ones may be recommended;
- the popularity (the catalog's order within a class): Hugging Face's downloads plus ModelScope's;
- ModelScope: the same repository name looked up there (`modelscope` written only when the name there is
  another one; found under the same name, nothing is written: Frey takes that name);
- models.dev: what it says of the base model (context, tools, reasoning, modalities) goes to the review
  only (`models_dev` is left empty until its value is agreed).

Only the standard library. Exit code 0; 1 when `check` finds something wrong or the network fails.
"""
import argparse
import datetime
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

SCHEMA = 1
CLASSES = ("chat", "embed", "rerank", "vision", "ocr", "asr", "tts")
HF = "https://huggingface.co"
MS = "https://modelscope.cn"
MODELS_DEV = "https://models.dev/api.json"
USER_AGENT = "agent-catalog-local-models (+https://github.com/lannerk/agent-catalog)"
# Each class: the Hugging Face tasks its candidates come from, the quantisations tried in order, the most
# context a server is started with.
TASKS = {
    "chat": (["text-generation"], ["Q4_K_M", "Q4_K_S", "Q5_K_M", "Q8_0"], 32768),
    "embed": (["feature-extraction", "sentence-similarity"], ["Q8_0", "F16", "Q4_K_M"], 8192),
    "rerank": (["text-ranking"], ["Q8_0", "F16", "Q4_K_M"], 8192),
    "vision": (["image-text-to-text"], ["Q4_K_M", "Q4_K_S", "Q5_K_M", "Q8_0"], 32768),
    "ocr": (["image-text-to-text", "image-to-text"], ["Q8_0", "Q4_K_M", "F16"], 16384),
    "asr": (["automatic-speech-recognition"], ["Q8_0", "Q4_K_M", "F16"], 8192),
    "tts": (["text-to-speech"], ["Q8_0", "Q4_K_M", "F16"], 8192),
}
ENTRY_KEYS = {"id", "name", "maker", "base", "class", "llama_cpp", "memory_gb", "vram_gb", "license",
              "languages", "recommended", "source", "modelscope", "models_dev"}
GGUF_KEYS = {"url", "file", "sha256", "size", "context", "mmproj"}
MMPROJ_KEYS = {"url", "file", "sha256", "size"}
LICENSE_KEYS = {"id", "url", "class", "note"}


def http_json(url, method="GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, None


# ---------------------------------------------------------------- the check (Frey's rules)

def _sha(s):
    return isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s) is not None


def _plain(s):
    return isinstance(s, str) and s not in ("", ".", "..") and "/" not in s and "\\" not in s


def _https(s):
    return isinstance(s, str) and s.startswith("https://")


def entry_problem(e):
    """What is wrong with one entry (None: nothing). The same rules as Frey's `local_catalog::check`."""
    if not isinstance(e, dict):
        return "not an object"
    unknown = set(e) - ENTRY_KEYS
    if unknown:
        return f"keys not in the format: {sorted(unknown)}"
    for k in ("id", "name", "maker", "base", "class", "memory_gb", "vram_gb", "license", "languages",
              "recommended", "source"):
        if k not in e:
            return f"no {k}"
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", e["id"] or ""):
        return "an id is lowercase letters, digits, - and ."
    if e["class"] not in CLASSES:
        return f"class {e['class']!r} (one of {', '.join(CLASSES)})"
    for k in ("memory_gb", "vram_gb"):
        if not isinstance(e[k], int) or isinstance(e[k], bool) or e[k] < 1:
            return f"{k} is a whole number of GB, 1 or more"
    lic = e["license"]
    if not isinstance(lic, dict) or set(lic) - LICENSE_KEYS or not {"id", "url", "class"} <= set(lic):
        return "license is {id, url, class[, note]}"
    if lic["class"] not in ("open", "non_commercial", "conditional"):
        return f"licence class {lic['class']!r}"
    if not isinstance(e["recommended"], bool):
        return "recommended is true or false"
    if e["recommended"] and lic["class"] != "open":
        return "recommended with a licence that is not open (restricted ones are listed, never recommended)"
    if e["recommended"] and "llama_cpp" not in e:
        return "recommended without a file to install"
    if not isinstance(e["languages"], list) or not all(isinstance(x, str) for x in e["languages"]):
        return "languages is a list of strings"
    if not _https(e["source"]):
        return "source is an https:// address"
    for k in ("modelscope", "models_dev"):
        if k in e and (not isinstance(e[k], str) or not e[k]):
            return f"{k} is a non-empty string when written"
    g = e.get("llama_cpp")
    if g is not None:
        if not isinstance(g, dict) or set(g) - GGUF_KEYS or not {"url", "file", "sha256", "size", "context"} <= set(g):
            return "llama_cpp is {url, file, sha256, size, context[, mmproj]}"
        if not _https(g["url"]) or not _sha(g["sha256"]) or not _plain(g["file"]):
            return "llama_cpp: an https:// address, a SHA-256 of 64 lowercase hex digits, a file name without a path"
        if not isinstance(g["size"], int) or g["size"] < 1 or not isinstance(g["context"], int) or g["context"] < 1:
            return "llama_cpp: size and context are whole numbers above 0"
        p = g.get("mmproj")
        if p is not None:
            if not isinstance(p, dict) or set(p) != MMPROJ_KEYS:
                return "llama_cpp.mmproj is {url, file, sha256, size}"
            if not _https(p["url"]) or not _sha(p["sha256"]) or not _plain(p["file"]) or not isinstance(p["size"], int) or p["size"] < 1:
                return "llama_cpp.mmproj: an https:// address, a SHA-256, a plain file name, a size"
            if not p["file"].startswith("mmproj"):
                return "llama_cpp.mmproj: the projector's file name starts with mmproj (llama.cpp's router finds it so)"
    return None


def check(doc):
    """The catalog whole: the problems found, each a line (empty: good)."""
    out = []
    if not isinstance(doc, dict):
        return ["not an object"]
    if doc.get("schema") != SCHEMA:
        out.append(f"schema {doc.get('schema')!r} (this format is {SCHEMA})")
    try:
        datetime.date.fromisoformat(doc.get("version", ""))
    except (TypeError, ValueError):
        out.append("version is a date (YYYY-MM-DD)")
    extra = set(doc) - {"schema", "version", "models"}
    if extra:
        out.append(f"keys not in the format: {sorted(extra)}")
    models = doc.get("models")
    if not isinstance(models, list):
        return out + ["models is a list"]
    seen = set()
    for i, e in enumerate(models):
        what = f"models[{i}] ({e.get('id')!r})" if isinstance(e, dict) else f"models[{i}]"
        p = entry_problem(e)
        if p:
            out.append(f"{what}: {p}")
            continue
        if e["id"] in seen:
            out.append(f"{what}: the id twice")
        seen.add(e["id"])
    return out


# ---------------------------------------------------------------- the draft

def memory_gb(size):
    # The file in memory, the context's cache and the server: an estimate (make_catalog.py's).
    return max(1, math.ceil(size / 1e9 * 1.2 + (0.5 if size < 1.5e9 else 1.5)))


def vram_gb(size):
    # All of it on the graphics card: the weights and a cache of the context it starts with.
    return max(1, math.ceil(size / 1e9 * 1.1 + 0.5))


SPDX = {"apache-2.0": "Apache-2.0", "mit": "MIT", "bsd-2-clause": "BSD-2-Clause", "bsd-3-clause": "BSD-3-Clause",
        "cc-by-4.0": "CC-BY-4.0", "cc0-1.0": "CC0-1.0", "unlicense": "Unlicense", "isc": "ISC", "mpl-2.0": "MPL-2.0",
        "bsl-1.0": "BSL-1.0", "zlib": "Zlib", "artistic-2.0": "Artistic-2.0", "cc-by-sa-4.0": "CC-BY-SA-4.0",
        "ecl-2.0": "ECL-2.0", "postgresql": "PostgreSQL", "ncsa": "NCSA"}


def licence(card, repo):
    lid = str(card.get("license") or "unstated").lower()
    url = str(card.get("license_link") or f"{HF}/{repo}")
    if not url.startswith("https://"):
        url = f"{HF}/{repo}/blob/main/{url.lstrip('./')}"
    if lid in SPDX:
        return {"id": SPDX[lid], "url": url, "class": "open"}
    if lid.startswith("cc-by-nc"):
        return {"id": lid.upper(), "url": url, "class": "non_commercial"}
    return {"id": str(card.get("license_name") or lid), "url": url, "class": "conditional",
            "note": "read the licence: it is not one of the open ones the catalog recommends"}


def slug(text):
    s = re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-.")
    return re.sub(r"-{2,}", "-", s) or "model"


# Parts of a repository that are not the model a server loads by itself.
NOT_THE_MODEL = re.compile(r"mmproj|tokenizer|vocoder|codec|encoder|decoder|draft|(^|[-_])mtp[-_]|(^|[-_])vae[-_.]|imatrix", re.I)
QUANT = re.compile(r"[-_.](i?q\d[a-z0-9_]*|f16|bf16|f32)\.gguf$", re.I)


def stem(name):
    """`Qwen3-4B-GGUF` / `Qwen3-4B-Q4_K_M.gguf` → `qwen3-4b`."""
    n = re.sub(r"\.gguf$", "", name, flags=re.I)
    n = re.sub(r"[-_.](i?q\d[a-z0-9_]*|f16|bf16|f32)$", "", n, flags=re.I)
    n = re.sub(r"[-_]gguf$", "", n, flags=re.I)
    return n.lower()


def pick_file(tree, quants, repo=""):
    """The model file of the first quantisation in `quants` that has a single file (not split, not a
    projector or another part), the one named like the repository first; and the projector beside it."""
    files = [f for f in tree if f.get("type") == "file" and f.get("path", "").lower().endswith(".gguf")
             and "/" not in f["path"]]
    model_files = [f for f in files if not NOT_THE_MODEL.search(f["path"])
                   and not re.search(r"-\d{5}-of-\d{5}\.gguf$", f["path"])]
    want = stem(repo.split("/")[-1])
    chosen = None
    for q in quants:
        hit = [f for f in model_files if re.search(rf"[-_.]{re.escape(q)}\.gguf$", f["path"], re.I)]
        if hit:
            chosen = min(hit, key=lambda f: (stem(f["path"]) != want, not stem(f["path"]).startswith(want[:8]),
                                             len(f["path"])))
            break
    proj = [f for f in files if "mmproj" in f["path"].lower()]
    proj.sort(key=lambda f: (0 if re.search(r"f16", f["path"], re.I) else 1 if "q8" in f["path"].lower() else 2, f["path"]))
    return chosen, (proj[0] if proj else None)


# A copy changed to answer what the original refuses: listed for the review, never first.
MODIFIED = re.compile(r"abliterat|uncensor|heretic|nsfw|unfilter|jailbr", re.I)


def lfs(f):
    l = f.get("lfs") or {}
    return l.get("oid") or f.get("oid"), l.get("size") or f.get("size")


class Draft:
    """The draft's reads; `get` is replaced in the tests by recorded answers."""

    def __init__(self, get=None, per_class=8, repos=None):
        self.get = get or http_json
        self.per_class = per_class
        # Repositories a person named (`--repo class=owner/name`): these, in this order, in place of the lists.
        self.repos = repos or {}
        self.notes = []
        self._models_dev = None

    def candidates(self, cls):
        tasks, _, _ = TASKS[cls]
        seen, out = set(), []
        for task in tasks:
            for sort in ("downloads", "trendingScore"):
                q = urllib.parse.urlencode({"filter": "gguf", "pipeline_tag": task, "sort": sort,
                                            "direction": -1, "limit": self.per_class * 2})
                status, body = self.get(f"{HF}/api/models?{q}")
                if status != 200 or not isinstance(body, list):
                    raise RuntimeError(f"Hugging Face models ({task}, {sort}): HTTP {status}")
                for m in body:
                    rid = m.get("id") or m.get("modelId")
                    if not rid or rid in seen:
                        continue
                    if cls == "ocr" and "ocr" not in (rid.lower() + " " + " ".join(m.get("tags") or [])).lower():
                        continue
                    if cls == "vision" and "ocr" in rid.lower():
                        continue
                    seen.add(rid)
                    out.append(rid)
        return out[: self.per_class * 2]

    def models_dev(self):
        if self._models_dev is None:
            status, body = self.get(MODELS_DEV)
            self._models_dev = {}
            if status == 200 and isinstance(body, dict):
                for provider in body.values():
                    for mid, m in (provider.get("models") or {}).items():
                        self._models_dev.setdefault(mid.lower().split("/")[-1], m)
            else:
                self.notes.append(f"models.dev: HTTP {status}, nothing of it in the review")
        return self._models_dev

    def modelscope(self, repo):
        status, body = self.get(f"{MS}/api/v1/models/{repo}")
        if status == 200 and isinstance(body, dict) and (body.get("Code") in (200, None)) and body.get("Data"):
            return True, body["Data"].get("Downloads")
        return False, None

    def entry(self, cls, repo, date):
        _, quants, max_context = TASKS[cls]
        status, info = self.get(f"{HF}/api/models/{repo}")
        if status != 200 or not isinstance(info, dict):
            return None, f"{repo}: HTTP {status}"
        sha = info.get("sha")
        if not sha:
            return None, f"{repo}: no commit"
        status, tree = self.get(f"{HF}/api/models/{repo}/tree/{sha}?recursive=true")
        if status != 200 or not isinstance(tree, list):
            return None, f"{repo}: its files: HTTP {status}"
        chosen, proj = pick_file(tree, quants, repo)
        card = info.get("cardData") or {}
        card = self.with_base_licence(card)
        if cls == "asr":
            # Speech recognition: llama.cpp's server transcribes only over its /v1/realtime websocket
            # (no /v1/audio/transcriptions, README b12182 and today's): listed, not installed.
            return self.listed(cls, repo, info, card, date,
                               "listed only: llama.cpp's server does not transcribe over HTTP", chosen), None
        if cls == "tts" and (chosen is None or proj is None):
            # llama.cpp speaks with a model and its codec beside it (docs/multimodal/tts.md: the codec is
            # the projector); a repository without one is another engine's (audio.cpp, speech.cpp…).
            return self.listed(cls, repo, info, card, date,
                               "listed only: no codec (mmproj) beside it, not a llama.cpp speech model", chosen), None
        if chosen is None:
            return None, f"{repo}: no single file of {', '.join(quants)}"
        oid, size = lfs(chosen)
        if not _sha(oid or "") or not size:
            return None, f"{repo}: {chosen['path']} has no LFS SHA-256"
        base = card.get("base_model")
        base = base[0] if isinstance(base, list) and base else base
        base = base if isinstance(base, str) and base else repo
        context = (info.get("gguf") or {}).get("context_length") or 8192
        g = {"url": f"{HF}/{repo}/resolve/{sha}/{urllib.parse.quote(chosen['path'])}",
             "file": chosen["path"], "sha256": oid, "size": int(size),
             "context": int(min(context, max_context))}
        total = int(size)
        if cls in ("vision", "ocr") and proj is None:
            return None, f"{repo}: a {cls} model without a projector (mmproj…)"
        if proj is not None and cls in ("vision", "ocr", "tts"):
            poid, psize = lfs(proj)
            if not _sha(poid or "") or not psize:
                return None, f"{repo}: {proj['path']} has no LFS SHA-256"
            # llama.cpp's router finds a projector by its name beginning with "mmproj" (README b12182).
            local = proj["path"] if proj["path"].lower().startswith("mmproj") else f"mmproj-{proj['path']}"
            g["mmproj"] = {"url": f"{HF}/{repo}/resolve/{sha}/{urllib.parse.quote(proj['path'])}",
                           "file": local, "sha256": poid, "size": int(psize)}
            total += int(psize)
        name = re.sub(r"[-_]gguf$", "", repo.split("/")[-1], flags=re.I)
        e = {"id": slug(name), "name": name, "maker": base.split("/")[0] if "/" in base else repo.split("/")[0],
             "base": base, "class": cls, "llama_cpp": g, "memory_gb": memory_gb(total), "vram_gb": vram_gb(total),
             "license": licence(card, base if "/" in base else repo),
             "languages": [x for x in (card.get("language") or []) if isinstance(x, str)]
             if isinstance(card.get("language"), list) else ([card["language"]] if isinstance(card.get("language"), str) else []),
             "recommended": False, "source": f"{HF}/{repo}"}
        on_ms, ms_downloads = self.modelscope(repo)
        md = self.models_dev().get(name.lower()) or {}
        review = {"id": e["id"], "repo": repo, "commit": sha, "class": cls,
                  "modified": bool(MODIFIED.search(repo)),
                  "hf_downloads": info.get("downloads") or 0, "hf_likes": info.get("likes") or 0,
                  "hf_trending": info.get("trendingScore"), "modelscope": "same name" if on_ms else "not found under the same name",
                  "ms_downloads": ms_downloads or 0, "file": chosen["path"], "size": int(size),
                  "projector": proj["path"] if proj and "mmproj" in g else None,
                  "licence": e["license"]["id"], "licence_class": e["license"]["class"],
                  "models_dev": {k: md.get(k) for k in ("limit", "tool_call", "reasoning", "modalities", "attachment")
                                 if k in md} or None,
                  "checked": date}
        return (e, review), None

    def with_base_licence(self, card):
        """A card that states no licence takes its base model's (a quantisation is under the original's)."""
        if card.get("license"):
            return card
        base = card.get("base_model")
        base = base[0] if isinstance(base, list) and base else base
        if not isinstance(base, str) or "/" not in base:
            return card
        status, info = self.get(f"{HF}/api/models/{base}")
        bc = (info or {}).get("cardData") or {} if status == 200 and isinstance(info, dict) else {}
        if not bc.get("license"):
            return card
        out = dict(card)
        for k in ("license", "license_name", "license_link"):
            if k in bc:
                out[k] = bc[k]
        out.setdefault("license_link", f"{HF}/{base}")
        return out

    def listed(self, cls, repo, info, card, date, why, chosen=None):
        """An entry listed only (no file Frey's engine runs): what it is and where it is."""
        base = card.get("base_model")
        base = base[0] if isinstance(base, list) and base else base
        base = base if isinstance(base, str) and base else repo
        name = re.sub(r"[-_]gguf$", "", repo.split("/")[-1], flags=re.I)
        # The size of the file it would run from (its quantisation's), else a quarter of what the repository holds.
        size = int(lfs(chosen)[1] or 0) if chosen else int((info.get("usedStorage") or 4e9) / 4)
        e = {"id": slug(name), "name": name, "maker": base.split("/")[0] if "/" in base else repo.split("/")[0],
             "base": base, "class": cls, "memory_gb": memory_gb(size), "vram_gb": vram_gb(size),
             "license": licence(card, base if "/" in base else repo),
             "languages": [x for x in (card.get("language") or []) if isinstance(x, str)]
             if isinstance(card.get("language"), list) else [], "recommended": False, "source": f"{HF}/{repo}"}
        review = {"id": e["id"], "repo": repo, "commit": info.get("sha") or "", "class": cls,
                  "modified": bool(MODIFIED.search(repo)), "hf_downloads": info.get("downloads") or 0,
                  "hf_likes": info.get("likes") or 0, "hf_trending": info.get("trendingScore"),
                  "modelscope": "—", "ms_downloads": 0, "file": f"({why})",
                  "size": 0, "projector": None, "licence": e["license"]["id"], "licence_class": e["license"]["class"],
                  "models_dev": None, "checked": date}
        return e, review

    def run(self, date):
        entries, reviews = [], []
        for cls in CLASSES:
            got = []
            if self.repos and cls not in self.repos:
                continue
            try:
                repos = self.repos.get(cls) or self.candidates(cls)
            except RuntimeError as err:
                self.notes.append(f"{cls}: {err}")
                continue
            for repo in repos:
                (r, why) = self.entry(cls, repo, date)
                if why:
                    self.notes.append(f"{cls}: {why} — left out")
                    continue
                got.append(r)
                if len(got) >= self.per_class and not self.repos:
                    break
            # The catalog's order within a class: the most downloaded first (Hugging Face and ModelScope).
            if not self.repos:
                got.sort(key=lambda x: (x[1]["modified"], -(x[1]["hf_downloads"] + x[1]["ms_downloads"])))
            ids = {e["id"] for e in entries}
            for e, rv in got:
                if e["id"] in ids:
                    e["id"] = slug(f"{e['id']}-{rv['repo'].split('/')[0]}")
                    rv["id"] = e["id"]
                ids.add(e["id"])
                entries.append(e)
                reviews.append(rv)
        return entries, reviews


def review_md(reviews, notes, date):
    lines = [f"# Local model catalog — draft of {date}", "",
             "Read each row; fix the entry in local-models.draft.json where it is wrong (name, licence class);",
             "set `recommended` only for open licences; promote the ones to keep (`local_models.py promote`).", ""]
    for cls in CLASSES:
        rows = [r for r in reviews if r["class"] == cls]
        lines += [f"## {cls}", "", "| id | repo @ commit | file | size | downloads (HF + MS) | trend | licence | ModelScope | models.dev |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(f"| {r['id']}{' (modified copy)' if r.get('modified') else ''} | {r['repo']} @ {r['commit'][:12]} | {r['file']}{' + ' + r['projector'] if r['projector'] else ''} "
                         f"| {r['size'] / 1e9:.2f} GB | {r['hf_downloads']} + {r['ms_downloads']} | {r['hf_trending']} "
                         f"| {r['licence']} ({r['licence_class']}) | {r['modelscope']} | {json.dumps(r['models_dev']) if r['models_dev'] else '—'} |")
        lines.append("")
    if notes:
        lines += ["## Left out", ""] + [f"- {n}" for n in notes] + [""]
    return "\n".join(lines)


def write_json(path, doc):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draft")
    d.add_argument("--out", required=True)
    d.add_argument("--per-class", type=int, default=8)
    d.add_argument("--date", default=datetime.date.today().isoformat())
    d.add_argument("--repo", action="append", default=[], metavar="CLASS=OWNER/NAME",
                   help="draft these repositories (in this order) in place of the popular ones")
    c = sub.add_parser("check")
    c.add_argument("file")
    p = sub.add_parser("promote")
    p.add_argument("draft")
    p.add_argument("--pick", action="append", required=True)
    p.add_argument("--into", required=True)
    p.add_argument("--date", default=datetime.date.today().isoformat())
    a = ap.parse_args(argv)
    if a.cmd == "check":
        with open(a.file, encoding="utf-8") as f:
            problems = check(json.load(f))
        for x in problems:
            print(f"local_models: {x}", file=sys.stderr)
        print(f"local_models: {a.file}: {'OK' if not problems else f'{len(problems)} problem(s)'}")
        return 1 if problems else 0
    if a.cmd == "draft":
        repos = {}
        for x in a.repo:
            cls, _, repo = x.partition("=")
            if cls not in CLASSES or repo.count("/") != 1:
                print(f"local_models: --repo {x!r}: CLASS=OWNER/NAME, CLASS one of {', '.join(CLASSES)}", file=sys.stderr)
                return 2
            repos.setdefault(cls, []).append(repo)
        dr = Draft(per_class=a.per_class, repos=repos)
        try:
            entries, reviews = dr.run(a.date)
        except (urllib.error.URLError, OSError) as err:
            print(f"local_models: the network: {err}", file=sys.stderr)
            return 1
        doc = {"schema": SCHEMA, "version": a.date, "models": entries}
        write_json(os.path.join(a.out, "local-models.draft.json"), doc)
        write_json(os.path.join(a.out, "review.json"), {"date": a.date, "candidates": reviews, "left_out": dr.notes})
        with open(os.path.join(a.out, "review.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(review_md(reviews, dr.notes, a.date))
        problems = check(doc)
        print(f"local_models: draft {a.date}: {len(entries)} candidates, {len(dr.notes)} left out; "
              f"check: {'OK' if not problems else '; '.join(problems)}")
        return 1 if problems else 0
    with open(a.draft, encoding="utf-8") as f:
        draft = json.load(f)
    try:
        with open(a.into, encoding="utf-8") as f:
            catalog = json.load(f)
    except FileNotFoundError:
        catalog = {"schema": SCHEMA, "version": a.date, "models": []}
    by_id = {e["id"]: e for e in draft["models"]}
    missing = [i for i in a.pick if i not in by_id]
    if missing:
        print(f"local_models: not in the draft: {', '.join(missing)}", file=sys.stderr)
        return 1
    kept = [e for e in catalog["models"] if e["id"] not in a.pick]
    catalog = {"schema": SCHEMA, "version": a.date, "models": kept + [by_id[i] for i in a.pick]}
    problems = check(catalog)
    if problems:
        for x in problems:
            print(f"local_models: {x}", file=sys.stderr)
        return 1
    write_json(a.into, catalog)
    print(f"local_models: {a.into}: {len(catalog['models'])} models ({len(a.pick)} promoted)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
