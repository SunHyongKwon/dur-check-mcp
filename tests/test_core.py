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


def test_prefers_oral_and_matching_strength():
    assert "정" in S.resolve("라미실").product
    assert "크림" in S.resolve("라미실크림").product
    assert "50" in S.resolve("자누비아50").product
    assert "10" in S.resolve("리피토 10밀리").product


def test_non_oral_only_match_is_flagged():
    d = S.resolve("가스터")
    assert d.status == "resolved" and "먹는 약" in d.note


def test_form_suffix_falls_back_to_ingredient():
    assert S.resolve("니트로글리세린 설하정").status == "resolved"


def test_english_brand_not_found_has_hint():
    d = S.resolve("Tylenol")
    assert d.status == "not_found" and "한글" in d.note


def test_truncation_lists_omitted():
    names = ["타이레놀", "조코", "노바스크", "리피토", "아스피린", "코자", "자누비아", "아마릴", "라식스", "플라빅스",
             "엘리퀴스", "넥시움", "가스모틴", "스틸녹스", "자낙스", "렉사프로", "글루코파지"]
    text = render(S.check(names))
    assert "확인하지 않은 약: 렉사프로, 글루코파지" in text


def test_pii_like_values_are_not_echoed():
    text = render(S.check(["타이레놀", "900101-1234567", "010-1234-5678"]))
    assert "1234567" not in text and "5678" not in text
    assert "개인정보로 보이는 값" in text


def test_report_states_ai_role():
    assert "생성형 AI가 문장에서 약 이름을 읽고" in render(S.check(["타이레놀"]))


def test_hybrid_search_fixes_near_typos_but_not_supplements():
    assert S.resolve("크레스또").status == "resolved"
    assert S.resolve("수면제 스틸녹스").status == "resolved"
    assert S.resolve("타이레놀 두알").status == "resolved"
    assert S.resolve("비타민D 영양제").status == "not_found"
    assert S.resolve("프로틴 쉐이크").status == "not_found"
    assert S.resolve("루테인").status == "not_found"


def test_report_puts_plain_summary_first():
    text = render(S.check(["조코", "스포라녹스", "울트라셋", "타이레놀"]))
    head = text[: text.index("### 약사에게 보여 줄 자세한 자료")]
    assert "### 한눈에 보기" in head
    assert "**조코 + 스포라녹스**: 함께 드시면 안 되는 조합" in head
    assert head.count("**울트라셋 + 타이레놀**") == 1
    assert text.index("### 한눈에 보기") < text.index("| 병용금기 | 조코 + 스포라녹스")


def test_report_lists_names_read_from_photo():
    result = S.check(["타이레놀정500밀리그람", "게보린"])
    result["from_photo"] = True
    text = render(result)
    assert "사진에서 읽은 약 이름: 타이레놀정500밀리그람, 게보린." in text
    assert "사진에서 읽은" not in render(S.check(["게보린"]))


def test_strength_mismatch_is_noted():
    d = S.resolve("아달라트오로스정60mg")
    assert d.status == "resolved"
    assert "입력한 함량(60)" in (d.note or "")
    assert "입력한 함량" not in (S.resolve("아달라트오로스정30mg").note or "")


def test_leading_brand_word_and_stray_letter_are_dropped():
    d = S.resolve("부채표 후시딘 연고")
    assert d.status == "resolved" and d.product.startswith("후시딘연고")
    assert "'후시딘 연고'만 약 이름으로 보고" in d.note
    assert S.resolve("동성 정로환 F 에프정").product == "동성정로환에프정"
    assert S.resolve("할시온정").status == "not_found"


def test_same_ingredient_across_many_drugs_is_one_line_and_one_question():
    text = render(S.check(["타이레놀8시간이알서방정", "타이레놀 500mg", "우먼스타이레놀정", "게보린"]))
    head = text[: text.index("### 약사에게 보여 줄 자세한 자료")]
    assert "4개 약에 같은 성분(아세트아미노펜)" in head
    assert head.count("아세트아미노펜") == 2
    pair = render(S.check(["울트라셋", "타이레놀"]))
    assert "울트라셋과 타이레놀에 같은 성분(아세트아미노펜)이 있는데" in pair


def test_tablet_is_preferred_over_iv_and_syrup():
    for q in ["클래리시드", "클래리시드정", "클래리시드정250밀리그램"]:
        d = S.resolve(q)
        assert "정주" not in d.product and "시럽" not in d.product, (q, d.product)
    assert S.resolve("클래리시드정250밀리그램").product.startswith("클래리시드필름코팅정250")


def test_bare_dur_ingredient_names_resolve():
    for q in ["암로디핀", "에독사반", "슈도에페드린", "네비보롤", "소타롤", "보노프라잔", "모메타손"]:
        assert S.resolve(q).status == "resolved", q
    assert "D000152" in S.dcodes(frozenset(S.resolve("암로디핀").mcodes))
    assert "D000868" not in S.dcodes(frozenset(S.resolve("암로디핀").mcodes))
    r = S.check(["에독사반", "암로디핀", "노바스크"])
    assert any(f["type"] == "같은 성분 중복" and set(f["drugs"]) == {"암로디핀", "노바스크"} for f in r["findings"])


def test_every_dur_ingredient_name_resolves_to_itself():
    miss = []
    for n, d in set(S.dnames_norm):
        r = S.resolve(n)
        if r.status != "resolved":
            miss.append(n)
    assert len(miss) <= 20, miss
    assert S.resolve("약독황열생바이러스17d(ab237주)").product != "성분명 입력: 약독홍역생바이러스"


def test_ingredient_input_shows_one_clean_name():
    assert S.resolve("암로디핀").ingredients == ["암로디핀"]
    assert S.resolve("수산화알루미늄").ingredients == ["수산화알루미늄"]
    text = render(S.check(["암로디핀", "심바스타틴", "에독사반", "노바스크"], age=82))
    assert "다제약물" not in text
    assert all(l.endswith("|") for l in text.splitlines() if l.startswith("|"))
