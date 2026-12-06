"""How accurately the saved-record masker hides personal data, on labelled support-call lines.

    python bench/pii_accuracy.py            # regex, real DLP, and real DLP + Gemini (needs Google credentials)
    python bench/pii_accuracy.py --regex    # regex only, no network

Recall: share of labelled PII spans fully hidden (every word of the span replaced).
Precision: share of hidden words that really were PII (a restaurant name or an amount hidden counts against it).
Kept: share of must-keep phrases (order numbers, amounts, times, policy text) that survive word for word.
"""
import asyncio
import json
import logging
import os
import re
import sys
import time
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.privacy import GoogleMasker, regex_masker  # noqa: E402

CASES = json.loads((ROOT / "tests/data/pii_cases.json").read_text(encoding="utf-8"))
RESULTS = ROOT / "bench/results/pii.md"
RUNS = 3
TOKEN = re.compile(r"\[[A-Z_]+\]|[^\s\[\]]+")
PLACEHOLDER = re.compile(r"\[([A-Z_]+)\]")


def tokens(text):
    return [(match.group(), match.start(), match.end()) for match in TOKEN.finditer(text)]


def gold_label(case, start, end):
    for span in case["pii"]:
        at = case["text"].index(span["text"])
        if start < at + len(span["text"]) and at < end:
            return span["type"]
    return None


def score_case(case, masked):
    """Align original and masked words; a word is hidden if it sits in a changed block."""
    before, after = tokens(case["text"]), tokens(masked)
    hidden, wrong, by_label = set(), [], Counter()
    for op, i1, i2, j1, j2 in SequenceMatcher(None, [t for t, *_ in before], [t for t, *_ in after], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        labels = PLACEHOLDER.findall(" ".join(t for t, *_ in after[j1:j2])) or ["DELETED"]
        for index in range(i1, i2):
            hidden.add(index)
            by_label[labels[0]] += 1
            word, start, end = before[index]
            if gold_label(case, start, end) is None:
                wrong.append((word, labels[0]))
    spans = []
    for span in case["pii"]:
        at = case["text"].index(span["text"])
        words = [i for i, (_, start, end) in enumerate(before) if start < at + len(span["text"]) and at < end]
        spans.append((span["type"], sum(i in hidden for i in words) / len(words)))
    kept = [(phrase, phrase in masked) for phrase in case["keep"]]
    return {"spans": spans, "hidden_words": len(hidden), "by_label": by_label, "wrong": wrong, "kept": kept}


def summarize(name, cases, outputs, seconds):
    scores = [score_case(case, masked) for case, masked in zip(cases, outputs)]
    per_type = defaultdict(lambda: Counter())
    for score in scores:
        for kind, covered in score["spans"]:
            per_type[kind]["total"] += 1
            per_type[kind]["caught"] += covered == 1
            per_type[kind]["partial"] += 0 < covered < 1
    hidden = sum(s["hidden_words"] for s in scores)
    wrong = [item for s in scores for item in s["wrong"]]
    kept = [ok for s in scores for _, ok in s["kept"]]
    total_spans = sum(c["total"] for c in per_type.values())
    caught = sum(c["caught"] for c in per_type.values())
    return {
        "name": name, "seconds": seconds, "per_type": dict(per_type), "recall": caught / total_spans,
        "by_label": sum((s["by_label"] for s in scores), Counter()), "wrong_by_label": Counter(label for _, label in wrong),
        "precision": (hidden - len(wrong)) / hidden if hidden else 1.0, "wrong": wrong,
        "kept": sum(kept) / len(kept), "lost": [(c["id"], p) for c, s in zip(cases, scores) for p, ok in s["kept"] if not ok],
        "missed": [(c["id"], kind, covered) for c, s in zip(cases, scores) for kind, covered in s["spans"] if covered < 1],
        "outputs": outputs,
    }


def percent(value):
    return f"{100 * value:.0f}%"


def report(results):
    lines = ["# PII masking accuracy", "",
             f"{len(CASES)} labelled support-call lines (English, Hinglish, Hindi, Kannada, Telugu) in "
             "`tests/data/pii_cases.json`; produced by `python bench/pii_accuracy.py`.", "",
             "Recall = labelled PII spans fully hidden. Precision = hidden words that really were PII. "
             "Kept = order numbers, amounts, times, restaurant names and policy text left word for word.", "",
             "Read with care: the set is small (one miss moves recall about 2 points), the lines were written for "
             "this test, and DLP's name rules (cue words, restaurant words) were tuned on these same lines, so the "
             "DLP-only numbers are optimistic. The Gemini prompt was not tuned. Real calls are captions of speech, "
             "so a name or number the caption got wrong may slip through.", ""]
    types = sorted({kind for r in results for kind in r["per_type"]})
    lines += ["| Type | Spans | " + " | ".join(f"{r['name']} recall" for r in results) + " |",
              "|---|---|" + "---|" * len(results)]
    for kind in types:
        counts = [r["per_type"].get(kind, Counter()) for r in results]
        cells = [f"{c['caught']}/{c['total']}" + (f" (+{c['partial']} partial)" if c["partial"] else "") for c in counts]
        lines.append(f"| {kind} | {counts[0]['total']} | " + " | ".join(cells) + " |")
    labels = sorted({label for r in results for label in r["by_label"]})
    lines += ["", "Precision by mask: words hidden under each mask that really were PII.", "",
              "| Mask | " + " | ".join(f"{r['name']} precision" for r in results) + " |", "|---|" + "---|" * len(results)]
    for label in labels:
        cells = [f"{r['by_label'][label] - r['wrong_by_label'][label]}/{r['by_label'][label]}" if r["by_label"][label] else "-"
                 for r in results]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "| Masker | Recall | Precision | Kept | Time for all lines |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['name']} | {percent(r['recall'])} | {percent(r['precision'])} | {percent(r['kept'])} | {r['seconds']:.2f} s |")
    for r in results:
        lines += ["", f"## {r['name']}: misses and wrong masks", ""]
        lines += [f"- missed {kind} in `{case}`" + (f" ({percent(covered)} of its words hidden)" if covered else "")
                  for case, kind, covered in r["missed"]] or ["- no missed spans"]
        lines += [f"- wrongly hid `{word}` as {label}" for word, label in r["wrong"]]
        lines += [f"- lost must-keep `{phrase}` in `{case}`" for case, phrase in r["lost"]]
    return "\n".join(lines) + "\n"


class Fallbacks(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


async def run(name, masker):
    """One pass over every line in a single masker call, as one saved call would be."""
    texts = [case["text"] for case in CASES]
    fallbacks = Fallbacks()
    logging.getLogger("server.privacy").addHandler(fallbacks)
    started = time.perf_counter()
    outputs = await masker(texts)
    seconds = time.perf_counter() - started
    logging.getLogger("server.privacy").removeHandler(fallbacks)
    note = f" (fell back: {'; '.join(fallbacks.messages)})" if fallbacks.messages else ""
    return summarize(name + note, CASES, outputs, seconds)


async def main():
    os.environ.setdefault("GOOGLE_CLOUD_QUOTA_PROJECT", "anuvadh")
    os.environ.setdefault("GOOGLE_CLOUD_PROJECT", "anuvadh")
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
    project, location = os.environ["GOOGLE_CLOUD_PROJECT"], os.getenv("DLP_LOCATION", "global")
    results = [await run("regex", regex_masker)]
    if "--regex" not in sys.argv:
        results.append(await run("dlp + regex", GoogleMasker(project, location)))
        google = GoogleMasker(project, location, os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
        # Gemini's speed varies from run to run, so the default "google" masker is run several times.
        for attempt in range(1, RUNS + 1):
            results.append(await run(f"dlp + gemini + regex, run {attempt}", google))
    text = report(results)
    print(text)
    if "--show" in sys.argv:
        for case, masked in zip(CASES, results[-1]["outputs"]):
            print(f"{case['id']}: {masked}")
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
