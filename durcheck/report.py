"""Render a check() result as a fixed-format Korean report. Same input -> same text."""
from __future__ import annotations

PLAIN = {
    "병용금기": "두 약을 함께 먹으면 위험할 수 있어 식약처가 '함께 쓰지 말 것'으로 지정한 조합입니다.",
    "같은 성분 중복": "같은 성분이 든 약을 두 개 먹으면 그 성분을 정해진 양보다 많이 먹게 될 수 있습니다.",
    "효능군 중복": "효과가 같은 종류의 약이 겹쳐 있습니다. 처방한 병원이 서로 다르면 겹친 줄 모를 수 있습니다.",
    "임부금기": "임신 중에는 쓰지 않도록 지정된 성분입니다.",
    "특정연령대금기": "이 나이대에는 쓰지 않도록 지정된 성분입니다.",
    "노인주의": "고령자가 먹을 때 부작용이 생기기 쉬워 주의하도록 지정된 성분입니다.",
}
SERIOUS = ("병용금기", "같은 성분 중복", "효능군 중복", "임부금기", "특정연령대금기")
CHANGE_LINE = "복용을 바꾸는 판단은 처방한 의사나 약사와 상의하세요."
DISCLAIMER = ("이 결과는 식품의약품안전처 DUR(의약품안전사용서비스) 공공데이터를 그대로 대조한 정보입니다. "
              "진단이나 처방이 아닙니다. 약을 끊거나 바꾸지 말고, 이 결과를 들고 약사나 의사와 상담하세요.")


def render(result: dict) -> str:
    drugs = result["drugs"]
    findings = result["findings"]
    serious = [f for f in findings if f["type"] in SERIOUS]
    elderly = [f for f in findings if f["type"] == "노인주의"]
    info = [f for f in findings if f.get("info")]
    resolved = [d for d in drugs if d["status"] == "resolved"]
    missing = [d for d in drugs if d["status"] != "resolved"]

    out = ["## 복약 점검 결과", ""]
    if not drugs:
        out += ["약 이름을 찾지 못했습니다. 먹고 있는 약 이름을 쉼표로 나눠 보내 주세요. 예: 노바스크, 리피토, 타이레놀", "", f"> {DISCLAIMER}"]
        return "\n".join(out)
    counts = {}
    for f in serious + elderly:
        counts[f["type"]] = counts.get(f["type"], 0) + 1
    summary = ", ".join(f"{k} {v}건" for k, v in counts.items()) or "DUR 기준으로 함께 확인할 조합이 없습니다"
    out += [f"**요약: 약 {len(drugs)}개 중 {len(resolved)}개를 확인했습니다. {summary}.**", ""]

    out += ["### 1. 확인한 약", "", "| 입력 | 확인된 제품 | 성분 |", "|---|---|---|"]
    for d in resolved:
        out.append(f"| {d['query']} | {d['product']} | {', '.join(d['ingredients'])} |")
    notes = [f"- {d['query']}: {d['note']}" for d in resolved if d.get("note")]
    if notes:
        out += ["", *notes]
    out.append("")

    out += ["### 2. 함께 먹을 때 확인할 것", ""]
    if serious:
        out += ["| 구분 | 약 | 성분 | 식약처 DUR 사유 |", "|---|---|---|---|"]
        for f in serious:
            out.append(f"| {f['type']} | {' + '.join(f['drugs'])} | {', '.join(x for x in f['ingredients'] if x)} | {one_line(f['reason']) or '-'} |")
        out += [""] + [f"- {t}: {PLAIN[t]}" for t in dict.fromkeys(f["type"] for f in serious)]
    else:
        out.append("DUR 병용금기, 같은 성분 중복, 효능군 중복에 해당하는 조합이 없습니다.")
    out.append("")

    title = "### 3. 고령자 주의" + ("" if result.get("age") is not None else " (65세 이상이라면)")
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
        out += ["### 4. 참고: 하루 최대 용량과 투여 기간 기준", ""]
        for f in info:
            out.append(f"- {f['drugs'][0]} ({', '.join(x for x in f['ingredients'] if x)}): {f['type']} {f['reason']}")
        out.append("")

    if missing:
        out += ["### 찾지 못한 약", ""]
        for d in missing:
            hint = f" 혹시 {', '.join(d['suggestions'])} 중 하나인가요?" if d.get("suggestions") else ""
            out.append(f"- {d['query'] or '(빈 값)'}: 허가 의약품 목록에서 찾지 못해 판정에서 뺐습니다.{hint}")
        out.append("")
    if result.get("truncated"):
        out += ["- 한 번에 15개까지만 확인합니다. 나머지는 따로 보내 주세요.", ""]

    out += [f"> {DISCLAIMER}", f"> 기준 데이터: {result.get('source')} (스냅샷 {result.get('snapshot_date')})"]
    if result.get("change_question"):
        out += ["", f"**{CHANGE_LINE}**"]
    return "\n".join(out)


def one_line(s: str) -> str:
    return " ".join((s or "").split()).replace("|", "/")
