"""Inspect worksheet headers and published effective-date clauses in original HIRA documents."""
import io
import itertools
import json
import re
import struct
import zipfile
import zlib
from pathlib import Path
from urllib.request import Request, urlopen

import olefile
import xlrd
import openpyxl
from index_attachments import inspect

records = []


def header(post, name, b):
    if b[:4] == bytes.fromhex("d0cf11e0"):
        with olefile.OleFileIO(io.BytesIO(b)) as ole:
            if ole.exists("FileHeader") and ole.exists("BodyText"):
                compressed = bool(ole.openstream("FileHeader").read()[36] & 1)
                for key in ole.listdir():
                    if key[0] != "BodyText" or len(key)!=2: continue
                    data = ole.openstream(key).read()
                    if compressed: data = zlib.decompress(data, -15)
                    pos = 0
                    while pos+4 <= len(data):
                        head = int.from_bytes(data[pos:pos+4],"little")
                        pos+=4
                        length=head>>20
                        if length==4095:
                            length=int.from_bytes(data[pos:pos+4],"little")
                            pos+=4
                        if (head & 1023)==67:
                            s=re.sub(r"[\x00-\x1f]"," ",data[pos:pos+length].decode("utf-16-le","replace")).strip()
                            if re.search(r"시행|적용|2002|유예|경과|별표",s):
                                records.append([post,name,"고시 문안",s[:500]])
                        pos+=length
                return
        book=xlrd.open_workbook(file_contents=b,on_demand=True)
        for sh in book.sheets():
            records.append([post,name,sh.name,sh.nrows,[[str(c)[:110] for c in sh.row_values(i)[:28]] for i in range(min(6,sh.nrows))]])
        return
    if zipfile.is_zipfile(io.BytesIO(b)):
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            if "xl/workbook.xml" in z.namelist():
                w=openpyxl.load_workbook(io.BytesIO(b),read_only=True,data_only=True)
                for sh in w:
                    records.append([post,name,sh.title,sh.max_row,[[str(c or "")[:110] for c in row[:28]] for row in itertools.islice(sh.values,6)]])
                w.close()
            else:
                for f in z.infolist():
                    if f.filename.lower().endswith((".xlsx",".xls",".hwp")) and f.file_size < 200_000_000:
                        header(post,name+" / "+f.filename,z.read(f))


for f in Path("inputs").glob("*"):
    post=f.name.split("-")[0]
    if post not in ("47233","47242","48036","48372"): continue
    try: header(post,f.name,f.read_bytes())
    except Exception as exc: records.append([post,f.name,type(exc).__name__,str(exc)[:120]])
for post in ("47248","47249"):
    notice=f"https://www.hira.or.kr/rc/drug/insuadtcrtr/bbsView.do?pgmid=HIRAA030069000400&brdScnBltNo=4&brdBltNo={post}&isPopupYn=Y"
    _,files,status=inspect(dict(category="약제",id=post,url=notice))
    for name,ext,url in files:
        try:
            with urlopen(Request(url,headers={"Referer":notice,"User-Agent":"HIRA public archive/1.0"}),timeout=75) as r:
                header(post,name,r.read(40_000_001))
        except Exception as exc: records.append([post,name,type(exc).__name__,str(exc)[:120]])
Path("results/historical-schemas.json").write_text(json.dumps(records,ensure_ascii=False),encoding="utf8")
print(f"Checked {len(records)} official worksheet or notice fragments.")

