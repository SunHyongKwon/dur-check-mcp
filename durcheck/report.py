"""Render a check() result as a fixed-format Korean report. Same input -> same text."""
from __future__ import annotations

import re

PLAIN = {
    "병용금기": "두 약을 함께 먹으면 위험할 수 있어 식약처가 '함께 쓰지 말 것'으로 지정한 조합입니다.",
    "같은 성분 중복": "같은 성분이 든 약을 두 개 먹으면 그 성분을 정해진 양보다 많이 먹게 될 수 있습니다.",
    "효능군 중복": "효과가 같은 종류의 약이 겹쳐 있습니다. 처방한 병원이 서로 다르면 겹친 줄 모를 수 있습니다.",
    "임부금기": "임신 중에는 쓰지 않도록 지정된 성분입니다.",
    "특정연령대금기": "이 나이대에는 쓰지 않도록 지정된 성분입니다.",
    "노인주의": "고령자가 먹을 때 부작용이 생기기 쉬워 주의하도록 지정된 성분입니다.",
}
SIMPLE = {
    "병용금기": "함께 드시면 안 되는 조합으로 식약처가 지정했습니다.",
    "같은 성분 중복": "같은 성분({i})이 두 약에 다 들어 있어, 함께 드시면 그 성분을 두 번 먹게 됩니다.",
    "효능군 중복": "같은 종류의 약이 겹칩니다. 병원이 달라 겹친 줄 모르고 처방됐을 수 있습니다.",
    "임부금기": "임신 중에는 쓰지 않도록 지정된 약입니다.",
    "특정연령대금기": "이 나이대에는 쓰지 않도록 지정된 약입니다.",
    "노인주의": "어르신이 드시면 부작용이 생기기 쉬워 조심하도록 지정된 약입니다.",
}
SERIOUS = ("병용금기", "같은 성분 중복", "효능군 중복", "임부금기", "특정연령대금기")
SCOPE = ("식약처 DUR 공공데이터에 있는 병용금기, 같은 성분 중복, 효능군 중복, 고령자 주의 항목만 대조합니다. "
         "건강기능식품, 한약, 음식과의 상호작용은 확인하지 않습니다.")
EMERGENCY = "숨이 차거나 의식이 흐려지는 등 응급 증상이 있으면 이 결과를 기다리지 말고 바로 119에 연락하세요."
QUESTIONS = {
    "병용금기": "{a_wa} {b_eul} 함께 먹어도 되는지, 바꿔야 한다면 어느 쪽인지 여쭤보세요.",
    "같은 성분 중복": "{a_wa} {b}에 같은 성분({i})이 있는데 둘 다 먹어도 되는지, 하루 총량은 얼마인지 여쭤보세요.",
    "효능군 중복": "{a_wa} {b_i} 같은 종류의 약인데 둘 다 필요한지 여쭤보세요.",
}
POLY_THRESHOLD = 10
AI_LINE = "생성형 AI가 문장에서 약 이름을 읽고, 판정과 이 보고서는 공공데이터를 대조하는 코드가 만듭니다."
PII = re.compile(r"\d{6}\s*-?\s*[1-8]\d{6}|01[016789]\s*-?\s*\d{3,4}\s*-?\s*\d{4}|[\w.+-]+@[\w-]+\.[\w.]+")
PII_LABEL = "(개인정보로 보이는 값이라 표시하지 않았습니다)"
CHANGE_LINE = "복용을 바꾸는 판단은 처방한 의사나 약사와 상의하세요."
DISCLAIMER = ("이 결과는 식품의약품안전처 DUR(의약품안전사용서비스) 공공데이터를 그대로 대조한 정보입니다. "
              "진단, 처방, 복약지도가 아닙니다. 약을 끊거나 바꾸지 말고, 이 결과를 들고 약사나 의사와 상담하세요.")


def render(result: dict) -> str:
    drugs = result["drugs"]
    findings = result["findings"]
    serious = [f for f in findings if f["type"] in SERIOUS]
    elderly = [f for f in findings if f["type"] == "노인주의"]
    info = [f for f in findings if f.get("info")]
    resolved = [d for d in drugs if d["status"] == "resolved"]
    missing = [d for d in drugs if d["status"] != "resolved"]

    out = ["## 복약 점검 결과", "", f"> {SCOPE}", ""]
    if not drugs:
        out += ["약 이름을 찾지 못했습니다. 먹고 있는 약 이름을 쉼표로 나눠 보내 주세요. 예: 노바스크, 리피토, 타이레놀", "", f"> {DISCLAIMER}"]
        return "\n".join(out)
    out += ["### 한눈에 보기", ""]
    if result.get("from_photo"):
        read = ", ".join(PII_LABEL if PII.search(d["query"] or "") else d["query"] for d in drugs)
        out += [f"사진에서 읽은 약 이름: {read}. 잘못 읽은 이름이 있으면 포장에 적힌 이름을 글로 보내 주세요.", ""]
    if serious or elderly:
        dup_groups = same_ingredient_groups(serious)
        covered = {d for g in dup_groups for d in g[1]}
        shown_dup = False
        for f in serious:
            if f["type"] == "같은 성분 중복":
                if not shown_dup:
                    for ing, names in dup_groups:
                        if len(names) == 2:
                            out.append(f"- **{' + '.join(names)}**: {SIMPLE['같은 성분 중복'].format(i=ing)}")
                        else:
                            out.append(f"- **{', '.join(names)}**: {len(names)}개 약에 같은 성분({ing})이 들어 있어, 함께 드시면 그 성분을 여러 번 먹게 됩니다.")
                    shown_dup = True
                continue
            if f["type"] == "효능군 중복" and set(f["drugs"]) <= covered:
                continue
            names = " + ".join(f["drugs"])
            why = one_line(f["reason"])
            tail = f" (식약처 사유: {why})" if f["type"] == "병용금기" and why else ""
            out.append(f"- **{names}**: {SIMPLE[f['type']]}{tail}")
        for f in elderly:
            out.append(f"- **{f['drugs'][0]}**: {SIMPLE['노인주의']}")
        out.append("")
        out.append("이 보고서를 약사나 의사에게 보여 주고 아래 질문을 해 보세요. 약을 마음대로 끊지는 마세요.")
    else:
        out.append("공개 DUR 자료에서 함께 조심할 조합을 찾지 못했습니다. 안전하다는 뜻은 아니니 약을 바꾸기 전에는 약사와 확인하세요.")
    out.append(f"확인한 약 {len(resolved)}개 / 보낸 약 {len(drugs)}개" + (" (찾지 못한 약은 아래에 따로 적었습니다)" if missing else ""))
    out.append("")

    qs, asked = [], set()
    for ing, names in same_ingredient_groups(serious):
        if len(names) > 2:
            asked.update((a, b) for a in names for b in names)
            qs.append(f"{', '.join(names)}에 모두 {josa(ing, '가', '이')} 들어 있는데 모두 먹어도 되는지, 하루 총량은 얼마인지 여쭤보세요.")
    for f in serious:
        tmpl = QUESTIONS.get(f["type"])
        pair = tuple(f["drugs"])
        if tmpl and len(pair) == 2 and pair not in asked:
            asked.add(pair)
            a, b = pair
            qs.append(tmpl.format(a_wa=josa(a, "와", "과"), b=b, b_eul=josa(b, "를", "을"), b_i=josa(b, "가", "이"),
                                  i=", ".join(x for x in f["ingredients"] if x)))
    if qs:
        out += ["### 약사·의사에게 물어볼 것", ""] + [f"{n}. {q}" for n, q in enumerate(qs, 1)] + [""]

    if missing:
        out += ["### 찾지 못한 약", ""]
        for d in missing:
            if PII.search(d["query"] or ""):
                out.append(f"- {PII_LABEL}: 약 이름이 아니어서 판정에서 뺐습니다. 이름, 주민등록번호, 연락처는 보내지 마세요.")
                continue
            if (d.get("note") or "").startswith("건강기능식품"):
                out.append(f"- {d['query']}: {d['note']}")
                continue
            hint = f" 혹시 {', '.join(d['suggestions'])} 중 하나인가요?" if d.get("suggestions") else ""
            extra = f" {d['note']}" if d.get("note") else ""
            out.append(f"- {d['query'] or '(빈 값)'}: 허가 의약품 목록에서 찾지 못해 판정에서 뺐습니다.{hint}{extra}")
        out.append("")
    if result.get("truncated"):
        rest = ", ".join(PII_LABEL if PII.search(n) else n for n in (result.get("omitted") or []))
        out += [f"- 한 번에 15개까지만 확인합니다. 확인하지 않은 약: {rest}. 나머지는 따로 보내 주세요." if rest else "- 한 번에 15개까지만 확인합니다. 나머지는 따로 보내 주세요.", ""]

    n_ingr = len({i for d in resolved for i in d["ingredients"]})
    if n_ingr >= POLY_THRESHOLD:
        out += [f"- 확인한 성분이 {n_ingr}개입니다. 여러 약을 오래 드시면 국민건강보험공단 '다제약물 관리사업'(약사가 집으로 찾아가 약을 정리해 주는 무료 상담)을 이용할 수 있는지 공단(1577-1000)에 문의해 보세요.", ""]

    out += ["---", "", "### 약사에게 보여 줄 자세한 자료", ""]
    out += ["**확인한 약**", "", "| 입력 | 확인된 제품 | 성분 |", "|---|---|---|"]
    for d in resolved:
        out.append(f"| {d['query']} | {d['product']} | {', '.join(d['ingredients'])} |")
    notes = [f"- {d['query']}: {d['note']}" for d in resolved if d.get("note")]
    if notes:
        out += ["", *notes]
    out.append("")

    if serious:
        out += ["**함께 먹을 때 확인할 것 (식약처 DUR 원문)**", "", "| 구분 | 약 | 성분 | 식약처 DUR 사유 |", "|---|---|---|---|"]
        for f in serious:
            out.append(f"| {f['type']} | {' + '.join(f['drugs'])} | {', '.join(x for x in f['ingredients'] if x)} | {one_line(f['reason']) or '-'} |")
        out.append("")

    title = "**고령자 주의**" + ("" if result.get("age") is not None else " (65세 이상이라면)")
    out += [title, ""]
    if elderly:
        for f in elderly:
            out.append(f"- {f['drugs'][0]} ({', '.join(x for x in f['ingredients'] if x)}): {one_line(f['reason']) or PLAIN['노인주의']}")
    elif result.get("age") is not None and result["age"] < 65:
        out.append("65세 미만이라 노인주의 항목은 확인하지 않았습니다.")
    else:
        out.append("해당하는 성분이 없습니다.")
    out.append("")

    if info:
        out += ["**참고: 하루 최대 용량과 투여 기간 기준**", ""]
        for f in info:
            out.append(f"- {f['drugs'][0]} ({', '.join(x for x in f['ingredients'] if x)}): {f['type']} {f['reason']}")
        out.append("")

    out += [f"> {DISCLAIMER}", f"> {AI_LINE}", f"> {EMERGENCY}", f"> 기준 데이터: {result.get('source')} (스냅샷 {result.get('snapshot_date')})"]
    if result.get("change_question"):
        out += ["", f"**{CHANGE_LINE}**"]
    return "\n".join(out)


def same_ingredient_groups(findings: list[dict]) -> list[tuple[str, list[str]]]:
    groups: dict[str, list[str]] = {}
    for f in findings:
        if f["type"] != "같은 성분 중복":
            continue
        ing = ", ".join(x for x in f["ingredients"] if x)
        names = groups.setdefault(ing, [])
        for d in f["drugs"]:
            if d not in names:
                names.append(d)
    return list(groups.items())


def josa(word: str, without: str, with_final: str) -> str:
    last = next((ch for ch in reversed(word) if ch.strip()), "")
    code = ord(last) - 0xAC00 if last else -1
    if 0 <= code < 11172:
        return word + (with_final if code % 28 else without)
    return f"{word}{without}({with_final})"


def one_line(s: str) -> str:
    return " ".join((s or "").split()).replace("|", "/")
