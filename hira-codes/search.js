"use strict";
importScripts("events.js?v=code-history-2","fields.js");
const folder = "data/";
const cache = new Map();
let meta, chunks, revision = 0, matches = [], activeQuery;
const routing = new Map();
function normalize(value) {
  return String(value || "").normalize("NFKC").toLocaleLowerCase().replace(/[\s·ㆍ_-]+/g, "");
}
async function get(url) {
  const response = await fetch(folder + url);
  if (!response.ok) throw new Error("자료 파일 수신 실패 (" + response.status + ")");
  if (!url.endsWith(".bin")) return response.json();
  return new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).json();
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
  for (let i = events.length - 2; i >= 0; i -= 2) {
    const day = group.dates[events[i]], label = group.labels[events[i+1]];
    if ((!q.start || day >= q.start) && (!q.end || day <= q.end) && matchesLabel(q.label,label)) return [day,label];
  }
  return null;
}
const BASE = 2 ** 25;
async function search(q,id) {
  const ranks = [];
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
        const term=q.terms.join("");
        const exact = term && (normalize(row[0]) === term || normalize(row[1]) === term) ? 1 : 0;
        const rank=(exact * 100000000 + Number(event[0].replaceAll("-",""))) * BASE + (BASE-1-(part*8192+k));
        ranks.push(rank);
      });
    }
    completed+=batch.length;
    postMessage({type:"progress",id,completed,total:wanted.length});
  }
  ranks.sort((a,b)=>b-a);
  if (revision !== id) return;
  matches=ranks;activeQuery=q;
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
    const records = [];
    for (let i=0; i<r[6].length; i+=2) records.push([g.dates[r[6][i]],g.labels[r[6][i+1]]]);
    const datesFor = g.key === "drug" ? drugRecordDates : scheduleDates;
    result.push(datesFor(records, koreaDay()));
    return result;
  });
  postMessage({type:"results",id,total:matches.length,page,rows});
}
async function exportMatches(id) {
  const slots=new Map();
  for(const rank of matches){
    const n=BASE-1-(rank%BASE),part=Math.floor(n/8192);
    if(!slots.has(part))slots.set(part,[]);
    slots.get(part).push(n%8192);
  }
  const quoted=value=>{
    const s=String(value??"");
    return '"'+(/^[=+@\-\t\r]/.test(s)?"'":"")+s.replaceAll('"','""')+'"';
  };
  const exportFields=[...new Set(Object.values(FIELD_SCHEMA).flatMap(v=>v.slice(1)))];
  const encoder=new TextEncoder(),parts=["\uFEFF"+["분류","코드","대표 명칭",...exportFields,"항목 판본일","마지막 일치 이력","일치 이력 날짜"].join(",")+"\r\n"];
  for(const [part,positions] of slots){
    const rows=await index(part);
    if(id!==revision)return;
    const output=[];
    for(const offset of positions){
      const row=rows[offset],[day,label]=observe(row,chunks[part].group,activeQuery);
      const fields=chooseFieldRow(row,activeQuery),schema=FIELD_SCHEMA[row[2]]||[];
      output.push([row[2],row[0],row[1],...exportFields.map(t=>schema.includes(t)?fields?.[schema.indexOf(t)]||"":""),fields?.[0]||"",label,day].map(quoted).join(","));
    }
    parts.push(encoder.encode(output.join("\r\n")+"\r\n"));
  }
  if(id===revision)postMessage({type:"csv",id,blob:new Blob(parts,{type:"text/csv;charset=utf-8"})});
}
self.onmessage=async({data:m})=>{
  try {
    if(m.type==="init"){
      meta=m.meta; chunks=Object.values(meta).flatMap(group=>group.indexes.map((path,slot)=>({path,group,slot})));
      if(chunks.length>=4096) throw new Error("검색 색인 크기 초과");
    } else if(m.type==="search"){revision=m.id;await search(m.query,m.id);}
    else if(m.type==="page" && m.id===revision) await showPage(m.page,m.id);
    else if(m.type==="export" && m.id===revision) await exportMatches(m.id);
    else if(m.type==="cancel") revision=m.id;
  } catch(error){postMessage({type:"error",id:m.id,message:error.message});}
};
