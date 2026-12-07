"use strict";

const DRUG_PRICE = "공개 상한금액";
const DRUG_FIELDS = ["주성분코드","주성분명","성분명","업체명","업소명","규격","단위","투여","전문/일반","식약분류","비고"];
const DRUG_FIELD_NAMES = {"주성분명":"성분명","업소명":"업체명"};

function drugText(value) {
  return String(value ?? "").normalize("NFKC").replace(/\s+/g, " ").trim();
}
function drugAmount(value) {
  const text = drugText(value);
  return /^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?(?:\s*원)?$/.test(text)
    ? Number(text.replace(/[,원\s]/g,"")).toLocaleString("ko-KR",{maximumFractionDigits:8}) + "원" : text;
}
function drugDayGroups(events, variants, today) {
  const groups = new Map();
  function dayFor(date) {
    if (!groups.has(date)) groups.set(date,{date,events:[],variants:[],sources:new Set(),diffs:[]});
    return groups.get(date);
  }
  for (const event of events) {
    const day = dayFor(event[0]);
    day.events.push(event);
    day.sources.add(event[5]);
  }
  for (const variant of variants) {
    const day = dayFor(variant[0]);
    day.variants.push(variant);
    day.sources.add(variant.at(-1));
  }
  const dates = drugRecordDates(events, today);
  const days = [...groups.values()].sort((a,b) => a.date.localeCompare(b.date));
  const state = new Map();
  for (const day of days) {
    const labels = day.events.map(e => e[1]);
    day.first = day.date === dates.first;
    day.planned = day.date > today || (labels.length > 0 && labels.every(label=>label.includes("예정")));
    const removed = labels.some(label => matchesLabel("@remove",label));
    const added = labels.some(label => matchesLabel("@add",label));
    const restart = added;
    const explicitChange = labels.some(label => /변경|정정|비고 확인/.test(label));
    const values = new Map(), stated = new Set();
    function observe(field, value) {
      value = field === DRUG_PRICE ? drugAmount(value) : drugText(value);
      if (!value) return;
      if (!values.has(field)) values.set(field, new Set());
      values.get(field).add(value);
    }
    function diff(field, from, to) {
      if (from === to || day.diffs.some(d=>d.field===field && d.from===from && d.to===to)) return;
      day.diffs.push({field,from,to});
    }
    for (const e of day.events) {
      const isList = DRUG_LIST_ROWS.has(e[1]);
      const isNotice = DRUG_NEW_NOTICE.has(e[1]) || e[1] === "고시 변경";
      if (isList || isNotice) {
        observe("제품명",e[2]);
        observe(DRUG_PRICE,e[3]);
      }
      for (const part of String(e[4] || "").split(/\s+[·|]\s+/)) {
        const change = part.match(/^([^:：]+)[:：]\s*(.*?)\s*→\s*(.+)$/);
        if (change) {
          let [,field,from,to] = change.map(drugText);
          if (/금액|약가|상한가/.test(field) && [from,to].every(v=>/^[\d.,\s]+원?$/.test(v)||v==="원본 공란")) field=DRUG_PRICE;
          else {
            const key=field.replace(/\s*(?:의\s*)?변경$/,"").trim();
            if (["제품명",...DRUG_FIELDS].includes(key)) field=DRUG_FIELD_NAMES[key]||key;
          }
          if (field===DRUG_PRICE) { from=drugAmount(from); to=drugAmount(to); }
          diff(field,from,to);
          stated.add(field);
          if (to!=="원본 공란") observe(field,to);
          continue;
        }
        if (isList || isNotice) {
          const field = DRUG_FIELDS.find(key=>part.startsWith(key+" "));
          if (field) observe(DRUG_FIELD_NAMES[field]||field,part.slice(field.length+1));
        }
      }
    }
    for (const v of day.variants) {
      ["주성분코드","성분명","업체명","제품명"].forEach((field,i)=>observe(field,v[i+1]));
    }
    if (restart && !day.planned) state.clear();
    for (const [field, candidates] of values) {
      // Incomplete rows do not imply a deletion. Conflicting same-day values
      // cannot establish a safe baseline for the next comparison.
      if (candidates.size !== 1) {
        if (!day.planned) state.delete(field);
        continue;
      }
      const [value] = candidates;
      if (!removed && !restart && !day.planned && !stated.has(field) && state.has(field))
        diff(field,state.get(field),value);
      if (!day.planned) state.set(field,value);
    }
    if (!day.planned && removed) state.clear();
    for (const item of day.diffs) {
      if (!day.planned && item.to==="원본 공란") state.delete(item.field);
    }
    day.price = values.get(DRUG_PRICE)?.size === 1 ? [...values.get(DRUG_PRICE)][0] : "";
    day.lifecycle = removed || added || day.first || day.planned;
    day.changed = !day.planned && (day.diffs.length>0 || explicitChange || removed || (added && !day.first));
    day.important = day.changed || day.lifecycle || day === days[0];
    day.tags = [];
    if (day.planned) day.tags.push("시행 예정");
    if (removed) day.tags.push(...new Set(labels.filter(label=>matchesLabel("@remove",label))));
    if (added || day.first) {
      if (day.first) day.tags.push(labels.includes("한시급여 신설") ? "한시급여 신설" : dates.formal ? "등재 확인" : "목록 첫 확인");
      else day.tags.push(...new Set(labels.filter(label=>matchesLabel("@add",label))));
    }
    if (day.changed && (day.diffs.length || explicitChange)) day.tags.push("변경");
    if (!day.tags.length) day.tags.push(day === days[0] ? "가장 이른 자료" : "자료 확인");
    day.diffs.sort((a,b)=>Number(b.field===DRUG_PRICE)-Number(a.field===DRUG_PRICE));
  }
  return {dates,days};
}

function renderCodeHistory(events,record,sources,query) {
  const kind=record[2], drug=kind==="약제", material=kind==="치료재료";
  const {dates,days}=drug ? drugDayGroups(events,record[10]||[],koreaDay())
    : buildScheduleHistory(events,record[10]||[],kind,sources,koreaDay());
  const monetary=d=>drug?d.field===DRUG_PRICE:d.amount;
  const changes = days.filter(day=>day.changed);
  const latest = changes.at(-1);
  const root = node("section",undefined,"drug-story");
  const metrics = node("dl",undefined,"drug-milestones");
  function metric(label,value,description) {
    const cell=node("div");
    cell.append(node("dt",label),node("dd",value),node("small",description));
    metrics.append(cell);
  }
  metric(dates.title || (dates.formal ? "등재일" : "목록 첫 확인"),dates.first||"확인 필요",
    dates.first ? (dates.hint || (dates.formal ? "고시 또는 목록에 명시된 날짜" : "수록 자료에서 처음 확인한 날짜")) : "시작일을 특정할 자료 없음");
  const fields=latest?[...new Set(latest.diffs.map(d=>d.field))]:[];
  const summary=!drug && fields.length>2 ? fields.slice(0,2).join(" · ")+" 외 "+fmt(fields.length-2)+"개 항목" : fields.join(" · ");
  metric(drug?"최근 변경일":"최근 변경 확인일",latest?.date||"확인된 변경 없음",
    latest ? (latest.editionOnly?"판본 대조 · ":"") + (summary || latest.events.map(e=>e[1]).filter((v,i,a)=>a.indexOf(v)===i).join(" · ")) : "수록된 이력 기준");
  root.append(metrics);
  const top=node("div",undefined,"drug-timeline-head");
  const title=node("h3","날짜별 이력");
  const controls=node("div",undefined,"drug-history-controls");
  const year=node("select"), mode=node("select");
  year.setAttribute("aria-label","이력 연도"); mode.setAttribute("aria-label","이력 표시 범위");
  year.add(new Option("전체 연도",""));
  for (const y of [...new Set(days.map(day=>day.date.slice(0,4)))].reverse()) year.add(new Option(y+"년",y));
  for (const [value,label] of [["main","주요 이력"],["price",drug||material?"상한금액 변경":"금액·점수 변경"],["field","그 밖의 항목 변경"],["life",drug?"등재·제외·예정":"신설·종료·예정"],["all","전체 기록"]]) mode.add(new Option(label,value));
  if (query.start || query.end || query.label) mode.value="all";
  controls.append(year,mode);top.append(title,controls);
  const list=node("div",undefined,"drug-timeline");
  const status=node("small",undefined,"drug-count");
  status.setAttribute("aria-live","polite");
  root.append(top,status,list);
  function render() {
    const visible=days.filter(day=>(!year.value||day.date.startsWith(year.value)) &&
      (mode.value==="all" || (mode.value==="main" && day.important) ||
      (mode.value==="price" && day.diffs.some(monetary)) ||
      (mode.value==="field" && day.diffs.some(d=>!monetary(d))) ||
      (mode.value==="life" && day.lifecycle))).reverse();
    list.replaceChildren();
    status.textContent="전체 변경일 "+fmt(changes.length)+"개 · "+fmt(visible.length)+"개 날짜 표시";
    if (!visible.length) list.append(node("p","이 조건에서 확인된 이력이 없습니다.","drug-empty"));
    let lastYear="";
    for (const day of visible) {
      const y=day.date.slice(0,4);
      if (y!==lastYear) {list.append(node("h4",y+"년","drug-year"));lastYear=y;}
      const item=node("article",undefined,"drug-day");
      const heading=node("div",undefined,"drug-day-head");
      const stamp=node("time",day.date);stamp.dateTime=day.date;heading.append(stamp);
      for (const tag of day.tags) {
        const tone=tag==="변경"?"change":/제외|삭제|종료/.test(tag)?"end":/등재|첫 확인|재수록|추가|신설/.test(tag)?"start":"neutral";
        heading.append(node("span",tag,"drug-tag "+tone));
      }
      if ((query.start||query.end||query.label) && day.events.some(e=>(!query.start||e[0]>=query.start)&&(!query.end||e[0]<=query.end)&&matchesLabel(query.label,e[1])))
        heading.append(node("span","검색 조건 일치","drug-tag neutral"));
      item.append(heading);
      if(day.notes?.length)item.append(node("p",day.notes.join(" · "),"drug-record-note"));
      if (day.diffs.length) {
        const table=node("table",undefined,"drug-diff");
        table.setAttribute("aria-label",day.date+" 변경 전후");
        const head=table.createTHead().insertRow();
        for(const name of ["변경 항목","변경 전","변경 후"]) {const th=node("th",name);th.scope="col";head.append(th);}
        const body=table.createTBody();
        function appendDiff(d) {
          const row=body.insertRow(),header=node("th",d.field);header.scope="row";
          if(d.scope)header.append(node("small",d.scope,"diff-scope"));
          row.append(header);row.insertCell().textContent=d.from;row.insertCell().textContent=d.to;
          return row;
        }
        const diffs=mode.value==="price" ? day.diffs.filter(monetary) :
          mode.value==="field" ? day.diffs.filter(d=>!monetary(d)) : day.diffs;
        const limit=drug ? diffs.length : 4;
        const overflow=diffs.map(appendDiff).slice(limit);
        item.append(table);
        if(overflow.length){
          const setOpen=open=>{
            for(const row of overflow)row.hidden=!open;
            more.textContent=open?"항목 접기":"변경 항목 "+fmt(overflow.length)+"개 더 보기";
            more.setAttribute("aria-expanded",String(open));
          };
          const more=button("",()=>setOpen(more.getAttribute("aria-expanded")!=="true"),"textbtn history-more");
          setOpen(false);item.append(more);
        }
      } else if ((day.first||day.lifecycle) && day.price) {
        item.append(node("p","공개 상한금액 "+day.price,"drug-initial-price"));
      } else if (!drug) {
        const labels=[...new Set(day.events.map(e=>e[1]))];
        if(labels.length)item.append(node("p",labels.join(" · "),"drug-record-note"));
        const values=(day.samples||[]).filter(x=>x.field!=="한글명"&&x.field!=="명칭"&&x.field!=="품명");
        const sample=values.length?values:(day.samples||[]).slice(0,1);
        if(sample.length && (day.important || mode.value==="all")){
          const brief=node("div",undefined,"history-sample");
          for(const x of sample.slice(0,3)){
            const line=node("p");line.append(node("span",x.field+"　"),node("strong",x.value));
            if(x.scope)line.append(node("small"," · "+x.scope));brief.append(line);
          }
          item.append(brief);
        }
      } else if (day.changed || !day.important) {
        const labels=[...new Set(day.events.map(e=>e[1]==="최초 관측"&&!day.first?"목록 수록 확인":e[1]))];
        item.append(node("p",labels.join(" · ")||"판본별 항목 확인","drug-record-note"));
      }
      const urls=new Map();
      for(const id of day.sources) {
        const source=sources[id],url=official(source?.[2]);
        if(url && !urls.has(url)) urls.set(url,source[0]);
      }
      if(urls.size){
        const nav=node("div",undefined,"drug-citations");
        for(const [url,name] of urls){
          const a=link(urls.size===1?"심평원 원문 ↗":"심평원 원문 "+(nav.childElementCount+1)+" ↗",url);
          a.title=name;nav.append(a);
        }
        item.append(nav);
      }
      list.append(item);
    }
  }
  year.onchange=mode.onchange=render;render();return root;
}
