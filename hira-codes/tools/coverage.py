"""Publish the source notice register and coverage notes for a completed import."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_bytes())


def publish(catalog, drug, fees, material, out):
    notices=load(catalog/"notices.json")
    records=load(catalog/"coverage.json")
    data=gzip.compress(json.dumps(notices,ensure_ascii=False,separators=(",",":")).encode(),mtime=0)
    board="notices-"+hashlib.sha256(data).hexdigest()[:12]+".bin"
    (out/board).write_bytes(data)
    dd,fd,md=load(drug),load(fees),load(material)
    fee_dates=sorted(x["asof"] for x in fd["files"] if x.get("asof"))
    notes=[
        f"약제는 {dd['first']}부터 {dd['latest']}까지 {dd['snapshotCount']:,}개 시점의 목록을 비교했습니다. 한약제제의 마지막 비교 목록은 {dd['herbLatest']}입니다. 금액은 공개 상한금액 기준입니다.",
        f"행위·검사는 기준일 {fee_dates[0]}–{fee_dates[-1]}인 수가파일 {len(fd['files']):,}개를 처리했습니다. 과거 적용일을 소급 기재한 행과 가산·종별 코드가 포함됩니다. 검사 필터는 의·치과 제2장 검사료 기준입니다. 영상·초음파 등 다른 장은 전체 분류로 검색할 수 있습니다.",
        f"치료재료는 {md['first_event']}부터의 기록을 수록했습니다. 첨부 {md['found']:,}개 중 {md['with_rows']:,}개에서 코드 이력을 추출했습니다. 날짜·금액 등 검증 보류 {md['quarantined_rows']:,}행이 있습니다. 변경 전·후와 향후 시행 예정은 원본 시트를 함께 확인해 주세요.",
        f"공식 게시물 {len(notices):,}건의 제목·게시일·원문 링크를 제공합니다. 코드 검색에 수록된 기간과 게시물 보유 기간에는 차이가 있습니다."
    ]
    for k in ("약제","행위","치료재료"):
        c=records["categories"][k]
        notes.append(f"{k} 게시물 {c['notices']:,}건 중 보유 파일과 연결된 게시물 {c['noticesWithLocalFile']:,}건 · 게시일 {c['firstPosted']}–{c['lastPosted']}.")
    drug_manifest=load(out/"drug.json")
    if "drug-amendments" in drug_manifest.get("annexes",{}):
        count=drug_manifest["annexes"]["drug-amendments"]["events"]
        notes.append(f"약제 고시 및 과거 약가파일의 추가 근거 {count:,}건을 함께 수록했습니다. 2006년 7월의 보훈급여 자료는 해당 구분을 표시합니다.")
    fee_manifest=load(out/"fee.json")
    if "2026-12-01" in fee_manifest.get("annexes",{}):
        notes.append("행위·검사는 2026년 12월 1일자 심평원 변경표(게시물 53242)의 신설·변경·삭제 내역을 추가로 수록했습니다.")
    result=dict(asof=records["observedAt"][:10],groups=["drug","fee","material"],board=board,notes=notes)
    if (out/"official-attachments.json").is_file():
        attached=load(out/"official-attachments.json")
        result["attachmentFile"]="official-attachments.bin"
        notes.append(f"심평원 게시물에서 확인한 공식 첨부 {attached['attachments']:,}개를 게시물별로 제공합니다.")
    (out/"coverage.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("catalog","drug","fees","material","out"):
        p.add_argument("--"+k,required=True,type=Path)
    a=p.parse_args()
    publish(a.catalog,a.drug,a.fees,a.material,a.out)
