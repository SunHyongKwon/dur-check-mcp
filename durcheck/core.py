"""Deterministic medication check against an MFDS DUR snapshot.

All judgments come from the bundled snapshot (data/snapshot.sqlite). No network calls.
"""
from __future__ import annotations

import itertools
import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "snapshot.sqlite"
MCODE = re.compile(r"\[(M\d+)\]")
DCODE = re.compile(r"\[(D\d+)\]")
DOSE = re.compile(r"\d+(\.\d+)?\s*(mg|밀리그램|밀리그람|mcg|마이크로그램|g|그램|ml|밀리리터|%|정|캡슐|t|tab)?", re.I)
NOISE = re.compile(r"[\s\-_.,·/]+")
MAX_DRUGS = 15
FORMS = ("정", "캡슐", "연질", "경질", "서방", "시럽", "현탁", "액", "과립", "산", "츄어블", "필름", "장용", "이알", "cr", "sr", "xr", "er", "주", "패취", "패치", "크림", "겔", "연고", "점안", "세립", "건조", "트로키", "좌제")


def norm(s: str) -> str:
    return NOISE.sub("", s or "").lower()


def strip_dose(s: str) -> str:
    return norm(DOSE.sub(" ", s or ""))


@dataclass
class Drug:
    query: str
    status: str  # resolved | not_found | empty
    product: str = ""
    item_seq: str = ""
    match: str = ""  # product | ingredient
    ingredients: list[str] = field(default_factory=list)
    mcodes: frozenset = frozenset()
    note: str = ""
    suggestions: list[str] = field(default_factory=list)


class Snapshot:
    def __init__(self, path: Path = DB_PATH):
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        self.meta = dict(db.execute("select k, v from meta"))
        self.rows: dict[str, list[dict]] = {}
        for kind, row in db.execute("select kind, row from dur"):
            r = json.loads(row)
            if r.get("DEL_YN") == "삭제":
                continue
            self.rows.setdefault(kind, []).append(r)
        self.products = [
            (seq, name, norm(name), strip_dose(re.sub(r"\(.*?\)", "", name)), eng or "")
            for seq, name, eng in db.execute(
                "select item_seq, item_name, ingr_eng from product where cancel = '정상' order by item_seq")
        ]
        self.comp: dict[str, list[tuple[str, str]]] = {}
        self.mname: dict[str, str] = {}
        for seq, code, nm in db.execute("select item_seq, mtral_code, mtral_nm from component order by item_seq, mtral_code"):
            if code:
                self.comp.setdefault(seq, []).append((code, nm))
                self.mname.setdefault(code, nm)
        self.mnames_norm = sorted({(norm(n), c) for c, n in self.mname.items() if n})
        self._build_dmap()
        db.close()

    def _build_dmap(self):
        dmap: dict[str, set[str]] = {}
        dname: dict[str, str] = {}
        deng: dict[str, str] = {}
        for kind, rows in self.rows.items():
            for r in rows:
                for side in ("", "MIXTURE_"):
                    code = r.get(f"{side}INGR_CODE")
                    if not code:
                        continue
                    dname.setdefault(code, r.get(f"{side}INGR_KOR_NAME") or r.get(f"{side}INGR_NAME") or code)
                    if r.get(f"{side}MIX_TYPE") == "단일" and r.get(f"{side}INGR_ENG_NAME"):
                        deng.setdefault(code, r[f"{side}INGR_ENG_NAME"].strip().lower())
                    if r.get(f"{side}MIX_TYPE") == "단일":
                        ori = r.get(f"{side}ORI") or r.get(f"{side}ORI_INGR") or ""
                        dmap.setdefault(code, set()).update(MCODE.findall(ori))
        for kind, rows in self.rows.items():
            for r in rows:
                for side in ("", "MIXTURE_"):
                    if r.get(f"{side}MIX_TYPE") != "복합":
                        continue
                    main = r.get(f"{side}INGR_CODE")
                    ori = set(MCODE.findall(r.get(f"{side}ORI") or r.get(f"{side}ORI_INGR") or ""))
                    others = DCODE.findall(r.get(f"{side}MIX") or r.get(f"{side}MIX_INGR") or "")
                    unknown = [d for d in others if d not in dmap]
                    rest = ori - set().union(*(dmap.get(d, set()) for d in [main, *others]))
                    if main not in dmap:
                        dmap[main] = set()
                    if len(unknown) == 1:
                        dmap[unknown[0]] = set(rest)
                    elif not dmap[main]:
                        dmap[main] = set(rest)
        for d in dmap:
            dmap[d].add("@" + d)
            self.mname["@" + d] = dname.get(d, d)
        self.dmap = dmap
        self.dname = dname
        self.deng = sorted(((e, d) for d, e in deng.items()), key=lambda x: (-len(x[0]), x[1]))
        self.dnames_norm = sorted((norm(n), d) for d, n in dname.items() if n)

    def product_codes(self, seq: str, eng: str) -> frozenset:
        comp = self.comp.get(seq)
        if comp:
            return frozenset(c for c, _ in comp)
        codes = set()
        for part in (eng or "").lower().split("/"):
            part = part.strip()
            for e, d in self.deng:
                if part == e or part.startswith(e + " "):
                    codes.add("@" + d)
                    break
        return frozenset(codes)

    # ---- matching -------------------------------------------------------
    def side_applies(self, r: dict, side: str, mcodes: frozenset) -> bool:
        code = r.get(f"{side}INGR_CODE")
        if not code or not (self.dmap.get(code, set()) & mcodes):
            return False
        if r.get(f"{side}MIX_TYPE") == "복합":
            for d in DCODE.findall(r.get(f"{side}MIX") or r.get(f"{side}MIX_INGR") or ""):
                if not (self.dmap.get(d, set()) & mcodes):
                    return False
        return True

    def display_dname(self, d: str, ms: set) -> str:
        n = self.dname.get(d, "")
        if n and not n.startswith("D0"):
            return n
        real = sorted(self.mname.get(m, m) for m in ms if not m.startswith("@"))
        return real[0] if real else d

    def dcodes(self, mcodes: frozenset) -> list[str]:
        return sorted(d for d, ms in self.dmap.items() if ms & mcodes)

    # ---- resolution -----------------------------------------------------
    def resolve(self, query: str) -> Drug:
        q = (query or "").strip()
        if not q:
            return Drug(query=query, status="empty")
        key = strip_dose(re.sub(r"\(.*?\)", "", q)) or norm(q)
        hits = [p for p in self.products if p[3].startswith(key)] if len(key) >= 2 else []
        if hits:
            groups: dict[frozenset, list] = {}
            for seq, name, _n, _k, eng in hits:
                ms = self.product_codes(seq, eng)
                if ms:
                    gk = frozenset(self.dcodes(ms)) or ms
                    groups.setdefault(gk, []).append((name, seq, ms))
            if groups:
                def exact(members):
                    return any(strip_dose(re.sub(r"\(.*?\)", "", m[0]))[len(key):].startswith(FORMS) for m in members)
                _gk, members = sorted(groups.items(), key=lambda g: (not exact(g[1]), -len(g[1]), min(m[:2] for m in g[1])))[0]
                name, seq, ms = min(members, key=lambda m: (not exact([m]), len(m[0]), m[0], m[1]))
                note = ""
                rivals = [g for g, mem in groups.items() if g != _gk and exact(mem)]
                if len(groups) > 1 and (rivals or not exact(members)):
                    pool = rivals or [g for g in groups if g != _gk]
                    others = sorted({m[0] for g in pool for m in groups[g]}, key=lambda x: (len(x), x))[:2]
                    note = f"같은 이름으로 성분이 다른 제품({', '.join(others)} 등)도 있어 {name} 기준으로 확인했습니다. 다른 제품이면 포장에 적힌 제품명을 그대로 보내 주세요."
                return Drug(query=q, status="resolved", product=name, item_seq=seq, match="product",
                            ingredients=sorted({self.mname.get(c, c) for c in ms}), mcodes=ms, note=note)
        ing = [c for n, c in self.mnames_norm if len(key) >= 2 and n.startswith(key)] or \
              [c for n, c in self.mnames_norm if len(key) >= 3 and key in n]
        if ing:
            base = min((self.mname[c] for c in ing), key=lambda n: (len(n), n))
            ds = set(self.dcodes(frozenset(ing)))
            ms = frozenset(c for c in ing if base in self.mname[c] or (ds and set(self.dcodes(frozenset([c]))) & ds))
            return Drug(query=q, status="resolved", product=f"성분명 입력: {base}", match="ingredient",
                        ingredients=sorted({self.mname[c] for c in ms}), mcodes=ms)
        dh = [d for n, d in self.dnames_norm if len(key) >= 2 and n.startswith(key)]
        if dh:
            d = min(dh, key=lambda x: (len(self.dname[x]), x))
            return Drug(query=q, status="resolved", product=f"성분명 입력: {self.dname[d]}", match="ingredient",
                        ingredients=[self.dname[d]], mcodes=frozenset(self.dmap[d]))
        return Drug(query=q, status="not_found", suggestions=self.suggest(key))

    def suggest(self, key: str, n: int = 3) -> list[str]:
        if len(key) < 2:
            return []
        grams = {key[i:i + 2] for i in range(len(key) - 1)}
        scored = []
        seen = set()
        for _seq, name, _n, k, _e in self.products:
            base = re.sub(r"\(.*?\)", "", name)
            short = re.split(r"\d", base)[0]
            if short in seen or not k:
                continue
            kg = {k[i:i + 2] for i in range(min(len(k), 8) - 1)}
            s = len(grams & kg) / max(len(grams), 1)
            if s >= 0.5:
                seen.add(short)
                scored.append((-s, len(short), short))
        return [s for _, _, s in sorted(scored)[:n]]

    # ---- checks ---------------------------------------------------------
    def check(self, names: list[str], age: int | None = None, pregnant: bool | None = None,
              change_question: bool = False) -> dict:
        raw = [n for n in (names or []) if n and n.strip()]
        seen, uniq = set(), []
        for n in raw:
            k = norm(n)
            if k not in seen:
                seen.add(k)
                uniq.append(n.strip())
        truncated = len(uniq) > MAX_DRUGS
        drugs = [self.resolve(n) for n in uniq[:MAX_DRUGS]]
        ok = [d for d in drugs if d.status == "resolved"]
        findings: list[dict] = []

        for a, b in itertools.combinations(ok, 2):
            for r in self.rows.get("usjnt", []):
                hit = (self.side_applies(r, "", a.mcodes) and self.side_applies(r, "MIXTURE_", b.mcodes)) or \
                      (self.side_applies(r, "", b.mcodes) and self.side_applies(r, "MIXTURE_", a.mcodes))
                if hit:
                    findings.append({"type": "병용금기", "drugs": [a.query, b.query],
                                     "ingredients": [r.get("INGR_KOR_NAME"), r.get("MIXTURE_INGR_KOR_NAME")],
                                     "reason": (r.get("PROHBT_CONTENT") or "").strip(), "remark": (r.get("REMARK") or "").strip()})
            shared = sorted(set(self.dcodes(a.mcodes)) & set(self.dcodes(b.mcodes))) or sorted(
                {self.mname.get(c, c) for c in a.mcodes & b.mcodes})
            if shared:
                names_ = sorted({self.display_dname(d, a.mcodes & self.dmap.get(d, set())) for d in shared})
                names_ = [n for n in names_ if not any(o != n and n.startswith(o) for o in names_)]
                findings.append({"type": "같은 성분 중복", "drugs": [a.query, b.query], "ingredients": names_,
                                 "reason": "두 약에 같은 성분이 들어 있어 함께 먹으면 그 성분을 두 번 먹게 됩니다.", "remark": ""})

        efcy: dict[str, list[tuple[Drug, dict]]] = {}
        for d in ok:
            for r in self.rows.get("efcy", []):
                if self.side_applies(r, "", d.mcodes):
                    efcy.setdefault(r.get("EFFECT_CODE") or r.get("SERS_NAME") or "?", []).append((d, r))
        for group, members in sorted(efcy.items()):
            qs = sorted({d.query for d, _ in members}, key=lambda x: uniq.index(x))
            if len(qs) >= 2:
                sers = sorted({(r.get("SERS_NAME") or "").strip() for _, r in members} - {""})
                findings.append({"type": "효능군 중복", "drugs": qs, "ingredients": sorted({r.get("INGR_NAME") for _, r in members}),
                                 "reason": f"같은 효능군({group}{', ' + ', '.join(sers) if sers else ''})의 약이 겹칩니다.", "remark": ""})

        per_drug_kinds = [("odsn", "노인주의", age is None or age >= 65)]
        if pregnant:
            per_drug_kinds.append(("pwnm", "임부금기", True))
        for d in ok:
            for kind, label, active in per_drug_kinds:
                if not active:
                    continue
                for r in self.rows.get(kind, []):
                    if self.side_applies(r, "", d.mcodes):
                        findings.append({"type": label, "drugs": [d.query], "ingredients": [r.get("INGR_NAME")],
                                         "reason": (r.get("PROHBT_CONTENT") or "").strip(), "remark": (r.get("REMARK") or "").strip(),
                                         "conditional": kind == "odsn" and age is None})
            if age is not None:
                for r in self.rows.get("agrde", []):
                    if self.side_applies(r, "", d.mcodes) and age_matches(r.get("AGE_BASE") or "", age):
                        findings.append({"type": "특정연령대금기", "drugs": [d.query], "ingredients": [r.get("INGR_NAME")],
                                         "reason": f"{r.get('AGE_BASE')}: {(r.get('PROHBT_CONTENT') or '').strip()}", "remark": ""})
            for kind, label, fieldname in (("cpcty", "용량주의", "MAX_QTY"), ("mdctn", "투여기간주의", "MAX_DOSAGE_TERM")):
                for r in self.rows.get(kind, []):
                    if self.side_applies(r, "", d.mcodes):
                        findings.append({"type": label, "drugs": [d.query], "ingredients": [r.get("INGR_NAME")],
                                         "reason": f"기준: {r.get(fieldname)}", "remark": "", "info": True})

        findings = dedupe(findings)
        order = {"병용금기": 0, "같은 성분 중복": 1, "효능군 중복": 2, "임부금기": 3, "특정연령대금기": 4, "노인주의": 5, "용량주의": 6, "투여기간주의": 7}
        findings.sort(key=lambda f: (order.get(f["type"], 9), [uniq.index(x) for x in f["drugs"]], f["ingredients"]))
        return {
            "drugs": [d.__dict__ | {"mcodes": sorted(d.mcodes)} for d in drugs],
            "findings": findings,
            "truncated": truncated,
            "age": age,
            "pregnant": pregnant,
            "change_question": bool(change_question),
            "snapshot_date": self.meta.get("snapshot_date"),
            "source": self.meta.get("source"),
        }


def age_matches(base: str, age: int) -> bool:
    m = re.search(r"(\d+)\s*(세|개월)\s*(이하|미만|이상|초과)", base)
    if not m:
        return False
    n = int(m.group(1)) / (12 if m.group(2) == "개월" else 1)
    return {"이하": age <= n, "미만": age < n, "이상": age >= n, "초과": age > n}[m.group(3)]


def dedupe(findings: list[dict]) -> list[dict]:
    has_reason = {(f["type"], tuple(sorted(f["drugs"]))) for f in findings if f["reason"]}
    findings = [f for f in findings if f["reason"] or (f["type"], tuple(sorted(f["drugs"]))) not in has_reason]
    out, seen = [], set()
    for f in findings:
        k = (f["type"], tuple(sorted(f["drugs"])), tuple(sorted(x or "" for x in f["ingredients"])), "" if f.get("info") else f["reason"])
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out
