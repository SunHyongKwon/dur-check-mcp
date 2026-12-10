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

from .search import HybridIndex

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "snapshot.sqlite"
MCODE = re.compile(r"\[(M\d+)\]")
DCODE = re.compile(r"\[(D\d+)\]")
DOSE = re.compile(r"\d+(\.\d+)?\s*(mg|밀리그램|밀리그람|밀리리터|밀리|미리그램|미리|mcg|마이크로그램|g|그램|ml|%|정|캡슐|t|tab)?", re.I)
STRENGTH = re.compile(r"(\d+(?:\.\d+)?)\s*(?:mg|밀리그램|밀리그람|밀리|미리그램|미리)?", re.I)
NOISE = re.compile(r"[\s\-_.,·/]+")
MAX_DRUGS = 15
SALTS = re.compile(r".{0,14}(염|레이트|네이트|수화물|무수물|나트륨|칼륨|칼슘|마그네슘|에스테르)")
CATEGORY = re.compile(r".+(약|제)$")
SUPPLEMENT = re.compile(r"(영양제|건강기능식품|건기식|보충제|쉐이크|음료)")
QTY = re.compile(r"^(\d+|한|두|세|네|반|하나|둘)?\s*(알|정|포|개|캡슐|봉|병|스푼|번)$")
SEARCH_MIN_SIM = 0.8
SEARCH_MARGIN = 0.08
FORMS = ("정", "캡슐", "연질", "경질", "서방", "시럽", "현탁", "액", "과립", "산", "츄어블", "필름", "장용", "이알", "cr", "sr", "xr", "er", "주", "패취", "패치", "크림", "겔", "연고", "점안", "세립", "건조", "트로키", "좌제", "내복", "가루", "구강", "발포", "로션", "스프레이", "설하", "흡입", "점비", "외용", "당의", "정제", "필름코팅", "코팅")
NON_ORAL = ("흡입기", "주사", "정주", "주", "크림", "연고", "겔", "로션", "패치", "패취", "점안", "좌제", "스프레이", "흡입", "점비", "외용", "카타플라스마", "플라스타")


def one_name(s: str) -> str:
    return " ".join((s or "").split())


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
        allp = [
            (seq, name, norm(name), strip_dose(re.sub(r"\(.*?\)", "", name)), eng or "", cancel or "")
            for seq, name, eng, cancel in db.execute(
                "select item_seq, item_name, ingr_eng, cancel from product order by item_seq")
        ]
        self.products = [p for p in allp if p[5] == "정상"]
        self.products_other = [p for p in allp if p[5] != "정상" and "수출용" not in p[1]]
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
        stems = {self._stem(p[3]) for p in self.products if p[3]}
        self.ingredient_targets = {n for n, _ in self.mnames_norm} | {n for n, _ in self.dnames_norm}
        self.fuzzy_targets = sorted({n for n, _ in self.mnames_norm} | {n for n, _ in self.dnames_norm} | {s for s in stems if len(s) >= 3})
        from collections import Counter
        self._index = HybridIndex(self.fuzzy_targets, jamo, phonetic_cost, Counter(self._stem(p[3]) for p in self.products if p[3]))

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
    def _stem(self, key: str) -> str:
        for i in range(2, len(key)):
            if key[i:].startswith(FORMS) or key[i].isdigit():
                return key[:i]
        return key

    def _is_exact(self, name: str, key: str) -> bool:
        rest = strip_dose(re.sub(r"\(.*?\)", "", name))[len(key):]
        return rest == "" or rest.startswith(FORMS)

    def _non_oral(self, name: str, key: str) -> bool:
        rest = norm(re.sub(r"\(.*?\)", "", name))[len(key):]
        return rest.startswith(NON_ORAL) or any(m in rest for m in NON_ORAL if len(m) >= 2)

    def _match_products(self, key: str, pool, strengths: tuple = ()) -> tuple[Drug | None, list[str]]:
        hits = [p for p in pool if p[3].startswith(key)] if len(key) >= 2 else []
        groups: dict[frozenset, list] = {}
        for seq, name, _n, _k, eng, status in hits:
            ms = self.product_codes(seq, eng)
            if ms:
                gk = frozenset(self.dcodes(ms)) or ms
                groups.setdefault(gk, []).append((name, seq, ms, status))
        exact_groups = {g: mem for g, mem in groups.items() if any(self._is_exact(m[0], key) for m in mem)}
        if not exact_groups:
            weak = sorted({self._stem(p[3]) for p in hits}, key=lambda x: (len(x), x))[:3]
            return None, weak
        def domestic(mem):
            return sum("수출" not in m[0] for m in mem)
        user_non_oral = any(m in key for m in NON_ORAL if len(m) >= 2)

        def form_penalty(n):
            return 0 if user_non_oral else int(self._non_oral(n, key))

        def strength_miss(n):
            if not strengths:
                return 0
            nums = set(re.findall(r"\d+(?:\.\d+)?", re.sub(r"\(.*?\)", "", n)))
            return 0 if nums & set(strengths) else 1

        def has_oral(mem):
            return any(self._is_exact(m[0], key) and not form_penalty(m[0]) for m in mem)
        gk, members = sorted(exact_groups.items(), key=lambda g: (not has_oral(g[1]), -domestic(g[1]), -len(g[1]), min(m[:2] for m in g[1])))[0]
        def not_solid(n):
            rest = norm(re.sub(r"\(.*?\)", "", n))[len(key):]
            return 0 if user_non_oral or re.search("정|캡슐", rest) or re.search("정|캡슐", key) else 1
        name, seq, ms, status = min(members, key=lambda m: (not self._is_exact(m[0], key), form_penalty(m[0]), strength_miss(m[0]), not_solid(m[0]), "수출" in m[0], len(m[0]), m[0], m[1]))
        note = ""
        if len(exact_groups) > 1:
            others = sorted({m[0] for g, mem in exact_groups.items() if g != gk for m in mem}, key=lambda x: (len(x), x))[:2]
            note = f"같은 이름으로 성분이 다른 제품({', '.join(others)} 등)도 있어 {name} 기준으로 확인했습니다. 다른 제품이면 포장에 적힌 제품명을 그대로 보내 주세요."
        if form_penalty(name):
            note = (note + " " if note else "") + f"같은 이름의 먹는 약을 찾지 못해 {name} 기준으로 확인했습니다. 먹는 약이면 포장에 적힌 제품명을 그대로 보내 주세요."
        if strength_miss(name):
            note = (note + " " if note else "") + f"입력한 함량({', '.join(strengths)})의 제품을 허가 목록에서 찾지 못해 {name} 기준으로 확인했습니다. 성분이 같아 대조 결과는 같지만, 함량은 포장에서 확인해 주세요."
        if status != "정상":
            note = (note + " " if note else "") + f"이 제품은 현재 식약처 허가 목록에서 '{status}' 상태입니다. 지금 드시는 약이 맞는지 포장을 확인해 주세요."
        return Drug(query="", status="resolved", product=name, item_seq=seq, match="product",
                    ingredients=sorted({one_name(self.mname.get(c, c)) for c in ms}), mcodes=ms, note=note), []

    def _match_ingredient(self, key: str) -> tuple[Drug | None, list[str]]:
        if len(key) < 2:
            return None, []
        cands = [c for n, c in self.mnames_norm if n == key] or [c for n, c in self.mnames_norm if n.startswith(key)]
        dh = [d for n, d in self.dnames_norm if n == key] or [d for n, d in self.dnames_norm if n.startswith(key)]
        if not cands and not dh:
            return None, []
        own = {d for n, d in self.dnames_norm if n == key}
        if own:
            def same(c):
                ds = set(self.dcodes(frozenset([c])))
                n = norm(self.mname.get(c, ""))
                return bool(ds & own) or (n.startswith(key) and (n == key or SALTS.fullmatch(n[len(key):])))
            hit = set().union(*(self.dmap[d] for d in own)) | {c for c in cands if same(c)}
            if not hit:
                return None, []
            cands, dh = sorted(hit), sorted(own)
        groups: dict[frozenset, set] = {}
        loose = []
        for c in cands:
            ds = frozenset(self.dcodes(frozenset([c])))
            if ds:
                groups.setdefault(ds, set()).add(c)
            else:
                loose.append(c)
        for d in dh:
            groups.setdefault(frozenset([d]), set()).update(self.dmap[d])
        for c in loose:
            nm = norm(self.mname.get(c, ""))
            home = next((g for g, ms in groups.items() if any(norm(self.mname.get(m, "")) == nm for m in ms)), None)
            groups.setdefault(home or frozenset([c]), set()).add(c)
        merged: dict[frozenset, set] = {}
        for g, ms in groups.items():
            k = next((m for m in merged if m & g), g)
            merged.setdefault(k, set()).update(ms)
        exact = any(n == key for n, _ in self.mnames_norm)
        if len(merged) > 1 and not exact and len(key) >= 4:
            rests = {norm(self.mname.get(c, ""))[len(key):] for ms in merged.values() for c in ms if not c.startswith("@")}
            if rests and all(r == "" or SALTS.fullmatch(r) for r in rests):
                merged = {frozenset().union(*merged.keys()): set().union(*merged.values())}
        if own:
            merged = {frozenset(own): set().union(*merged.values())}
        if len(merged) > 1:
            names = sorted({self.mname.get(c, c) for ms in merged.values() for c in ms if not c.startswith("@")}, key=len)[:3]
            return None, names
        ms = frozenset(next(iter(merged.values())))
        real = sorted({one_name(self.mname[c]) for c in ms if c in self.mname and not c.startswith("@")}) or \
            sorted({self.mname.get(c, c) for c in ms if c.startswith("@")})
        if own:
            real = sorted({one_name(self.dname[d]) for d in own})
        base = min(real, key=lambda n: (len(n), n))
        return Drug(query="", status="resolved", product=f"성분명 입력: {base}", match="ingredient",
                    ingredients=real, mcodes=ms), []

    def _match_english(self, q: str) -> Drug | None:
        e = " ".join(q.lower().split())
        for name, d in self.deng:
            if e == name or e.startswith(name + " "):
                return Drug(query="", status="resolved", product=f"성분명 입력: {self.dname.get(d, d)}", match="ingredient",
                            ingredients=[self.dname.get(d, d)], mcodes=frozenset(self.dmap[d]))
        return None

    def _fuzzy(self, key: str) -> tuple[str | None, list[str]]:
        if len(key) < 3:
            return None, []
        jq = jamo(key)
        best: dict[int, set] = {0: set(), 1: set(), 2: set()}
        for target in self.fuzzy_targets:
            if abs(len(target) - len(key)) > 1:
                continue
            dist = bounded_lev(jq, jamo(target), 2)
            if dist <= 2:
                best[dist].add(target)
        if not best[0] and len(best[1]) == 1:
            return next(iter(best[1])), []
        return None, sorted(best[1] | best[2], key=lambda x: (len(x), x))[:3]

    def _hybrid(self, key: str) -> tuple[str | None, list[str]]:
        hits = self._index.search(key)
        if not hits:
            return None, []
        top, sim = hits[0]
        second = next((s for t, s in hits[1:] if t != top), 0.0)
        if sim >= SEARCH_MIN_SIM and sim - second >= SEARCH_MARGIN:
            return top, []
        return None, [t for t, s in hits[:3] if s >= 0.5]

    def resolve(self, query: str, _depth: int = 0) -> Drug:
        q = (query or "").strip()
        if not q:
            return Drug(query=query, status="empty")
        if re.fullmatch(r"[A-Za-z][A-Za-z\s\-]+", q):
            d = self._match_english(q)
            if d:
                d.query = q
                return d
        if SUPPLEMENT.search(q):
            return Drug(query=q, status="not_found", note="건강기능식품과 영양제는 식약처 DUR 대조 대상이 아니라 판정에서 뺐습니다.")
        key = strip_dose(re.sub(r"\(.*?\)", "", q)) or norm(q)
        strengths = tuple(m.group(1) for m in STRENGTH.finditer(re.sub(r"\(.*?\)", "", q)))
        d, weak = self._match_products(key, self.products, strengths)
        if d and "먹는 약을 찾지 못해" in (d.note or ""):
            stem = self._stem(key)
            if stem != key and re.fullmatch("(" + "|".join(FORMS) + ")+", key[len(stem):]):
                alt = self._match_products(stem, self.products, strengths)[0]
                if alt and "먹는 약을 찾지 못해" not in (alt.note or ""):
                    d = alt
        if d:
            d.query = q
            return d
        d, ing_alts = self._match_ingredient(key)
        if not d and any(n == norm(q) for n, _ in self.dnames_norm):
            d = self._match_ingredient(norm(q))[0]
        if d:
            d.query = q
            return d
        stem = self._stem(key)
        if stem != key and re.fullmatch("(" + "|".join(FORMS) + ")+", key[len(stem):]):
            d = self._match_products(stem, self.products, strengths)[0] or self._match_ingredient(stem)[0]
            if d:
                d.query = q
                return d
        d, _ = self._match_products(key, self.products_other, strengths)
        if d:
            d.query = q
            return d
        if _depth == 0:
            fixed, near = self._fuzzy(key)
            if fixed and (weak or (len(key) < 4 and phonetic_cost(jamo(key), jamo(fixed)) >= 1)):
                near, fixed = [fixed] + near, None
            if fixed:
                d = self._match_ingredient(fixed)[0] if fixed in self.ingredient_targets else None
                d = d or self.resolve(fixed, _depth=1)
                if d.status == "resolved":
                    d.query = q
                    d.note = (d.note + " " if d.note else "") + f"'{q}'을(를) '{fixed}'(으)로 알아듣고 확인했습니다. 다른 약이면 포장에 적힌 이름을 보내 주세요."
                    return d
            hit, alts = (None, []) if weak else self._hybrid(key)
            if hit and len(key) < 4 and phonetic_cost(jamo(key), jamo(hit)) >= 1:
                hit, alts = None, [hit] + alts
            if hit:
                d = self._match_ingredient(hit)[0] if hit in self.ingredient_targets else None
                d = d or self.resolve(hit, _depth=1)
                if d.status == "resolved":
                    d.query = q
                    d.note = (d.note + " " if d.note else "") + f"'{q}'을(를) '{hit}'(으)로 알아듣고 확인했습니다. 다른 약이면 포장에 적힌 이름을 보내 주세요."
                    return d
            near = list(dict.fromkeys(near + alts))
        else:
            near = []
        sugg = [x for x in dict.fromkeys(ing_alts + weak + near + self.suggest(key)) if not re.match(r"[MD]\d", x)][:3]
        raw = [t for t in re.split(r"\s+", re.sub(r"\(.*?\)", "", q)) if t]
        tokens = [t for t in raw if not QTY.match(t) and not (CATEGORY.match(t) and len(raw) > 1 and self.resolve(t, _depth=1).status != "resolved")]
        if _depth == 0 and len(tokens) == 1 and tokens[0] != q.strip():
            d = self.resolve(tokens[0], _depth=1)
            if d.status == "resolved":
                d.query = q
                return d
        if _depth == 0 and len(tokens) >= 2:
            core = [t for t in tokens if not re.fullmatch(r"[A-Za-z]", t)]
            tries = []
            if core != tokens:
                tries.append(("", " ".join(core)))
            if len(core) >= 2 and len(norm(" ".join(core[1:]))) >= 3:
                tries.append((core[0], " ".join(core[1:])))
            for dropped, rest in tries:
                d = self.resolve(rest, _depth=1)
                if d.status == "resolved":
                    d.query = q
                    if dropped:
                        d.note = (d.note + " " if d.note else "") + f"'{q}'에서 '{rest}'만 약 이름으로 보고 확인했습니다. 다른 약이면 포장에 적힌 제품명을 보내 주세요."
                    return d
        note = "영문 상품명은 찾지 못합니다. 포장에 적힌 한글 제품명이나 성분명으로 보내 주세요." if re.fullmatch(r"[A-Za-z0-9\s\-]+", q) else ""
        return Drug(query=q, status="not_found", suggestions=sugg, note=note)

    def suggest(self, key: str, n: int = 3) -> list[str]:
        if len(key) < 2:
            return []
        grams = {key[i:i + 2] for i in range(len(key) - 1)}
        scored = []
        seen = set()
        for _seq, name, _n, k, _e, _s in self.products:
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
                    if r.get(fieldname) and self.side_applies(r, "", d.mcodes):
                        findings.append({"type": label, "drugs": [d.query], "ingredients": [r.get("INGR_NAME")],
                                         "reason": f"기준: {r.get(fieldname)}", "remark": "", "info": True})

        findings = dedupe(findings)
        order = {"병용금기": 0, "같은 성분 중복": 1, "효능군 중복": 2, "임부금기": 3, "특정연령대금기": 4, "노인주의": 5, "용량주의": 6, "투여기간주의": 7}
        findings.sort(key=lambda f: (order.get(f["type"], 9), [uniq.index(x) for x in f["drugs"]], f["ingredients"]))
        return {
            "drugs": [d.__dict__ | {"mcodes": sorted(d.mcodes)} for d in drugs],
            "findings": findings,
            "truncated": truncated,
            "omitted": uniq[MAX_DRUGS:],
            "age": age,
            "pregnant": pregnant,
            "change_question": bool(change_question),
            "snapshot_date": self.meta.get("snapshot_date"),
            "source": self.meta.get("source"),
        }


def jamo(s: str) -> str:
    out = []
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172:
            out.append(chr(0x1100 + c // 588))
            out.append(chr(0x1161 + (c % 588) // 28))
            if c % 28:
                out.append(chr(0x11A7 + c % 28))
        else:
            out.append(ch)
    return "".join(out)


NEAR = [set(g) for g in ("\u1100\u1101\u110f", "\u1103\u1104\u1110", "\u1107\u1108\u1111", "\u1109\u110a", "\u110c\u110d\u110e",
                           "\u1162\u1166", "\u1164\u1168", "\u116b\u116c\u1170", "\u11ab\u11bc\u11b7")]


def sub_cost(a: str, b: str) -> float:
    if a == b:
        return 0.0
    return 0.3 if any(a in g and b in g for g in NEAR) else 1.0


def phonetic_cost(a: str, b: str) -> float:
    prev = [float(j) for j in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        cur = [float(i)]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub_cost(ca, cb)))
        prev = cur
    return prev[-1]


def bounded_lev(a: str, b: str, k: int) -> int:
    if abs(len(a) - len(b)) > k:
        return k + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        lo = k + 1
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            lo = min(lo, cur[j])
        if lo > k:
            return k + 1
        prev = cur
    return prev[-1]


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
