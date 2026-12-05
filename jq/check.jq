# Card-only port of durcheck.core.check + report.render.
# Needs $q (array of names), $age (number or null), $cq (bool). Input: rules.json.
def forms: "(정|캡슐|연질|경질|서방|시럽|현탁|액|과립|산|츄어블|필름|장용|이알|cr|sr|xr|er|주|패취|패치|크림|겔|연고|점안|세립|건조|트로키|좌제|내복|가루|구강|발포|로션|스프레이)";
def nrm: gsub("[\\s\\-_.,·/]+"; "") | ascii_downcase;
def keyof: gsub("\\(.*?\\)"; "") | gsub("[0-9]+(\\.[0-9]+)?\\s*(mg|밀리그램|밀리그람|mcg|마이크로그램|g|그램|ml|밀리리터|%|정|캡슐|t|tab)?"; " "; "i") | nrm;
def stem: (capture("^(?<s>.{2,}?)(?=" + forms + "|[0-9])") | .s) // .;
def oneline: gsub("\\s+"; " ") | sub("^ "; "") | sub(" $"; "") | gsub("\\|"; "/");
def hasfinal: (explode | map(select(. != 32)) | last) as $c | ($c != null and $c >= 44032 and $c < 55204 and (($c - 44032) % 28) > 0);
def isko: (explode | map(select(. != 32)) | last) as $c | ($c != null and $c >= 44032 and $c < 55204);
def josa($a; $b): if isko then (if hasfinal then . + $b else . + $a end) else . + $a + "(" + $b + ")" end;
def uniqkeep: reduce .[] as $x ([]; if index([$x]) then . else . + [$x] end);
def inter($a; $b): [$a[] | select(. as $x | $b | index([$x]))];
. as $R
| ($q | map(select(type == "string") | gsub("^\\s+|\\s+$"; "")) | map(select(length > 0))
   | reduce .[] as $n ({seen: [], out: []}; ($n | nrm) as $k | if (.seen | index([$k])) then . else .seen += [$k] | .out += [$n] end) | .out) as $uniq
| ($uniq | length > 15) as $trunc
| [$uniq[:15][] as $n
    | ($n | keyof) as $k
    | ($R.k[$k] // (if ($k | length) >= 2 then $R.k[$k | stem] else null end)) as $hit
    | if $hit == null then {q: $n, ok: false}
      else {q: $n, ok: true, r: $R.r[$hit[0]], p: (if $hit[1] == 0 then "성분명 입력: " + ($R.r[$hit[0]].i[0]) else $hit[1] end), note: ($hit[2] // "")} end
  ] as $drugs
| [$drugs[] | select(.ok)] as $ok
| ($uniq | to_entries | map({key: .value, value: .key}) | from_entries) as $pos
| (
    [ range(0; $ok | length) as $x | range($x + 1; $ok | length) as $y | $ok[$x] as $a | $ok[$y] as $b
      | ( [ (inter($a.r.L; $b.r.R) + inter($b.r.L; $a.r.R)) | unique[] | $R.U[.]
            | {type: "병용금기", drugs: [$a.q, $b.q], ingredients: [.[0], .[1]], reason: .[2]} ][] ),
        ( inter($a.r.d; $b.r.d) as $shd
          | (if ($shd | length) > 0 then ([$shd[] as $c | $a.r.n[$c] // $R.dn[$c] // $c] | unique)
             else ([inter($a.r.m; $b.r.m)[] as $c | $R.mn[$c] // $c] | unique) end) as $nm
          | select($nm | length > 0)
          | {type: "같은 성분 중복", drugs: [$a.q, $b.q],
             ingredients: [$nm[] as $n | select([$nm[] | . as $o | select($o != $n and ($n | startswith($o)))] | length == 0) | $n],
             reason: "두 약에 같은 성분이 들어 있어 함께 먹으면 그 성분을 두 번 먹게 됩니다."} )
    ]
    + ( [ $ok[] as $d | $d.r.e[] | $R.E[.] as $e | {g: $e[0], s: $e[1], i: $e[2], q: $d.q} ]
        | group_by(.g)
        | map(([.[].q] | unique | sort_by($pos[.])) as $qs | select($qs | length >= 2)
              | ([.[].s | select(. != "")] | unique) as $sers
              | {type: "효능군 중복", drugs: $qs, ingredients: ([.[].i] | unique),
                 reason: ("같은 효능군(" + .[0].g + (if ($sers | length) > 0 then ", " + ($sers | join(", ")) else "" end) + ")의 약이 겹칩니다.")}) )
    + ( if ($age == null or $age >= 65) then [ $ok[] as $d | $d.r.o[] | $R.O[.] | {type: "노인주의", drugs: [$d.q], ingredients: [.[0]], reason: .[1]} ] else [] end )
    + [ $ok[] as $d | ($d.r.c[] | $R.C[.] | select(.[1] != "") | {type: "용량주의", drugs: [$d.q], ingredients: [.[0]], reason: ("기준: " + .[1]), info: true}),
                       ($d.r.t[] | $R.T[.] | select(.[1] != "") | {type: "투여기간주의", drugs: [$d.q], ingredients: [.[0]], reason: ("기준: " + .[1]), info: true}) ]
  ) as $raw
| ([ $raw[] | select(.reason != "") | [.type, (.drugs | sort)] ] ) as $hasreason
| ([ $raw[] | select(.reason != "" or (([.type, (.drugs | sort)]) as $k | $hasreason | index([$k]) | not)) ]
   | reduce .[] as $f ({seen: [], out: []};
       ([$f.type, ($f.drugs | sort), ($f.ingredients | map(. // "") | sort), (if $f.info then "" else $f.reason end)]) as $k
       | if (.seen | index([$k])) then . else .seen += [$k] | .out += [$f] end) | .out) as $dd
| {"병용금기": 0, "같은 성분 중복": 1, "효능군 중복": 2, "임부금기": 3, "특정연령대금기": 4, "노인주의": 5, "용량주의": 6, "투여기간주의": 7} as $order
| ($dd | sort_by([$order[.type], [.drugs[] | $pos[.]], .ingredients])) as $F
| ["병용금기", "같은 성분 중복", "효능군 중복", "임부금기", "특정연령대금기"] as $SER
| [$F[] | select(.type as $t | $SER | index([$t]))] as $serious
| [$F[] | select(.type == "노인주의")] as $elderly
| [$F[] | select(.info)] as $info
| [$drugs[] | select(.ok | not)] as $missing
| {"병용금기": "두 약을 함께 먹으면 위험할 수 있어 식약처가 '함께 쓰지 말 것'으로 지정한 조합입니다.",
   "같은 성분 중복": "같은 성분이 든 약을 두 개 먹으면 그 성분을 정해진 양보다 많이 먹게 될 수 있습니다.",
   "효능군 중복": "효과가 같은 종류의 약이 겹쳐 있습니다. 처방한 병원이 서로 다르면 겹친 줄 모를 수 있습니다.",
   "노인주의": "고령자가 먹을 때 부작용이 생기기 쉬워 주의하도록 지정된 성분입니다."} as $PLAIN
| "식약처 DUR 공공데이터에 있는 병용금기, 같은 성분 중복, 효능군 중복, 고령자 주의 항목만 대조합니다. 건강기능식품, 한약, 음식과의 상호작용은 확인하지 않습니다." as $SCOPE
| "이 결과는 식품의약품안전처 DUR(의약품안전사용서비스) 공공데이터를 그대로 대조한 정보입니다. 진단, 처방, 복약지도가 아닙니다. 약을 끊거나 바꾸지 말고, 이 결과를 들고 약사나 의사와 상담하세요." as $DISC
| "숨이 차거나 의식이 흐려지는 등 응급 증상이 있으면 이 결과를 기다리지 말고 바로 119에 연락하세요." as $EMER
| ([$ok[].r.i[]] | unique | length) as $ni
| if ($drugs | length) == 0 then
    (["## 복약 점검 결과", "", "> " + $SCOPE, "", "약 이름을 찾지 못했습니다. 먹고 있는 약 이름을 쉼표로 나눠 보내 주세요. 예: 노바스크, 리피토, 타이레놀", "", "> " + $DISC] | join("\n"))
  else
  ( ([$serious[], $elderly[]] | reduce .[] as $f ({k: [], c: {}}; (if (.k | index([$f.type])) then . else .k += [$f.type] end) | .c[$f.type] += 1)) as $cnt
    | ([$cnt.k[] as $t | "\($t) \($cnt.c[$t])건"] | join(", ")) as $sum0
    | (if $sum0 == "" then "DUR 기준으로 함께 확인할 조합이 없습니다" else $sum0 end) as $sum
    | ["## 복약 점검 결과", "", "> " + $SCOPE, "",
       "**요약: 약 \($drugs | length)개 중 \($ok | length)개를 확인했습니다. \($sum).**", "",
       "### 1. 확인한 약", "", "| 입력 | 확인된 제품 | 성분 |", "|---|---|---|"]
      + [$ok[] | "| \(.q) | \(.p) | \(.r.i | join(", ")) |"]
      + ([$ok[] | select(.note != "") | "- \(.q): \(.note)"] as $notes | if ($notes | length) > 0 then [""] + $notes else [] end)
      + ["", "### 2. 함께 먹을 때 확인할 것", ""]
      + (if ($serious | length) > 0 then
           ["| 구분 | 약 | 성분 | 식약처 DUR 사유 |", "|---|---|---|---|"]
           + [$serious[] | "| \(.type) | \(.drugs | join(" + ")) | \([.ingredients[] | select(. != null and . != "")] | join(", ")) | \((.reason | oneline) as $r | if $r == "" then "-" else $r end) |"]
           + [""] + [[$serious[].type] | uniqkeep | .[] | "- \(.): \($PLAIN[.])"]
         else ["공개 DUR 자료에서 병용금기, 같은 성분 중복, 효능군 중복 조합을 찾지 못했습니다. 안전하다는 뜻은 아니니 약을 바꾸기 전에는 약사와 확인하세요."] end)
      + ["", "### 3. 고령자 주의" + (if $age != null then "" else " (65세 이상이라면)" end), ""]
      + (if ($elderly | length) > 0 then [$elderly[] | "- \(.drugs[0]) (\([.ingredients[] | select(. != null and . != "")] | join(", "))): \((.reason | oneline) as $r | if $r == "" then $PLAIN["노인주의"] else $r end)"]
         elif ($age != null and $age < 65) then ["65세 미만이라 노인주의 항목은 확인하지 않았습니다."]
         else ["해당하는 성분이 없습니다."] end)
      + [""]
      + (if ($info | length) > 0 then ["### 4. 참고: 하루 최대 용량과 투여 기간 기준", ""] + [$info[] | "- \(.drugs[0]) (\([.ingredients[] | select(. != null and . != "")] | join(", "))): \(.type) \(.reason)"] + [""] else [] end)
      + ( [ $serious | reduce .[] as $f ({asked: [], qs: []};
              if ($f.drugs | length) == 2 and ((.asked | index([$f.drugs])) | not) and ($f.type == "병용금기" or $f.type == "같은 성분 중복" or $f.type == "효능군 중복") then
                .asked += [$f.drugs]
                | ($f.drugs[0] | josa("와"; "과")) as $awa
                | .qs += [ if $f.type == "병용금기" then "\($awa) \($f.drugs[1] | josa("를"; "을")) 함께 먹어도 되는지, 바꿔야 한다면 어느 쪽인지 여쭤보세요."
                           elif $f.type == "같은 성분 중복" then "\($awa) \($f.drugs[1])에 같은 성분(\([$f.ingredients[] | select(. != null and . != "")] | join(", ")))이 있는데 둘 다 먹어도 되는지, 하루 총량은 얼마인지 여쭤보세요."
                           else "\($awa) \($f.drugs[1] | josa("가"; "이")) 같은 종류의 약인데 둘 다 필요한지 여쭤보세요." end ]
              else . end) | .qs ][0] as $qs
          | if ($qs | length) > 0 then ["### 약사·의사에게 물어볼 것", ""] + [range(0; $qs | length) as $i | "\($i + 1). \($qs[$i])"] + [""] else [] end )
      + (if $ni >= 10 then ["- 확인한 성분이 \($ni)개입니다. 여러 약을 오래 드시면 국민건강보험공단 '다제약물 관리사업'(약사가 집으로 찾아가 약을 정리해 주는 무료 상담)을 이용할 수 있는지 공단(1577-1000)에 문의해 보세요.", ""] else [] end)
      + (if ($missing | length) > 0 then ["### 찾지 못한 약", ""] + [$missing[] | "- \(.q): 허가 의약품 목록에서 찾지 못해 판정에서 뺐습니다."] + [""] else [] end)
      + (if $trunc then ["- 한 번에 15개까지만 확인합니다. 나머지는 따로 보내 주세요.", ""] else [] end)
      + ["> " + $DISC, "> " + $EMER, "> 기준 데이터: \($R.meta.source) (스냅샷 \($R.meta.snapshot_date))"]
      + (if $cq then ["", "**복용을 바꾸는 판단은 처방한 의사나 약사와 상의하세요.**"] else [] end)
    | join("\n") )
  end
