#!/usr/bin/env python3
"""Frey T-0209 ②: the local model catalog's draft from recorded answers (the shapes of Hugging Face's
/api/models, /api/models/<repo>, /tree/<commit>, ModelScope's /api/v1/models/<repo> and models.dev's
api.json, recorded on 2026-12-20, names changed), the check, and promote.

    python3 scripts/test_local_models.py
"""
import copy
import json
import os
import sys
import tempfile
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import local_models as lm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHA = "a" * 64


def lfs_file(path, size, oid=None):
    return {"type": "file", "oid": "0" * 40, "size": size, "path": path,
            "lfs": {"oid": oid or (format(abs(hash(path)) % (16 ** 12), "012x") + "b" * 52), "size": size,
                    "pointerSize": 135}}


def repo_answers(repo, files, task, downloads, licence="apache-2.0", base=None, context=40960):
    info = {"id": repo, "sha": "c0ffee" + "0" * 34, "downloads": downloads, "likes": 3, "pipeline_tag": task,
            "cardData": {"license": licence, "base_model": base or repo, "language": ["en", "zh"]},
            "gguf": {"context_length": context}}
    return info, files


class Recorded:
    """The answers by URL; every URL asked is kept."""

    def __init__(self):
        self.answers = {}
        self.asked = []

    def add(self, url, body, status=200):
        self.answers[url] = (status, body)

    def __call__(self, url, method="GET", body=None):
        self.asked.append(url)
        return self.answers.get(url, (404, None))


def listing(task, sort, ids, per_class):
    q = urllib.parse.urlencode({"filter": "gguf", "pipeline_tag": task, "sort": sort, "direction": -1,
                                "limit": per_class * 2})
    return f"{lm.HF}/api/models?{q}", [{"id": i, "tags": []} for i in ids]


def recorded(per_class=2):
    r = Recorded()
    repos = {
        "chat": [("acme/Small-Chat-GGUF", [lfs_file("Small-Chat-Q8_0.gguf", 900_000_000),
                                           lfs_file("Small-Chat-Q4_K_M.gguf", 600_000_000),
                                           lfs_file("Small-Chat-mmproj-Q8_0.gguf", 50_000_000),
                                           lfs_file("Small-Chat-Q4_K_M-00001-of-00002.gguf", 1)], 500),
                 ("bad/Big-Chat-abliterated-GGUF", [lfs_file("Big-Chat-abliterated-Q4_K_M.gguf", 9_000_000_000)], 9000)],
        "vision": [("acme/See-2B-GGUF", [lfs_file("See-2B-Q4_K_M.gguf", 1_200_000_000),
                                         lfs_file("See-2B-mmproj-F16.gguf", 400_000_000)], 700)],
        "asr": [("acme/Hear-1-gguf", [lfs_file("Hear-1-Q8_0.gguf", 10)], 40)],
        "tts": [("acme/Say-GGUF", [lfs_file("Say-Q8_0.gguf", 300_000_000), lfs_file("Say-codec-bf16-mmproj.gguf", 90_000_000)], 30),
                ("other/Speak-GGUF", [lfs_file("speak-q8_0.gguf", 100_000_000)], 20)],
    }
    by_task = {}
    for cls, (tasks, _, _) in lm.TASKS.items():
        for task in tasks:
            by_task.setdefault(task, []).extend(x[0] for x in repos.get(cls, []))
    for task, ids in by_task.items():
        for sort in ("downloads", "trendingScore"):
            url, body = listing(task, sort, ids, per_class)
            r.add(url, body)
    for cls, entries in repos.items():
        for repo, files, dl in entries:
            info, tree = repo_answers(repo, files, lm.TASKS[cls][0][0], dl,
                                      licence="cc-by-nc-4.0" if repo.startswith("bad/") else "apache-2.0")
            if repo == "acme/Say-GGUF":
                info["cardData"] = {"base_model": "acme/Say"}
            r.add(f"{lm.HF}/api/models/{repo}", info)
            r.add(f"{lm.HF}/api/models/{repo}/tree/{info['sha']}?recursive=true", tree)
    r.add(f"{lm.HF}/api/models/acme/Say", {"id": "acme/Say", "cardData": {"license": "mit"}})
    r.add(f"{lm.MS}/api/v1/models/acme/Small-Chat-GGUF", {"Code": 200, "Data": {"Downloads": 1000}})
    r.add(lm.MODELS_DEV, {"acme": {"models": {"small-chat": {"limit": {"context": 32768}, "tool_call": True}}}})
    return r


class DraftTest(unittest.TestCase):
    def test_a_draft_from_recorded_answers(self):
        r = recorded()
        entries, reviews = lm.Draft(get=r, per_class=2).run("2026-12-20")
        by = {e["id"]: e for e in entries}
        chat = by["small-chat"]
        # The file named like the repository, of the first quantisation tried; not the projector, not a part.
        self.assertEqual(chat["llama_cpp"]["file"], "Small-Chat-Q4_K_M.gguf")
        self.assertEqual(chat["llama_cpp"]["url"],
                         f"https://huggingface.co/acme/Small-Chat-GGUF/resolve/c0ffee{'0' * 34}/Small-Chat-Q4_K_M.gguf")
        self.assertEqual(chat["llama_cpp"]["size"], 600_000_000)
        self.assertEqual(chat["llama_cpp"]["context"], 32768, "the class's most, below the model's 40960")
        self.assertNotIn("mmproj", chat["llama_cpp"], "a chat model's projector is not fetched")
        self.assertEqual(chat["license"]["class"], "open")
        self.assertFalse(chat["recommended"], "the draft recommends nothing: a person does")
        self.assertEqual((chat["memory_gb"], chat["vram_gb"]), (2, 2))
        # The modified copy: listed for the review, after the others although more downloaded.
        self.assertEqual([e["id"] for e in entries if e["class"] == "chat"], ["small-chat", "big-chat-abliterated"])
        self.assertTrue(next(x for x in reviews if x["id"] == "big-chat-abliterated")["modified"])
        self.assertEqual(by["big-chat-abliterated"]["license"]["class"], "non_commercial")
        # A vision model: its projector beside it, named so llama.cpp's router finds it.
        see = by["see-2b"]["llama_cpp"]
        self.assertEqual(see["mmproj"]["file"], "mmproj-See-2B-mmproj-F16.gguf")
        self.assertTrue(see["mmproj"]["url"].endswith("/See-2B-mmproj-F16.gguf"))
        self.assertEqual(by["see-2b"]["memory_gb"], lm.memory_gb(1_600_000_000))
        # Speech recognition: listed only (llama.cpp's server does not transcribe over HTTP), its file or not.
        self.assertNotIn("llama_cpp", by["hear-1"])
        # Speech: a model with its codec, the licence of the model it quantises; one without a codec listed.
        say = by["say"]
        self.assertEqual((say["llama_cpp"]["file"], say["llama_cpp"]["mmproj"]["file"]),
                         ("Say-Q8_0.gguf", "mmproj-Say-codec-bf16-mmproj.gguf"))
        self.assertEqual((say["license"]["id"], say["license"]["class"]), ("MIT", "open"))
        self.assertNotIn("llama_cpp", by["speak"])
        # ModelScope and models.dev go to the review only.
        rv = next(x for x in reviews if x["id"] == "small-chat")
        self.assertEqual((rv["modelscope"], rv["ms_downloads"]), ("same name", 1000))
        self.assertEqual(rv["models_dev"], {"limit": {"context": 32768}, "tool_call": True})
        self.assertNotIn("modelscope", chat)
        self.assertEqual(lm.check({"schema": 1, "version": "2026-12-20", "models": entries}), [])

    def test_repositories_a_person_names(self):
        r = recorded()
        entries, _ = lm.Draft(get=r, per_class=1, repos={"chat": ["bad/Big-Chat-abliterated-GGUF",
                                                                  "acme/Small-Chat-GGUF", "acme/Gone-GGUF"]}).run("2026-12-20")
        # In the order named, all of them, no list asked for, the missing one noted.
        self.assertEqual([e["id"] for e in entries], ["big-chat-abliterated", "small-chat"])
        self.assertFalse([u for u in r.asked if "pipeline_tag" in u])
        self.assertEqual(lm.main(["draft", "--out", tempfile.mkdtemp(), "--repo", "speech=a/b"]), 2)

    def test_the_draft_again_is_the_same(self):
        a = lm.Draft(get=recorded(), per_class=2).run("2026-12-20")
        b = lm.Draft(get=recorded(), per_class=2).run("2026-12-20")
        self.assertEqual(a, b)

    def test_the_command_writes_the_draft_and_its_review(self):
        out = tempfile.mkdtemp()
        r = recorded()
        real = lm.http_json
        lm.http_json = r
        try:
            code = lm.main(["draft", "--out", out, "--per-class", "2", "--date", "2026-12-20"])
        finally:
            lm.http_json = real
        self.assertEqual(code, 0)
        with open(os.path.join(out, "review.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("| big-chat-abliterated (modified copy) |", md)
        with open(os.path.join(out, "local-models.draft.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["version"], "2026-12-20")


GOOD = {"id": "small-chat", "name": "Small Chat", "maker": "acme", "base": "acme/Small-Chat", "class": "chat",
        "llama_cpp": {"url": "https://huggingface.co/acme/x/resolve/c/a.gguf", "file": "a.gguf", "sha256": SHA,
                      "size": 10, "context": 8192},
        "memory_gb": 1, "vram_gb": 1, "license": {"id": "Apache-2.0", "url": "https://x", "class": "open"},
        "languages": ["en"], "recommended": True, "source": "https://huggingface.co/acme/x"}


class CheckTest(unittest.TestCase):
    def doc(self, *models):
        return {"schema": 1, "version": "2026-12-20", "models": list(models)}

    def test_a_good_one(self):
        self.assertEqual(lm.check(self.doc(GOOD)), [])

    def test_what_is_refused(self):
        def bad(**change):
            e = copy.deepcopy(GOOD)
            for k, v in change.items():
                if v is None:
                    e.pop(k)
                else:
                    e[k] = v
            return lm.check(self.doc(e))
        self.assertIn("class 'speech'", bad(**{"class": "speech"})[0])
        self.assertIn("keys not in the format", bad(popularity=3)[0])
        self.assertIn("not open", bad(license={"id": "x", "url": "https://x", "class": "conditional"})[0])
        self.assertIn("without a file", bad(llama_cpp=None)[0])
        g = dict(GOOD["llama_cpp"], sha256="A" * 64)
        self.assertIn("SHA-256", bad(llama_cpp=g)[0])
        g = dict(GOOD["llama_cpp"], url="http://huggingface.co/a.gguf")
        self.assertIn("https://", bad(llama_cpp=g)[0])
        g = dict(GOOD["llama_cpp"], file="dir/a.gguf")
        self.assertIn("without a path", bad(llama_cpp=g)[0])
        g = dict(GOOD["llama_cpp"], mmproj={"url": "https://x/p.gguf", "file": "p.gguf", "sha256": SHA, "size": 1})
        self.assertIn("starts with mmproj", bad(llama_cpp=g)[0])
        self.assertIn("lowercase", bad(id="Small")[0])
        self.assertIn("twice", lm.check(self.doc(GOOD, GOOD))[0])
        # Listed only (no file): fine when not recommended.
        e = copy.deepcopy(GOOD)
        e.pop("llama_cpp")
        e["recommended"] = False
        self.assertEqual(lm.check(self.doc(e)), [])

    def test_the_catalog_in_the_repository_passes(self):
        with open(os.path.join(ROOT, "catalog", "local-models.json"), encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(lm.check(doc), [])
        try:
            import jsonschema
        except ImportError:
            return  # the schema is checked where jsonschema is installed (the workflow's runner has it)
        with open(os.path.join(ROOT, "catalog", "local-models.schema.json"), encoding="utf-8") as f:
            jsonschema.validate(doc, json.load(f))

    def test_promote(self):
        d = tempfile.mkdtemp()
        draft = os.path.join(d, "draft.json")
        into = os.path.join(d, "catalog.json")
        other = dict(copy.deepcopy(GOOD), id="other", recommended=False)
        with open(draft, "w", encoding="utf-8") as f:
            json.dump(self.doc(GOOD, other), f)
        self.assertEqual(lm.main(["promote", draft, "--pick", "small-chat", "--into", into, "--date", "2026-12-21"]), 0)
        with open(into, encoding="utf-8") as f:
            c = json.load(f)
        self.assertEqual(([m["id"] for m in c["models"]], c["version"]), (["small-chat"], "2026-12-21"))
        self.assertEqual(lm.main(["promote", draft, "--pick", "nope", "--into", into]), 1)


if __name__ == "__main__":
    unittest.main()
