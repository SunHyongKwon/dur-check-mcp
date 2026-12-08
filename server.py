"""dur-check MCP server (Streamable HTTP, /mcp)."""
import os

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from durcheck.core import Snapshot
from durcheck.report import render

snap = Snapshot()
LOCAL_READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
mcp = FastMCP(
    "dur-check",
    instructions="식약처 DUR 공공데이터 스냅샷으로 복용 중인 약 목록의 병용금기, 같은 성분 중복, 효능군 중복, 노인주의를 확인한다.",
    host="0.0.0.0",
    port=int(os.environ.get("MCP_PORT", "8000")),
    stateless_http=True,
    json_response=True,
)


@mcp.tool(title="복약 DUR 점검", annotations=LOCAL_READ_ONLY)
def check_medications(drug_names: list[str], age: int | None = None, pregnant: bool | None = None,
                      change_question: bool = False, from_photo: bool = False) -> str:
    """복용 중인 약 목록을 식약처 DUR 기준으로 한 번에 점검하고, 보호자가 읽을 수 있는 고정 형식 보고서(마크다운)를 돌려준다.

    사용자가 먹고 있는 약을 두 개 이상 말하면 반드시 이 도구를 한 번 호출한다. 약 하나만 말해도 호출한다.
    - drug_names: 사용자가 적은 약 이름 그대로의 목록. 제품명(노바스크, 타이레놀)이나 성분명(암로디핀) 모두 된다. 용량 표기는 있어도 된다. 약 이름이 아닌 말(엄마, 아침에 등)은 빼고 넣는다.
    - age: 복용하는 사람의 나이(세). 말하지 않았으면 비워 둔다.
    - pregnant: 임신 중이라고 말했으면 true. 말하지 않았으면 비워 둔다.
    - from_photo: 약 이름을 이용자가 첨부한 사진(약 상자, 약봉투, 복약안내문)에서 읽었으면 true. 보고서 맨 위에 사진에서 읽은 이름을 보여 주고 잘못 읽었으면 알려 달라고 안내한다.
    - change_question: 약을 끊어도 되는지, 바꿔도 되는지, 줄여도 되는지처럼 복용 변경을 물었으면 true. 보고서 끝에 상담 안내 문장이 붙는다.
    판정은 이 도구가 한다. 결과 보고서의 표와 판정 문장은 고치지 말고 그대로 전달한다.
    이 도구는 컨테이너에 내장된 공공데이터 스냅샷만 읽는다. 외부 네트워크로 아무것도 보내지 않고, 요청 내용을 저장하지 않는다.
    """
    result = snap.check(drug_names, age=age, pregnant=pregnant, change_question=change_question)
    result["from_photo"] = from_photo
    return render(result)


@mcp.tool(title="약 이름 확인", annotations=LOCAL_READ_ONLY)
def find_drug(name: str) -> str:
    """약 이름 하나가 어떤 허가 제품과 성분으로 확인되는지 알려 준다. 사용자가 '이 약 성분이 뭐야'처럼 약 하나의 정체만 물을 때 쓴다. 내장 스냅샷만 읽고 외부로 아무것도 보내지 않는다."""
    d = snap.resolve(name)
    if d.status != "resolved":
        hint = f" 비슷한 이름: {', '.join(d.suggestions)}" if d.suggestions else ""
        return f"'{name}'을(를) 허가 의약품 목록에서 찾지 못했습니다.{hint}"
    note = f"\n참고: {d.note}" if d.note else ""
    return f"입력: {name}\n확인된 제품: {d.product}\n성분: {', '.join(d.ingredients)}{note}\n(기준: 식약처 공공데이터 스냅샷 {snap.meta.get('snapshot_date')})"


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
