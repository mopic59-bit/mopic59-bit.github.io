"use strict";
const FIELD_SCHEMA={
  "약제":["제품코드","주성분코드","성분명","업체명","제품명"],
  "행위":["수가코드","분류번호","한글명","영문명"],
  "검사":["수가코드","분류번호","한글명","영문명"],
  "치료재료":["코드","중분류","중분류코드","품명"]
};
function fieldText(s){return String(s??"").normalize("NFKC").toLowerCase().replace(/[\s·ㆍ_-]+/g,"");}
function chooseFieldRow(row,q){
  const schema=FIELD_SCHEMA[row[2]]||[],variants=row[8]||[];
  const terms=q.terms||q.text.trim().split(/\s+/).map(fieldText).filter(Boolean);
  const pos=schema.indexOf(q.field);
  let best=null,score=-1;
  for(const v of variants){
    const selected=pos>0?v[pos]:[row[0],...v.slice(1,-1)].join(" ");
    const text=fieldText(selected);
    const matches=terms.filter(t=>text.includes(t)).length;
    const value=matches*100+v.slice(1,-1).filter(Boolean).length;
    if(value>score){best=v;score=value;}
  }
  return best;
}
