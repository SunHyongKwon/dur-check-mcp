#!/usr/bin/env python3
"""Compare jq/check.jq output with durcheck render() on fixed and random inputs.

Usage: python3 scripts/parity_jq.py [rules.json] [n_random=200]
"""
import json, pathlib, random, re, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from durcheck.core import Snapshot  # noqa: E402
from durcheck.report import render  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RULES = sys.argv[1] if len(sys.argv) > 1 else "dist/rules.json"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 200
FIXED = [
    (["아모잘탄", "조코", "스포라녹스", "울트라셋", "타이레놀", "스틸녹스"], 82, False),
    (["판콜에이", "게보린"], None, False),
    (["노바스크", "크레스토", "아스피린프로텍트", "할시온정"], 75, False),
    (["클래리시드", "콜킨"], None, True),
    (["타이레놀"], 40, False),
    (["zolpidem", "Simvastatin", "아세트아미노펜 500mg", "콜리칼시페롤농축물(유상형)"], None, False),
    ([], None, False),
]


def jq(names, age, cq):
    r = subprocess.run(["jq", "-r", "--argjson", "q", json.dumps(names, ensure_ascii=False), "--argjson", "age", json.dumps(age),
                        "--argjson", "cq", json.dumps(cq), "-f", str(ROOT / "jq/check.jq"), RULES], capture_output=True, text=True)
    return r.stdout.rstrip("\n") if r.returncode == 0 else "JQ ERROR: " + r.stderr


def label_free(text):
    """Product labels in rules.json drop parenthesized notes; compare the rest."""
    text = re.sub(r" 혹시 .*? 중 하나인가요\?", "", text)
    out = []
    for ln in text.split("\n"):
        cells = ln.split(" | ")
        if ln.startswith("| ") and len(cells) == 3 and not ln.startswith("| 입력"):
            cells[1] = re.sub(r"\(.*?\)", "", cells[1]).strip()
        out.append(" | ".join(cells))
    return "\n".join(out)


def main():
    s = Snapshot()
    rules = json.load(open(RULES))
    keys = sorted(rules["k"])
    rnd = random.Random(7)
    cases = FIXED + [(rnd.sample(keys, rnd.randint(2, 6)), rnd.choice([None, 50, 80]), rnd.random() < 0.2) for _ in range(N)]
    bad = 0
    for names, age, cq in cases:
        py = label_free(render(s.check(names, age=age, change_question=cq)))
        out = label_free(jq(names, age, cq))
        if py != out:
            bad += 1
            if bad <= 5:
                print("DIFF", names, age, cq)
                import difflib
                print("\n".join(difflib.unified_diff(py.splitlines(), out.splitlines(), "py", "jq", lineterm="", n=0)))
    print(f"cases {len(cases)}, mismatches {bad}")


if __name__ == "__main__":
    main()
