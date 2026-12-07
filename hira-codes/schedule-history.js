"use strict";

const MATERIAL_SCOPES=new Set(["급여","비급여","정액수가","선별급여","전액본인부담","본인일부부담","허가초과","산정불가","행위료 포함"]);
const DETAIL_KEYS=/^(급여구분|분류번호|중분류코드|중분류|분류|장|절|규격|자재규격|단위|제조·수입사|제조사|수입사|수입업소|구코드|보상률|부담자|질병군관련근거|행위관련근거|관련근거|적용 종료일)\s+(.+)$/;
const MATERIAL_PAIR=/^(상한금액|코드|품명|규격|단위|제조사|수입사)\s+(.+?)\s*→\s*(.+)$/;
function historyText(value){return String(value??"").normalize("NFKC").replace(/\s+/g," ").trim();}
function historyNumber(value,unit=""){
  const s=historyText(value), m=s.match(/^(-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?)\s*(원|점|%)?$/);
  if(!m)return s;
  return Number(m[1].replaceAll(",","")).toLocaleString("ko-KR",{maximumFractionDigits:12})+(m[2]||unit);
}
function historyValueKey(value){return historyText(value).replace(/\s/g,"");}

function scheduleRow(event,kind,sources) {
  const [date,label,rawName,rawAmount,rawDetail,source]=event;
  const type=scheduleLabel(label), name=historyText(rawName), bits=String(rawDetail||"").split(/\s+·\s+/).map(historyText);
  const material=kind==="치료재료", drg=kind==="포괄수가(DRG)";
  const fields=new Map(), pairs=[], scope=[];
  const nameKey=drg?"명칭":material?"품명":"한글명";
  const amountKeys=new Set();
  // Some DRG workbooks store an unlabeled number in the name column before a qualifier.
  const numericTitle=drg && name.match(/^(-?[\d,.]+)\s*\/\s*(.+)$/);
  if(numericTitle){
    fields.set("원문 수치(단위 미기재)",historyNumber(numericTitle[1]));
    fields.set("산정 조건",numericTitle[2]);
  } else if(name)fields.set(nameKey,name);
  function amount(field,value,unit){
    const shown=historyNumber(value,unit);
    if(shown){fields.set(field,shown);amountKeys.add(field);}
  }
  if(material)amount("상한금액",rawAmount,"원");
  else for(const term of String(rawAmount||"").split(/\s+·\s+/)){
    const m=historyText(term).match(/^(.+?)\s+(-?[\d,.]+\s*(?:원|점|%)?)$/);
    if(!m)continue;
    const field=m[1]==="상대가치"?"상대가치점수":m[1];
    amount(field,m[2],/점수$/.test(field)?"점":"");
  }
  for(const bit of bits){
    const paired=material && bit.match(MATERIAL_PAIR);
    if(paired){
      const [,field,before,after]=paired, monetary=field==="상한금액";
      const from=monetary?historyNumber(before,"원"):before, to=monetary?historyNumber(after,"원"):after;
      if(historyValueKey(from)!==historyValueKey(to))pairs.push({field,from,to,amount:monetary});
      continue;
    }
    const m=bit.match(DETAIL_KEYS);
    if(!m)continue;
    const field=m[1]==="수입업소"?"수입사":m[1];
    const val=(field==="장"||field==="절") && /^\d+$/.test(m[2]) ? String(Number(m[2])) : m[2];
    fields.set(field,val);
  }
  let family;
  if(drg){
    family=label.replace(/\s+(?:종료 목록 수록|종료일 명시|신설|변경|수록|종료)(?: 예정)?$/,"");
    scope.push(family,fields.get("부담자"),fields.get("급여구분"));
  } else if(material){
    family="치료재료";
    scope.push(bits.find(bit=>MATERIAL_SCOPES.has(bit)) || "구분 미기재");
  } else {
    family="수가";
    const sheet=historyText(sources[source]?.[1]);
    const sector=/한방/.test(sheet)?"한방":/약국/.test(sheet)?"약국":/의.?치과/.test(sheet)?"의·치과":/치과/.test(sheet)?"치과":/의과/.test(sheet)?"의과":"직역 미기재";
    scope.push(sector,bits.find(bit=>/^(비급여|100대100|급여)$/.test(bit))||"급여구분 미기재");
    if(bits.includes("시범사업"))scope.push("시범사업 포함");
    const qualifier=name.split(" / ").slice(1).join(" / ");
    if(qualifier)scope.push(qualifier);
  }
  const basis=bits.find(bit=>/^(자료 기준일|고시 기준일|게시일 기준(?: 관측)?)$/.test(bit));
  return {date,label,type,name,source,fields,pairs,amountKeys,family,scope:scope.filter(Boolean).join(" · "),basis};
}

function buildScheduleHistory(events,variants,kind,sources,today) {
  const bucket=new Map();
  function group(date){
    if(!bucket.has(date))bucket.set(date,{date,events:[],rows:[],sources:new Set(),diffs:[],tags:[],notes:[],samples:[]});
    return bucket.get(date);
  }
  for(const event of events){
    const day=group(event[0]);day.events.push(event);day.sources.add(event[5]);
    day.rows.push(scheduleRow(event,kind,sources));
  }
  // Edition fields record observations as of a workbook, independently of effective-date events.
  const schema=FIELD_SCHEMA[kind]||[];
  for(const v of variants){
    const day=group(v[0]), fields=new Map();
    schema.slice(1).forEach((field,i)=>{if(historyText(v[i+1]))fields.set(field,historyText(v[i+1]));});
    if(!fields.size)continue;
    const source=v.at(-1),name=fields.get("한글명")||fields.get("품명")||"";
    day.sources.add(source);
    day.rows.push({date:v[0],label:"판본 항목 확인",type:"observed",name,source,fields,pairs:[],amountKeys:new Set(),family:"판본",scope:"판본 항목",basis:"판본 기준일"});
  }
  const days=[...bucket.values()].sort((a,b)=>a.date.localeCompare(b.date));
  // If one date contains multiple parallel names, keep each named series separate on every date.
  const multi=new Set();
  for(const day of days){
    const names=new Map();
    for(const row of day.rows){
      if(!row.name||row.type==="end"||row.type==="reference"||row.label==="최초등재일")continue;
      const name=historyValueKey(row.name);
      if(names.has(row.scope)&&names.get(row.scope)!==name)multi.add(row.scope);
      names.set(row.scope,name);
    }
  }
  const dates=scheduleDates(events,today);
  const firstDay=bucket.get(dates.first);
  const firstFormal=firstDay?.rows.find(r=>r.label==="최초등재일") ||
    firstDay?.rows.find(r=>r.type==="start" && !r.basis);
  if(firstFormal){
    dates.title=firstFormal.label==="최초등재일"?"최초 등재일":"신설 기록일";
    dates.hint=firstFormal.label==="최초등재일"?"원자료에 명시된 최초 등재일":"원자료에 신설·신규로 기록된 날짜";
  } else {
    dates.title="자료 첫 확인";dates.hint="수록 자료에서 처음 확인한 날짜";
  }
  const states=new Map();
  for(const day of days){
    const partitions=new Map(), boundaries=[], asserted=new Set(), notes=new Set(), tags=new Set();
    const present=day.rows.filter(r=>r.family!=="판본");
    const future=day.date>today;
    const hasChange=present.some(r=>r.type==="change");
    const hasEnd=present.some(r=>r.type==="end");
    const hasStart=present.some(r=>r.type==="start");
    const hasPlanned=future || present.some(r=>r.type==="planned");
    const hasReference=present.some(r=>r.type==="reference");
    day.first=day.date===dates.first;
    for(const row of day.rows){
      let scope=row.scope;
      if(multi.has(scope) && row.name)scope+=" · "+row.name;
      if(row.basis && (row.family!=="판본" || !present.length))notes.add(row.basis);
      if(row.type==="end"||row.type==="start")boundaries.push({...row,scope});
      if(row.type==="end"||row.type==="planned"||row.type==="reference"){
        tags.add(row.label);
        continue;
      }
      if(row.label==="최초등재일")continue; // Retrospective first-listing column can carry a later edition's product name.
      if(row.type==="start")tags.add(row.label);
      if(!partitions.has(scope))partitions.set(scope,{family:row.family,values:new Map(),amounts:new Set(),pairs:[]});
      const p=partitions.get(scope);
      for(const [field,value] of row.fields){
        if(!p.values.has(field))p.values.set(field,new Map());
        p.values.get(field).set(historyValueKey(value),value);
      }
      for(const field of row.amountKeys)p.amounts.add(field);
      p.pairs.push(...row.pairs);
    }
    // A boundary affects only its matching series. Unspecified qualifiers match any value.
    function crosses(boundary,family,scope) {
      if(family==="판본")return true;
      if(family!==boundary.family)return false;
      const target=scope.split(" · ");
      return boundary.scope.split(" · ").every((part,i)=>part.includes("미기재")||part===target[i]);
    }
    if(boundaries.length && !future){
      for(const [scope,state] of states){
        if(boundaries.some(row=>crosses(row,state.family,scope)))states.delete(scope);
      }
    }
    for(const [scope,p] of partitions){
      const closed=boundaries.some(row=>row.type==="end" && crosses(row,p.family,scope));
      const prior=states.get(scope)?.values || new Map();
      const stated=new Set();
      function diff(d){
        const id=JSON.stringify([scope,d.field,d.from,d.to]);
        if(!asserted.has(id))day.diffs.push({...d,scope});
        asserted.add(id);
      }
      for(const pair of p.pairs){stated.add(pair.field);diff(pair);}
      for(const [field,values] of p.values){
        if(values.size>1){
          notes.add("같은 날짜·적용 범위에 복수 값이 있어 해당 항목은 원문 확인");
          if(!future)prior.delete(field);
          continue;
        }
        const [[valueKey,value]]=values;
        if(prior.has(field)&&historyValueKey(prior.get(field))!==valueKey && !stated.has(field) && !closed)
          diff({field,from:prior.get(field),to:value,amount:p.amounts.has(field)});
        if(!future && !closed)prior.set(field,value);
        if(p.amounts.has(field)||field==="명칭"||field==="품명"||field==="한글명")
          day.samples.push({field,value,scope});
      }
      if(!future&&!closed)states.set(scope,{family:p.family,values:prior});
    }
    day.lifecycle=day.first||hasStart||hasEnd||hasReference||hasPlanned;
    day.changed=!future && (hasChange||hasEnd||(hasStart&&!day.first)||day.diffs.length>0);
    day.editionOnly=day.diffs.length>0 && day.diffs.every(d=>d.scope==="판본 항목" || d.scope.startsWith("판본 항목 · ")) && !hasChange && !hasStart && !hasEnd;
    if(day.editionOnly)notes.add("판본에서 확인한 차이 · 실제 시행일 미상");
    day.important=day.changed||day.lifecycle||day===days[0];
    if(hasPlanned)tags.add("시행 예정");
    if(day.first)tags.add(dates.title);
    if((day.diffs.length||hasChange) && !future)tags.add("변경");
    if(!tags.size)tags.add("자료 확인");
    day.tags=[...tags];day.notes=[...notes];
    day.diffs.sort((a,b)=>Number(b.amount)-Number(a.amount)||a.scope.localeCompare(b.scope,"ko"));
  }
  return {dates,days};
}
