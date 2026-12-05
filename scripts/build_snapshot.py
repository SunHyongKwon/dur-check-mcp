#!/usr/bin/env python3
"""Download MFDS public datasets (data.go.kr) into data/snapshot.sqlite.

Usage: DATA_GO_KR_KEY=... python3 scripts/build_snapshot.py
"""
import datetime, json, os, pathlib, sqlite3, sys, time, urllib.parse, urllib.request

KEY = os.environ["DATA_GO_KR_KEY"]
BASE = "https://apis.data.go.kr/1471000/"
OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "snapshot.sqlite"
ROWS = 500

DUR_OPS = {
    "usjnt": "getUsjntTabooInfoList02",
    "odsn": "getOdsnAtentInfoList02",
    "efcy": "getEfcyDplctInfoList02",
    "pwnm": "getPwnmTabooInfoList02",
    "agrde": "getSpcifyAgrdeTabooInfoList02",
    "cpcty": "getCpctyAtentInfoList02",
    "mdctn": "getMdctnPdAtentInfoList02",
}


def get(path, page):
    q = urllib.parse.urlencode({"serviceKey": KEY, "type": "json", "numOfRows": ROWS, "pageNo": page})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(f"{BASE}{path}?{q}", timeout=60) as r:
                d = json.loads(r.read().decode("utf-8"))
            body = d["body"]
            items = body.get("items") or []
            items = [i.get("item", i) if isinstance(i, dict) else i for i in items]
            return int(body["totalCount"]), items
        except Exception as e:
            print(f"retry {path} p{page}: {e}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"failed {path} page {page}")


def fetch_all(path):
    total, items = get(path, 1)
    pages = (total + ROWS - 1) // ROWS
    for p in range(2, pages + 1):
        items += get(path, p)[1]
        if p % 20 == 0:
            print(f"  {path} {p}/{pages}", file=sys.stderr)
    print(f"{path}: {len(items)}/{total}", file=sys.stderr)
    return items


def main():
    tmp = OUT.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.execute("create table meta (k text primary key, v text)")
    db.execute("create table dur (kind text, row json)")
    for kind, op in DUR_OPS.items():
        db.executemany("insert into dur values (?, ?)",
                       [(kind, json.dumps(r, ensure_ascii=False)) for r in fetch_all(f"DURIrdntInfoService03/{op}")])
    db.execute("create table product (item_seq text primary key, item_name text, ingr_eng text, etc_otc text, cancel text, class text)")
    for r in fetch_all("DrugPrdtPrmsnInfoService08/getDrugPrdtPrmsnInq08"):
        db.execute("insert or replace into product values (?,?,?,?,?,?)",
                   (r.get("ITEM_SEQ"), r.get("ITEM_NAME"), r.get("ITEM_INGR_NAME"), r.get("SPCLTY_PBLC"), r.get("CANCEL_NAME"), r.get("PRDUCT_TYPE")))
    db.execute("create table component (item_seq text, mtral_code text, mtral_nm text, qnt text, unit text)")
    db.executemany("insert into component values (?,?,?,?,?)",
                   [(r.get("ITEM_SEQ"), r.get("MTRAL_CODE"), r.get("MTRAL_NM"), r.get("QNT"), r.get("INGD_UNIT_CD"))
                    for r in fetch_all("DrugPrdtPrmsnInfoService08/getDrugPrdtMcpnDtlInq08")])
    db.execute("create index ix_comp on component(item_seq)")
    db.execute("insert into meta values ('snapshot_date', ?)", (datetime.date.today().isoformat(),))
    db.execute("insert into meta values ('source', ?)", ("식품의약품안전처 DUR 성분정보(DURIrdntInfoService03), 의약품 제품 허가정보(DrugPrdtPrmsnInfoService08), 공공데이터포털",))
    db.commit()
    db.execute("vacuum")
    db.close()
    tmp.replace(OUT)
    print(f"wrote {OUT} {OUT.stat().st_size} bytes", file=sys.stderr)


if __name__ == "__main__":
    main()
