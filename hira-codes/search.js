"use strict";
importScripts("events.js?v=map-1","fields.js","xlsx.js?v=1");
const folder = "data/";
const cache = new Map();
let meta, chunks, revision = 0, matches = [], activeQuery, exactCount = 0, periodCount = 0;
const routing = new Map();
function normalize(value) {
  return String(value || "").normalize("NFKC").toLocaleLowerCase().replace(/[\s·ㆍ_-]+/g, "");
}
// One file is retried up to 3 times (timeout 30 s each) so a single network blip
// among the hundreds of shard requests no longer ends the whole search.
async function get(url) {
  let lastError;
  for (let attempt = 0; attempt < 3; attempt++) {
    if (attempt) await new Promise(r => setTimeout(r, 800 * attempt));
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 30000);
    try {
      const response = await fetch(folder + url, {signal: controller.signal, cache: attempt ? "reload" : "default"});
      if (!response.ok) {
        lastError = new Error("자료 파일 수신 실패 (" + response.status + ")");
        if (response.status === 404) { lastError = new Error("자료가 방금 갱신되었습니다. 페이지를 새로 고친 뒤"); break; }
        continue;
      }
      if (!url.endsWith(".bin")) return await response.json();
      return await new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).json();
    } catch (error) {
      lastError = controller.signal.aborted ? new Error("자료 파일 수신 시간 초과") : error;
    } finally { clearTimeout(timer); }
  }
  throw lastError;
}
async function index(part) {
  if (cache.has(part)) {
    const value = cache.get(part); cache.delete(part); cache.set(part,value); return value;
  }
  const rows = await get(chunks[part].path);
  cache.set(part, rows);
  if (cache.size > 7) cache.delete(cache.keys().next().value);
  return rows;
}
function observe(row, group, q) {
  if (q.kind && row[2] !== q.kind) return null;
  const schema=FIELD_SCHEMA[row[2]]||[], pos=schema.indexOf(q.field);
  if(q.field && pos<0)return null;
  if (q.terms.length) {
    const fields=row[8]||[];
    const nameLabel={"약제":"제품명","행위":"한글명","검사":"한글명","치료재료":"품명"}[row[2]];
    if(q.field){
      const values=pos===0?[row[0]]:fields.map(v=>v[pos]);
      if(q.field===nameLabel)values.push(row[1]);
      if(!values.some(v=>{const text=normalize(v);return q.terms.every(t=>text.includes(t));}))return null;
    }else{
      const hay=normalize([row[0],row[1],row[3],...fields.flatMap(v=>v.slice(1,-1))].join(" | "));
      if(!q.terms.every(t=>hay.includes(t)))return null;
    }
  }
  const events = row[6];
  if (q.asof && codeStatus(recordsOf(row, group), q.asof).state !== "listed") return null;
  if (q.ponly && (q.pfrom || q.pto) && !listedDuring(listedSpans(recordsOf(row, group)), q.pfrom, q.pto)) return null;
  for (let i = events.length - 2; i >= 0; i -= 2) {
    const day = group.dates[events[i]], label = group.labels[events[i+1]];
    if ((!q.start || day >= q.start) && (!q.end || day <= q.end) && matchesLabel(q.label,label)) return [day,label];
  }
  return null;
}
function recordsOf(row, group) {
  const out = [];
  for (let i = 0; i < row[6].length; i += 2) out.push([group.dates[row[6][i]], group.labels[row[6][i+1]]]);
  return out;
}
// 정확 일치: 코드·대표 명칭, 또는 원문 항목(주성분코드·성분명·분류번호 등) 하나가 검색어와 완전히 같은 경우
function isExact(row, q) {
  const term = q.terms.join("");
  if (!term) return false;
  if (normalize(row[0]) === term || normalize(row[1]) === term) return true;
  const schema = FIELD_SCHEMA[row[2]] || [], pos = schema.indexOf(q.field);
  return (row[8] || []).some(v => (pos > 0 ? [v[pos]] : v.slice(1, -1)).some(x => x && normalize(x) === term));
}
const BASE = 2 ** 25;
async function search(q,id) {
  const ranks = [];
  let exactTotal = 0, periodTotal = 0;
  const period = !!(q.pfrom || q.pto);
  q.terms = q.text.trim().split(/\s+/).map(normalize).filter(Boolean);
  let completed = 0;
  const groups=Object.values(meta).filter(g=>!q.kind || g.kinds[q.kind]);
  await Promise.all(groups.map(async g=>{
    if(!g.routes || routing.has(g.key))return;
    try{
      const hints=await get(g.routes);
      if(g.routesFormat===2)hints.forEach(h=>{h[2]=atob(h[2]);});
      routing.set(g.key,hints);
    }catch{/* Search all shards if hints are unavailable. */}
  }));
  if(revision!==id)return;
  const wanted = chunks.map((v,i)=>i).filter(i=>{
    const {group,slot}=chunks[i];
    if(q.kind && !group.kinds[q.kind])return false;
    const hint=routing.get(group.key)?.[slot];
    if(!hint)return true;
    if(q.kind && !hint[0].includes(q.kind))return false;
    return q.terms.every(t=>{
      if (/[\uD800-\uDFFF]/.test(t)) return true;
      if(t.length===1)return hint[1].includes(t);
      for(let n=1;n<t.length;n++){
        if(group.routesFormat===2){
          const bit=(t.charCodeAt(n-1)*40503+t.charCodeAt(n)*34283)&32767;
          if(!(hint[2].charCodeAt(bit>>3)&(1<<(bit&7))))return false;
        }else if(!hint[2].includes(t.slice(n-1,n+1)))return false;
      }
      return true;
    });
  });
  for (let begin=0;begin<wanted.length;begin+=3) {
    const batch = wanted.slice(begin,begin+3);
    const pages = await Promise.all(batch.map(index));
    if (revision !== id) return;
    for (let b=0;b<batch.length;b++) {
      const part=batch[b], group=chunks[part].group;
      pages[b].forEach((row,k)=>{
        const event=observe(row,group,q);
        if (!event) return;
        const exact = isExact(row, q) ? 1 : 0;
        exactTotal += exact;
        if (period && listedDuring(listedSpans(recordsOf(row, group)), q.pfrom, q.pto)) periodTotal++;
        const rank=(exact * 100000000 + Number(event[0].replaceAll("-",""))) * BASE + (BASE-1-(part*8192+k));
        ranks.push(rank);
      });
    }
    completed+=batch.length;
    postMessage({type:"progress",id,completed,total:wanted.length});
  }
  ranks.sort((a,b)=>b-a);
  if (revision !== id) return;
  matches=ranks;activeQuery=q;exactCount=exactTotal;periodCount=period?periodTotal:null;
  await showPage(1,id);
}
async function showPage(page,id) {
  const ids=matches.slice((page-1)*25,page*25).map(x=>BASE-1-(x%BASE));
  const parts=[...new Set(ids.map(n=>Math.floor(n/8192)))];
  const data=new Map(await Promise.all(parts.map(async p=>[p,await index(p)])));
  if (revision!==id) return;
  const rows=ids.map(n=>{
    const p=Math.floor(n/8192),r=data.get(p)[n%8192],g=chunks[p].group;
    const result = [r[0],r[1],r[2],g.key,r[4],r[5],...observe(r,g,activeQuery),r[7]||[],chooseFieldRow(r,activeQuery),r[8]||[]];
    const records = recordsOf(r, g);
    const datesFor = g.key === "drug" ? drugRecordDates : scheduleDates;
    result.push(datesFor(records, koreaDay()));
    result.push({exact: isExact(r, activeQuery), status: codeStatus(records, koreaDay())});
    result.push(records);
    return result;
  });
  postMessage({type:"results",id,total:matches.length,exact:exactCount,period:periodCount,page,rows});
}
async function exportMatches(id, format) {
  const slots=new Map();
  matches.forEach((rank,order)=>{
    const n=BASE-1-(rank%BASE),part=Math.floor(n/8192);
    if(!slots.has(part))slots.set(part,[]);
    slots.get(part).push([n%8192,order]);
  });
  const exportFields=[...new Set(Object.values(FIELD_SCHEMA).flatMap(v=>v.slice(1)))];
  const head=["분류","코드","대표 명칭","검색 일치","현재 상태","상태 기준일","최초 확인일","시행 예정",...exportFields,"항목 판본일","마지막 일치 이력","일치 이력 날짜"];
  const today=koreaDay(), lines=new Array(matches.length);
  for(const [part,positions] of slots){
    const rows=await index(part);
    if(id!==revision)return;
    const group=chunks[part].group;
    for(const [offset,order] of positions){
      const row=rows[offset],[day,label]=observe(row,group,activeQuery);
      const fields=chooseFieldRow(row,activeQuery),schema=FIELD_SCHEMA[row[2]]||[];
      const st=codeStatus(recordsOf(row,group),today);
      lines[order]=[row[2],row[0],row[1],isExact(row,activeQuery)?"정확 일치":"연관 결과",STATUS_TEXT[st.state],st.since,st.first,
        st.planned?st.planned[0]+" "+st.planned[1]:"",...exportFields.map(t=>schema.includes(t)?fields?.[schema.indexOf(t)]||"":""),fields?.[0]||"",label,day];
    }
  }
  if(id!==revision)return;
  const q=activeQuery;
  if(format==="xlsx"){
    const cond=[["항목","값"],["검색어",q.text],["분류",q.kind||"전체"],["검색 항목",q.field||"모든 항목"],["기준일(그 날 유효한 코드)",q.asof||""],
      ["이력 기간",[q.start,q.end].filter(Boolean).join(" ~ ")],["이력 구분",q.label||"전체"],["결과",matches.length+"개 (정확 일치 "+exactCount+"개)"],
      ["내려받은 날(한국시간)",today],["출처","건강보험심사평가원 보험인정기준 자료실 원자료. '현행 목록에 없음'은 최신 전체 목록에 없다는 뜻이며 실제 삭제일은 원문 확인 필요"]];
    postMessage({type:"file",id,format,blob:xlsxBlob([{name:"검색 결과",rows:[head,...lines]},{name:"검색 조건",rows:cond}])});
    return;
  }
  const quoted=value=>{
    const s=String(value??"");
    return '"'+(/^[=+@\-\t\r]/.test(s)?"'":"")+s.replaceAll('"','""')+'"';
  };
  const text="\uFEFF"+[head,...lines].map(line=>line.map(quoted).join(",")).join("\r\n")+"\r\n";
  postMessage({type:"file",id,format,blob:new Blob([text],{type:"text/csv;charset=utf-8"})});
}
self.onmessage=async({data:m})=>{
  try {
    if(m.type==="init"){
      meta=m.meta; chunks=Object.values(meta).flatMap(group=>group.indexes.map((path,slot)=>({path,group,slot})));
      if(chunks.length>=4096) throw new Error("검색 색인 크기 초과");
    } else if(m.type==="search"){revision=m.id;await search(m.query,m.id);}
    else if(m.type==="page" && m.id===revision) await showPage(m.page,m.id);
    else if(m.type==="export" && m.id===revision) await exportMatches(m.id, m.format||"csv");
    else if(m.type==="cancel") revision=m.id;
  } catch(error){postMessage({type:"error",id:m.id,message:error.message});}
};
