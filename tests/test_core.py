from durcheck.core import Snapshot
from durcheck.report import render

S = Snapshot()


def types(r):
    return [(f["type"], tuple(f["drugs"])) for f in r["findings"]]


def test_contraindicated_pair():
    r = S.check(["리피토", "케토코나졸"])
    assert ("병용금기", ("리피토", "케토코나졸")) in types(r)


def test_same_ingredient_and_class_duplicate():
    r = S.check(["타이레놀", "판콜에이"])
    t = types(r)
    assert ("같은 성분 중복", ("타이레놀", "판콜에이")) in t
    assert ("효능군 중복", ("타이레놀", "판콜에이")) in t


def test_psychotropic_without_component_rows():
    d = S.resolve("스틸녹스")
    assert d.status == "resolved" and "졸피뎀" in d.ingredients


def test_elderly_only_when_age_unknown_or_65_plus():
    assert any(f["type"] == "노인주의" for f in S.check(["트리아졸람"], age=80)["findings"])
    assert not any(f["type"] == "노인주의" for f in S.check(["트리아졸람"], age=40)["findings"])


def test_unknown_drug_is_not_judged():
    r = S.check(["노바스크", "없는약이름"])
    assert [d["status"] for d in r["drugs"]] == ["resolved", "not_found"]
    assert all("없는약이름" not in f["drugs"] for f in r["findings"])


def test_empty_and_duplicates():
    assert S.check([])["drugs"] == []
    assert len(S.check(["노바스크", "노바스크 "])["drugs"]) == 1


def test_deterministic_report():
    names = ["노바스크 5mg", "리피토", "타이레놀", "판콜에이", "스틸녹스", "케토코나졸", "트리아졸람"]
    outs = {render(S.check(names, age=78)) for _ in range(5)}
    assert len(outs) == 1


def test_report_has_disclaimer():
    assert "약사나 의사와 상담" in render(S.check(["노바스크"]))


def test_change_question_line_is_fixed():
    out = render(S.check(["클래리시드", "콜킨"], change_question=True))
    assert out.rstrip().endswith("**복용을 바꾸는 판단은 처방한 의사나 약사와 상의하세요.**")
    assert out.count("| 병용금기 |") == 1


def test_dose_variants_do_not_trigger_note():
    assert S.resolve("조코").note == ""


def test_ambiguous_short_or_generic_names_are_not_judged():
    for n in ["파스", "비타민", "감기약"]:
        assert S.resolve(n).status == "not_found", n


def test_typo_within_one_jamo_is_corrected_with_note():
    d = S.resolve("클라리스로마이신")
    assert d.status == "resolved" and "알아듣고" in d.note
    assert ("병용금기", ("클라리스로마이신", "콜킨")) in types(S.check(["클라리스로마이신", "콜킨"]))


def test_withdrawn_product_found_with_status_note():
    d = S.resolve("포시가")
    assert d.status == "resolved" and "상태입니다" in d.note


def test_english_ingredient_name():
    assert S.resolve("amlodipine").status == "resolved"


def test_report_has_scope_questions_and_emergency_line():
    out = render(S.check(["조코", "스포라녹스"]))
    assert "식약처 DUR 공공데이터에 있는" in out
    assert "조코와 스포라녹스를 함께 먹어도 되는지" in out
    assert "119" in out


def test_no_finding_is_not_called_safe():
    out = render(S.check(["노바스크"]))
    assert "안전하다는 뜻은 아니니" in out
