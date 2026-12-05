#!/usr/bin/env python3
"""Precompute name resolutions and DUR rule hits into one JSON for a card-only (JQ) build.

Usage: python3 scripts/build_rules_json.py [out=dist/rules.json]
The JQ program jq/check.jq reads this file and reproduces durcheck.core.check() findings.
"""
import itertools, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from durcheck.core import FORMS, Snapshot, norm, strip_dose  # noqa: E402

OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "dist/rules.json")


def candidate_keys(s: Snapshot) -> set[str]:
    keys = {s._stem(p[3]) for p in s.products + s.products_other if p[3]}
    names = {n for n, _ in s.mnames_norm} | {n for n, _ in s.dnames_norm}
    keys |= names | {strip_dose(re.sub(r"\(.*?\)", "", n)) for n in names}
    return {k for k in keys if len(k) >= 2}


def main():
    s = Snapshot()
    rows = {kind: s.rows.get(kind, []) for kind in ("usjnt", "efcy", "odsn", "cpcty", "mdctn")}
    rules, rule_index, keymap = [], {}, {}

    def rule_id(d):
        sig = (tuple(sorted(d.mcodes)), tuple(d.ingredients))
        if sig not in rule_index:
            ms = d.mcodes
            rule_index[sig] = len(rules)
            unnamed = {dc: s.display_dname(dc, ms & s.dmap.get(dc, set())) for dc in s.dcodes(ms)
                       if not s.dname.get(dc, "") or s.dname.get(dc, "").startswith("D0")}
            rules.append({
                "i": d.ingredients,
                "d": s.dcodes(ms),
                "m": sorted(c for c in ms),
                "L": [i for i, r in enumerate(rows["usjnt"]) if s.side_applies(r, "", ms)],
                "R": [i for i, r in enumerate(rows["usjnt"]) if s.side_applies(r, "MIXTURE_", ms)],
                "e": [i for i, r in enumerate(rows["efcy"]) if s.side_applies(r, "", ms)],
                "o": [i for i, r in enumerate(rows["odsn"]) if s.side_applies(r, "", ms)],
                "c": [i for i, r in enumerate(rows["cpcty"]) if s.side_applies(r, "", ms)],
                "t": [i for i, r in enumerate(rows["mdctn"]) if s.side_applies(r, "", ms)],
                **({"n": unnamed} if unnamed else {}),
            })
        return rule_index[sig]

    def label(d):
        if d.match == "ingredient":
            return 0 if d.product == "성분명 입력: " + d.ingredients[0] else d.product
        return re.sub(r"\((?![^)]*수출)[^)]*\)", "", d.product).strip()

    for key in sorted(candidate_keys(s)):
        d = s.resolve(key, _depth=1)
        if d.status == "resolved":
            keymap[key] = [rule_id(d), label(d), d.note] if d.note else [rule_id(d), label(d)]
    for name, _d in s.deng:
        d = s.resolve(name, _depth=1)
        if d.status == "resolved":
            keymap.setdefault(name.replace(" ", ""), [rule_id(d), label(d)])
    out = {
        "meta": {"snapshot_date": s.meta.get("snapshot_date"), "source": s.meta.get("source")},
        "k": keymap,
        "r": rules,
        "U": [[(r.get("INGR_KOR_NAME") or ""), (r.get("MIXTURE_INGR_KOR_NAME") or ""), " ".join((r.get("PROHBT_CONTENT") or "").split())] for r in rows["usjnt"]],
        "E": [[r.get("EFFECT_CODE") or r.get("SERS_NAME") or "?", (r.get("SERS_NAME") or "").strip(), r.get("INGR_NAME") or ""] for r in rows["efcy"]],
        "O": [[r.get("INGR_NAME") or "", " ".join((r.get("PROHBT_CONTENT") or "").split())] for r in rows["odsn"]],
        "C": [[r.get("INGR_NAME") or "", r.get("MAX_QTY") or ""] for r in rows["cpcty"]],
        "T": [[r.get("INGR_NAME") or "", r.get("MAX_DOSAGE_TERM") or ""] for r in rows["mdctn"]],
        "dn": {d: s.display_dname(d, set()) for d in s.dmap},
        "mn": {c: s.mname.get(c, c) for c in sorted({c for r in rules for c in r["m"]})},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"{OUT}: {OUT.stat().st_size} bytes, keys {len(keymap)}, rules {len(rules)}")


if __name__ == "__main__":
    main()
