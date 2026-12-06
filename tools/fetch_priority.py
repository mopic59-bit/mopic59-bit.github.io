"""Fetch targeted public HIRA attachments for secondary verification."""
import gzip,hashlib,json,re,shutil,sys,zipfile
from pathlib import Path
from urllib.request import Request,urlopen
import openpyxl,xlrd
from index_attachments import inspect

root=Path("inputs"); root.mkdir(exist_ok=True)
out=Path("results");out.mkdir(exist_ok=True)
ledger=[];samples=[]
for post in ["53242","47126","47233","47235","47247","47242","48036","48372"]:
    official="https://www.hira.or.kr/rc/drug/insuadtcrtr/bbsView.do?pgmid=HIRAA030069000400&brdScnBltNo=4&brdBltNo="+post+"&isPopupYn=Y"
    _,files,status=inspect(dict(category="행위" if post=="53242" else "약제",id=post,url=official))
    for i,(label,ext,url) in enumerate(files,1):
        entry=dict(id=post,label=label,ext=ext,url=url,notice=official,ordinal=i);ledger.append(entry)
        if ext not in {"xls","xlsx","zip","csv","etc"}:continue
        try:
            target=root/(post+"-"+str(i)+"."+re.sub(r"[^a-z0-9]","",ext))
            with urlopen(Request(url,headers={"User-Agent":"HIRA public master archive/1.0","Referer":official}),timeout=90) as response,target.open("wb") as sink:
                shutil.copyfileobj(response,sink)
            raw=target.read_bytes()
            entry.update(file=target.name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
            if post=="53242":continue
            workbooks=[(label,raw)]
            if ext=="zip" and zipfile.is_zipfile(target):
                with zipfile.ZipFile(target) as z:
                    workbooks=[(name,z.read(name)) for name in z.namelist() if name.lower().endswith((".xls",".xlsx"))]
            for name,b in workbooks:
                if b.startswith(bytes.fromhex("d0cf11e0")):
                    w=xlrd.open_workbook(file_contents=b,on_demand=True)
                    for tab in w.sheet_names():
                        sh=w.sheet_by_name(tab);samples.append([post,name,tab,sh.nrows,[[str(c)[:100] for c in sh.row_values(k)[:22]] for k in range(min(8,sh.nrows))]])
                        w.unload_sheet(tab)
                elif name.lower().endswith(".xlsx"):
                    import io,itertools
                    w=openpyxl.load_workbook(io.BytesIO(b),read_only=True,data_only=True)
                    for sh in w:
                        samples.append([post,name,sh.title,sh.max_row,[[str(c or "")[:100] for c in rr[:22]] for rr in itertools.islice(sh.values,8)]])
                    w.close()
        except Exception as e:entry["error"]=type(e).__name__+": "+str(e)[:180]
    if not files:ledger.append(dict(id=post,status=status,notice=official))
(out/"priority-ledger.json").write_text(json.dumps(ledger,ensure_ascii=False,indent=2),encoding="utf8")
(out/"early-headers.json").write_text(json.dumps(samples,ensure_ascii=False),encoding="utf8")
print([(x["id"],x.get("bytes",0),x.get("error",x.get("status",""))) for x in ledger])
change=next(x for x in ledger if x["id"]=="53242" and x.get("ordinal")==2 and x.get("bytes"))
import subprocess
subprocess.run([sys.executable,"tools/extract_fee_changes.py",str(root/change["file"]),"--notice","53242","--name",change["label"],"--effective","2026-12-01","--through","2026-12-06","--out",str(out/"dec")],check=True)
