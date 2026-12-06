"""Add verified individual records from historical fee and drug notices to the initial index."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from augment import merge
from extract_drug_amendments import build as amendments
from remote_drugs import Cache, available_books
from routes import build as routes

web=Path("hira-codes")
data=web/"data"
meta=json.loads((data/"coverage.json").read_bytes())
notices=json.loads(gzip.decompress((data/meta["board"]).read_bytes()))
rows={str(r["id"]):r for r in notices}


def update_notes(group, notes):
    path=data/(group+"-coverage.json")
    doc=json.loads(path.read_bytes())
    doc["notes"].extend(notes)
    path.write_text(json.dumps(doc,ensure_ascii=False),encoding="utf8")
    meta["notes"].extend(notes)


with tempfile.TemporaryDirectory() as temporary:
    tmp=Path(temporary)
    originals=tmp/"originals"
    originals.mkdir()
    drug=tmp/"drug"
    CachePath=Cache(tmp/"cache")
    used=[]
    for number in ("47233","47235","47242","47247"):
        books=available_books(rows[number],CachePath,originals)
        if not books:raise ValueError("Missing verified official workbook "+number)
        used.append(number)
    index=tmp/"register.json"
    index.write_text(json.dumps(notices,ensure_ascii=False),encoding="utf8")
    amendments(originals,index,drug)
    with gzip.open(drug/"drug-amendments.jsonl.gz","rt",encoding="utf8") as s:
        oxygen=next((json.loads(line) for line in s if '"A00000001"' in line),{})
    if not any(e[0]=="2001-01-01" and "산소" in e[2] for e in oxygen.get("events",[])):
        raise ValueError("Historical oxygen product code and date not verified")
    merge(data,"drug",drug/"drug-amendments.jsonl.gz",drug/"drug-amendment-sources.json","early-notices")
    routes(data,"drug")
    audit=json.loads((drug/"drug-amendment-coverage.json").read_bytes())
    update_notes("drug",[f"2002년 약가파일과 고시 별표 4개 게시물의 이력 {sum(audit['eventTypes'].values()):,}건을 추가했습니다. 산소(외용) A00000001 등에서 2001년 적용기록이 확인됩니다. 해당 시기 전체 월별 목록에는 공백이 있습니다."])
    earlyfee=tmp/"pharmacy.bin"
    earlyfee.write_bytes(gzip.compress(json.dumps([rows["47126"]],ensure_ascii=False).encode()))
    fee=tmp/"fee"
    subprocess.run([sys.executable,str(web/"tools/remote_fees.py"),"--register",str(earlyfee),"--out",str(fee)],check=True)
    with gzip.open(fee/"fees.jsonl.gz","rt",encoding="utf8") as s:
        z=next((json.loads(line) for line in s if '"Z1000"' in line),{})
    if not any(e[0]=="1999-11-15" and "약국관리료" in e[2] for e in z.get("events",[])):
        raise ValueError("Pharmacy service code and date not verified")
    merge(data,"fee",fee/"fees.jsonl.gz",fee/"fee-sources.json","pharmacy-47126")
    routes(data,"fee")
    update_notes("fee",["약제 자료실 게시물 47126의 약국 서비스 수가를 행위에 포함했습니다. 약국관리료 Z1000의 1999년 11월 15일 적용기록을 확인할 수 있습니다."])
    (data/"coverage.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf8")
    subprocess.run([sys.executable,str(web/"tools/verify.py")],check=True)

