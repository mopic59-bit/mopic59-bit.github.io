"""Rebuild the static catalog from a local HIRA archive and its notice manifest."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path,help="Parent of 약품급여목록표, 행위 코드 and 재료 코드")
    p.add_argument("work",type=Path,help="Private intermediate and cache directory outside the website")
    p.add_argument("--manifest",type=Path)
    p.add_argument("--seed",type=Path,help="Existing drug site public/seed directory")
    p.add_argument("--workers",type=int,default=4)
    a=p.parse_args()
    here=Path(__file__).resolve().parent
    web=here.parent
    work=a.work.resolve()
    root=a.root.resolve()
    if work.is_relative_to(web) or work.is_relative_to(root):
        p.error("Use a separate work directory outside the web and source folders.")
    files=[a.manifest] if a.manifest else list(root.glob("*manifest*.xlsx"))
    if len(files)!=1 or not files[0].is_file():p.error("Specify one notice workbook using --manifest.")
    manifest=files[0].resolve()
    for name in ("약품급여목록표","행위 코드","재료 코드"):
        if not (root/name).is_dir():p.error("Missing source directory: "+name)
    for name in ("drug","fee","material","catalog"):
        (work/name).mkdir(parents=True,exist_ok=True)
    def run(program,*args):
        subprocess.run([sys.executable,str(here/program),*[str(x) for x in args]],check=True)
    seed=a.seed or work/"seed"
    if not a.seed:
        run("rebuild_drug_seed.py","--coverage",here/"audit/drug-coverage.json","--sources",root/"약품급여목록표","--output",seed)
    run("export_drugs.py","--seed",seed,"--sources",root/"약품급여목록표","--manifest",manifest,"--output",work/"drug")
    run("extract_fees.py","--root",root,"--out",work/"fee","--workers",a.workers)
    run("extract_materials.py",root/"재료 코드","--output",work/"material","--workers",a.workers)
    run("source_catalog.py","--root",root,"--manifest",manifest,"--out",work/"catalog")
    run("extract_drug_amendments.py","--sources",root/"약품급여목록표","--notices",work/"catalog/notices.json","--out",work/"drug-amendments")
    for key,filename in (("drug","drug"),("fee","fees"),("material","material")):
        run("pack.py",key,work/key/(filename+".jsonl.gz"),work/key/(key+"-sources.json"))
        if key=="drug":
            run("augment.py","drug",work/"drug-amendments/drug-amendments.jsonl.gz",work/"drug-amendments/drug-amendment-sources.json","drug-amendments")
        run("routes.py",key)
    run("coverage.py","--catalog",work/"catalog","--drug",work/"drug/drug-coverage.json","--fees",work/"fee/fee-audit.json",
        "--material",work/"material/material-coverage.json","--out",web/"data")
    for name in ("drug/drug-coverage.json","drug-amendments/drug-amendment-coverage.json","fee/fee-audit.json","material/material-coverage.json","catalog/coverage.json"):
        (here/"audit"/Path(name).name).write_bytes((work/name).read_bytes())
    print("Updated:",json.loads((web/"data/coverage.json").read_bytes())["asof"])


if __name__=="__main__":
    main()
