"use strict";
const $ = id => document.getElementById(id);
const node = (tag, text, cls) => {
  const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; return n;
};
const button = (text, fn, cls) => {const b=node("button",text,cls);b.type="button";b.onclick=fn;return b;};
const fmt = n => n.toLocaleString("ko-KR");
const labels = {drug:"약제",fee:"행위 · 검사",material:"치료재료",drg:"포괄수가(DRG)"};
const types=["전체","약제","행위","검사","치료재료","포괄수가(DRG)"];
let meta={}, coverage, worker, generation=0,pageNum=1, current, openToken=0, autoOpen="";
const binary = async path => {
  const r=await fetch("data/"+path);
  if(!r.ok)throw new Error("자료를 받을 수 없습니다 ("+r.status+").");
  return new Response(r.body.pipeThrough(new DecompressionStream("gzip"))).json();
};
async function json(path) {
  const r=await fetch("data/"+path,{cache:"no-cache"});
  if(!r.ok)throw new Error("자료 목록을 받을 수 없습니다 ("+r.status+").");
  return r.json();
}
function official(url) {
  try { const u=new URL(url);return ["https:","http:"].includes(u.protocol) && /(^|\.)hira\.or\.kr$/.test(u.hostname)?u.href:null; } catch {return null;}
}
function link(title,url){const a=node("a",title);a.href=url;a.target="_blank";a.rel="noopener";return a;}
function hint(t){$("items").replaceChildren(node("div",t,"hint"));$("pager").replaceChildren();}
function takeQuery(){return {text:$("q").value.trim(),kind:document.querySelector("[name=kind]:checked")?.value||"",field:$("field").value,asof:$("asof-date").value,start:$("start").value,end:$("end").value,label:$("event").value};}
function fieldChoices(selected=""){
  const kind=takeQuery().kind,schema=kind?(FIELD_SCHEMA[kind]||[]):[...new Set(Object.values(FIELD_SCHEMA).flat())];
  $("field").replaceChildren(new Option("모든 항목",""),...schema.map(k=>new Option(k,k)));
  if(schema.includes(selected))$("field").value=selected;
}
function fieldsView(kind,code,values){
  const dl=node("dl",undefined,"source-fields"),schema=FIELD_SCHEMA[kind]||[];
  schema.forEach((label,i)=>{const cell=node("div");cell.append(node("dt",label),node("dd",i===0?code:(values?.[i]||"원문 미기재")));dl.append(cell);});
  return dl;
}
function updateUrl(q, code="") {
  const url=new URL(location.href);url.search="";
  for(const [k,v] of Object.entries({q:q.text,kind:q.kind,field:q.field,on:q.asof,from:q.start,to:q.end,event:q.label,code}))if(v)url.searchParams.set(k,v);
  history.replaceState(null,"",url);
}
function run(resetLink=true){
  if(!worker)return;
  if(!$("form").reportValidity())return;
  const q=takeQuery();
  if(q.start && q.end && q.end<q.start){$("end").setCustomValidity("종료일은 시작일 이후여야 합니다.");$("end").reportValidity();return;}
  if(resetLink){autoOpen="";updateUrl(q);}
  generation++;current=null;$("status").textContent="검색 중";hint("선택한 자료의 코드를 대조하고 있습니다.");
  worker.postMessage({type:"search",id:generation,query:q});
}
function renderResults(m) {
  pageNum=m.page;
  $("status").textContent=fmt(m.total)+"개 코드"+(m.exact?" · 정확 일치 "+fmt(m.exact)+"개":"");
  if(resultObserver)resultObserver.disconnect();
  summaryQueue.length=0;
  if(!m.total){hint("해당 조건에 맞는 코드가 없습니다. 명칭 일부 또는 다른 기간으로 검색해 보세요.");return;}
  const query=takeQuery(), filtered=!!(query.start||query.end||query.label);
  const drugList=query.kind==="약제";
  const firstLabel=drugList?"목록 첫 확인":"자료 첫 확인";
  const lastLabel=drugList?"최근 변경 표기일":"최근 변경 확인일";
  const header=node("div",undefined,"listHead drug-list-head");
  const columns=[drugList?"약제 · 제품코드":query.kind?query.kind+" · 코드":"분류 · 코드",
    drugList?"제품명 · 성분":"명칭 · 분류 정보",firstLabel,lastLabel];
  columns.forEach(t=>header.append(node("span",t)));
  $("items").replaceChildren(header);
  let section="";
  const related=m.total-m.exact;
  const pending=new WeakMap();
  resultObserver=new IntersectionObserver(entries=>{
    for(const entry of entries){
      if(entry.isIntersecting && pending.has(entry.target)){
        summaryQueue.push(pending.get(entry.target));
        resultObserver.unobserve(entry.target);
      }
    }
    loadVisibleSummaries();
    if(summaryQueue.length)loadVisibleSummaries();
  },{rootMargin:"150px"});
  for(const r of m.rows){
    const info=r[12]||{};
    const want=info.exact?"exact":"related";
    if(query.text && want!==section){
      section=want;
      const cap=node("div",undefined,"result-section sec-"+want);
      cap.append(node("strong",want==="exact"?"정확 일치":"연관 결과"),
        node("span",want==="exact"?fmt(m.exact)+"개 · 코드·명칭·성분코드 등이 검색어와 똑같은 항목":fmt(related)+"개 · 검색어가 명칭·성분·업체 등에 포함된 항목"));
      $("items").append(cap);
    }
    const b=button("",()=>openHistory(r),"hit drug-hit");
    const id=node("span",r[0],"mono"),product=node("span",undefined,"drug-hit-product");
    if(!query.kind)id.prepend(node("small",r[2],"result-kind"));
    product.append(node("strong",r[1]));
    if(info.status){
      const st=info.status, badge=node("span",STATUS_TEXT[st.state],"state-badge state-"+st.state);
      badge.title=st.state==="absent"?"최신 전체 목록에 없음 · 실제 삭제일은 원문 확인":st.since?"기준 기록 "+st.since:"";
      product.append(badge);
      if(st.planned)product.append(node("span","예정 "+st.planned[0]+" "+unifiedLabel(st.planned[1]),"state-badge state-planned"));
    }
    const v=r[9];
    if(v){
      const info=r[2]==="약제"?[v[2],v[3],v[1]]:r[2]==="치료재료"?[v[1],v[2]]:[v[1],v[3]];
      const subtitle=info.filter(Boolean).join(" · ");if(subtitle)product.append(node("small",subtitle));
    }
    function dateCell(label,value){
      const cell=node("span",undefined,"drug-hit-date");
      const text=node("span",value);cell.append(node("small",label),text);b.append(cell);return text;
    }
    b.append(id,product);
    dateCell(firstLabel,r[11]?.first||"확인 필요");
    const last=dateCell(lastLabel,r[11]?.latest||"상세 확인");
    if(r[3]!=="drug"){
      last.textContent="자료 비교 중";
      pending.set(b,{r,last});
      resultObserver.observe(b);
    }
    if(filtered)product.append(node("small","검색 조건 일치　"+r[6]+" · "+r[7],"drug-match"));
    $("items").append(b);
  }
  const max=Math.ceil(m.total/25), goto=p=>worker.postMessage({type:"page",id:generation,page:p});
  const prev=button("이전",()=>goto(pageNum-1)),next=button("다음",()=>goto(pageNum+1));
  prev.disabled=pageNum===1;next.disabled=pageNum===max;
  const download=(label,format)=>{const b=button(label,()=>{b.disabled=true;b.textContent="파일 준비 중";worker.postMessage({type:"export",id:generation,format});},"textbtn export");b.dataset.format=format;b.dataset.label=label;return b;};
  $("pager").replaceChildren(prev,node("span",fmt(pageNum)+" / "+fmt(max)),next,download("엑셀로 받기","xlsx"),download("CSV로 받기","csv"));
  if(autoOpen){const hit=m.rows.find(r=>r[0]===autoOpen);autoOpen="";if(hit)openHistory(hit);}
}
const sourcesCache={};
let resultObserver, runningSummaries=0;
const summaryQueue=[], historyCache=new Map(), dateCache=new Map();
function historyShard(path){
  if(!historyCache.has(path)){
    const promise=binary(path).catch(error=>{if(historyCache.get(path)===promise)historyCache.delete(path);throw error;});
    historyCache.set(path,promise);
    if(historyCache.size>5)historyCache.delete(historyCache.keys().next().value);
  }
  return historyCache.get(path);
}
async function historyRecords(r){
  const g=meta[r[3]];
  const [bundle,sources,...patches]=await Promise.all([historyShard(g.histories[r[4]]),(sourcesCache[g.key]??=binary(g.sources).catch(error=>{delete sourcesCache[g.key];throw error;})),...(r[8]||[]).map(([file])=>historyShard(g.overlays[file]))]);
  const [code,baseEvents]=bundle[r[5]];
  if(code!==r[0])throw new Error("색인과 원자료 코드가 다릅니다.");
  const events=[...baseEvents];
  patches.forEach((shard,i)=>{const [patchCode,extra]=shard[r[8][i][1]];if(patchCode!==code)throw new Error("추가 이력의 코드가 다릅니다.");events.push(...extra);});
  events.sort((a,b)=>a[0].localeCompare(b[0]));
  return {events,sources};
}
async function loadVisibleSummaries(){
  if(runningSummaries>=2)return;
  runningSummaries++;
  try{
    while(summaryQueue.length){
      const {r,last}=summaryQueue.shift();
      if(!last.isConnected)continue;
      const key=[koreaDay(),r[3],r[0]].join("/");
      try{
        let text=dateCache.get(key);
        if(!text){
          const {events,sources}=await historyRecords(r);
          if(!last.isConnected)continue;
          const history=buildScheduleHistory(events,r[10]||[],r[2],sources,koreaDay());
          text=history.days.filter(day=>day.changed).at(-1)?.date||"확인된 변경 없음";
          dateCache.set(key,text);
          if(dateCache.size>250)dateCache.delete(dateCache.keys().next().value);
        }
        last.textContent=text;
      }catch{
        last.textContent=r[11]?.latest?r[11].latest+" (원문 표기)":"상세 확인";
      }
    }
  }finally{runningSummaries--;}
}

let attachmentPromise;
function allAttachments(){
  if(!attachmentPromise)attachmentPromise=(async()=>{
    const out=coverage.attachmentFile?await binary(coverage.attachmentFile).catch(()=>({})):{}; 
    try{
      const response=await fetch("data/audit/drug/drug-master-verification.json.gz");
      if(response.ok){
        const verified=await new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).json();
        for(const entry of verified){
          const key="약제/"+entry.id,choices=(entry.fetched||[]).filter(v=>entry.hashes.includes(v[2])&&official(v[1]));
          if(!choices.length)continue;
          const group=out[key]||(out[key]=["원본 검증",[]]);
          for(const [name,url] of choices)if(!group[1].some(v=>v[2]===url))group[1].push([name||"약제급여목록 원본","",url]);
        }
      }
    }catch{/* The primary HIRA source link remains available for every verified record. */}
    return out;
  })();
  return attachmentPromise;
}
async function originalRecords(r,events,sources,q,isDrug){
  const within=e=>(!q.start||e[0]>=q.start)&&(!q.end||e[0]<=q.end)&&matchesLabel(q.label,e[1]);
  const attachments=await allAttachments();
  const frag=document.createDocumentFragment();
  if(r[9]){
    const show=(v)=>{const section=node("section",undefined,"field-panel");section.append(fieldsView(r[2],r[0],v));
      const source=sources[v[v.length-1]],url=official(source?.[2]);
      section.append(url?link(v[0]+" 판본 · "+source[0],url):node("small",v[0]+" 판본"));return section;};
    frag.append(show(r[9]));
    if(r[10]?.length>1){const variants=node("details");variants.append(node("summary","다른 판본의 항목 보기"));for(const v of r[10])if(v.join()!==r[9].join())variants.append(show(v));frag.append(variants);}
  }
  const namesByDate=new Map();
  for(const e of events){if(!namesByDate.has(e[0]))namesByDate.set(e[0],new Set());namesByDate.get(e[0]).add(e[2]);}
  const sharedSchedule=(r[2]==="행위"||r[2]==="검사")&&[...namesByDate.values()].some(names=>names.size>1);
  if(sharedSchedule)frag.append(node("p","같은 적용일에 서로 다른 명칭이 수록된 코드입니다. 각 행의 원문 시트와 수가 분류를 확인하세요.","hint"));
  for(let i=events.length-1;i>=0;i--){
    const e=events[i],before=events[i-1],prev=isDrug && before && before[0]<e[0]?before:null,s=sources[e[5]],article=node("article",undefined,"entry");
    const top=node("div",e[0],"mono");const kind=unifiedLabel(e[1]);top.append(node("span",kind,"badge kind-"+kind.replace(/[·\s]/g,"")));if(kind!==e[1])top.append(node("small","원문 구분 "+e[1],"orig-label"));
    if(q.start||q.end||q.label)if(within(e))top.append(node("span","선택한 조건","badge"));
    article.append(top,node("h3",e[2]));
    const amount=v=>(["약제","치료재료"].includes(r[2]) && /^\d+(\.\d+)?$/.test(String(v)))?Number(v).toLocaleString("ko-KR")+"원":String(v??"");
    if(e[3]!=="" && e[3]!=null){
      const price=amount(e[3]);
      const closed=x=>x&&(/삭제|급여중지|급여정지|목록 제외/.test(x[1])||/급여구분\s+(?:삭제|중지|급여정지)/.test(x[4]||""));
      const changed=prev && !closed(e) && !closed(prev) && prev[3]!=="" && prev[3]!=null && String(prev[3])!==String(e[3]);
      const prefix=closed(e)?"원문 기재 금액 ":(r[2]==="약제"?"공개 상한금액 ":"");
      article.append(node("p",prefix+(changed?amount(prev[3])+" → ":"")+price,changed?"compare":""));
    }
    if(prev && e[2]!==prev[2]) article.append(node("p","직전 명칭　"+prev[2],"compare"));
    if(e[4])article.append(node("p",String(e[4])));
    if(prev && prev[4] && e[4] && prev[4]!==e[4]){
      const d=node("details");d.append(node("summary","직전 기록과 상세 비교"),node("p","직전　"+prev[4]),node("p","이번　"+e[4]));article.append(d);
    }
    if(s){const div=node("div",undefined,"source");const title=[s[0],s[1]].filter(Boolean).join(" · ");const u=official(s[2]);div.append(u?link(title,u):node("span",title));
      if(u){const id=new URL(u).searchParams.get("brdBltNo"),category=r[2]==="검사"?"행위":r[2],files=attachments[category+"/"+id]?.[1];
        if(files?.length){const box=node("details");box.append(node("summary","이 게시물의 공식 첨부 "+files.length+"개"));
          box.ontoggle=()=>{if(!box.open||box.children.length>1)return;for(const [n,,address] of files){const href=official(address);if(href){const line=node("div");line.append(link(n,href));box.append(line);}}};div.append(box);}
      }article.append(div);}
    frag.append(article);
  }
  return frag;
}

let drgLinks;
function drgLinksFor(code){
  const path=meta.drg?.links;
  if(!path)return Promise.resolve(null);
  drgLinks??=binary(path).catch(()=>{drgLinks=undefined;return {};});
  return drgLinks.then(all=>all[code]||null);
}
function amountText(kind,value){
  const v=String(value??"").trim();
  if(!v)return "";
  if(/^\d+(\.\d+)?$/.test(v))return Number(v).toLocaleString("ko-KR")+"원";
  return v.split(/\s+·\s+/).slice(0,3).map(t=>t.replace(/(\d+(?:\.\d+)?)(원|점)/g,(_,n,u)=>Number(n).toLocaleString("ko-KR",{maximumFractionDigits:2})+u)).join(" · ");
}
// 코드 하나의 현재 상태를 한눈에: 상태 · 현재 명칭 · 현재 금액 · 근거 게시물 · 예정 변경 · DRG 연결
async function statusCard(r,events,sources){
  const today=koreaDay(), st=codeStatus(events.map(e=>[e[0],e[1]]),today);
  const past=events.filter(e=>e[0]<=today && !/예정/.test(e[1]) && e[1]!=="현행 목록 제외 확인");
  const named=[...past].reverse().find(e=>e[2]);
  const priced=[...past].reverse().find(e=>e[3]!==""&&e[3]!=null&&scheduleLabel(e[1])!=="end");
  const card=node("section",undefined,"status-card state-"+st.state);
  const top=node("div",undefined,"status-top");
  top.append(node("span",STATUS_TEXT[st.state],"state-badge state-"+st.state));
  const when={listed:"마지막 기록 "+st.since,ended:st.since+" 삭제·중지",absent:"최신 전체 목록 기준 · 실제 삭제일은 원문 확인",none:"아직 시행 전"}[st.state];
  if(when)top.append(node("small",when));
  card.append(top);
  const dl=node("dl",undefined,"status-grid");
  const item=(k,v)=>{if(!v)return;const d=node("div");d.append(node("dt",k),node("dd",v));dl.append(d);};
  item("최근 명칭",named?.[2]);
  item(r[2]==="약제"||r[2]==="치료재료"?"상한금액":"금액·점수",priced?amountText(r[2],priced[3])+" ("+priced[0]+")":"");
  item("처음 확인",st.first);
  if(st.planned)item("시행 예정",st.planned[0]+" · "+unifiedLabel(st.planned[1])+(st.planned[1]!==unifiedLabel(st.planned[1])?" ("+st.planned[1]+")":""));
  card.append(dl);
  const basis=[...events].reverse().find(e=>e[0]<=today);
  const src=basis&&sources[basis[5]], url=official(src?.[2]);
  if(url){const p=node("p",undefined,"status-source");p.append("근거 ",link([src[0],src[1]].filter(Boolean).join(" · "),url));card.append(p);}
  if(r[2]!=="약제" && r[3]!=="drg"){
    const links=await drgLinksFor(r[0]).catch(()=>null);
    if(links?.length){
      const p=node("p",undefined,"status-drg");
      p.append(node("strong","포괄수가(DRG) "),links.map(([kind,start,seen,end])=>kind+" "+start+"부터"+(end?" "+end+" 종료":seen>start?" (최근 기록 "+seen+")":"")).join(" · "));
      card.append(p);
    }
  }
  return card;
}
async function openHistory(r){
  const token=++openToken;current=r;$("itemCode").textContent=r[2]+"　"+r[0];$("itemName").textContent=r[1];
  $("hstatus").textContent="이력 불러오는 중";$("timeline").replaceChildren();$("share").textContent="이력 링크 복사";
  $("history").classList.add("drug-dialog");
  if(!$("history").open)$("history").showModal();
  $("history").scrollTop=0;
  const g=meta[r[3]];
  try {
    const {events,sources}=await historyRecords(r);
    if(token!==openToken)return;
    const q=takeQuery();
    const isDrug=g.key==="drug";
    const card=await statusCard(r,events,sources);
    if(token!==openToken)return;
    $("timeline").replaceChildren(card,renderCodeHistory(events,r,sources,q));
    $("hstatus").textContent=r[2]+" 이력 · 원자료 기록 "+fmt(events.length)+"건";
    const raw=node("details",undefined,"drug-originals");
    raw.append(node("summary",isDrug?"원자료 기록·제품 정보·첨부파일 보기":"원자료 기록·분류 정보·첨부파일 보기"));
    const contents=node("div");raw.append(contents);
    let loading=false;
    raw.ontoggle=async()=>{
      if(!raw.open || loading)return;
      loading=true;contents.textContent="원자료 불러오는 중";
      try{
        const frag=await originalRecords(r,events,sources,q,isDrug);
        if(token===openToken)contents.replaceChildren(frag);
      }catch(error){loading=false;contents.textContent=error.message;}
    };
    $("timeline").append(raw);
  }catch(e){if(token===openToken)$("hstatus").textContent=e.message;}
}
async function copyLink(){
  if(!current)return;
  const url=new URL(location.href);url.search="";url.hash="";url.searchParams.set("q",current[0]);url.searchParams.set("kind",current[2]);url.searchParams.set("code",current[0]);
  try{await navigator.clipboard.writeText(url.href);$("share").textContent="링크를 복사했습니다";}catch{prompt("이력 링크",url.href);}
}
let boardLoaded=false;
async function showBoard(){
  if(boardLoaded||!$("board").open)return;boardLoaded=true;
  const root=$("boardData");root.textContent="게시물 목록을 불러오는 중입니다.";
  try{
    const [rows,attachmentIndex]=await Promise.all([binary(coverage.board),allAttachments()]);
    const sel=node("select"),year=node("select"),st=node("select"),inp=node("input"),summary=node("p"),list=node("div"),more=button("더 보기",()=>render(limit+40));
    inp.type="search";inp.placeholder="게시물 제목, 고시번호, 첨부파일명";inp.setAttribute("aria-label","게시물 검색");sel.setAttribute("aria-label","게시물 분류");st.setAttribute("aria-label","첨부 및 원본 상태");
    ["전체 분류","약제","행위","치료재료","포괄수가(DRG)"].forEach((t,i)=>sel.add(new Option(t,i?t:"")));
    year.setAttribute("aria-label","게시 연도");year.add(new Option("게시 연도 전체",""));
    [...new Set(rows.map(r=>r.posted.slice(0,4)).filter(Boolean))].sort().reverse().forEach(y=>year.add(new Option(y+"년",y)));
    ["첨부 및 원본 전체","보유 파일 연결됨","보유 파일 미연결","공식 첨부 링크 있음","보유 파일 미연결 · 공식 첨부 있음","공식 첨부 링크 미수록"].forEach((t,i)=>st.add(new Option(t,String(i))));
    const entry=r=>attachmentIndex[r.category+"/"+r.id];
    const files=r=>entry(r)?.[1]||[];
    const status=r=>files(r).length?"공식 첨부 링크 있음":entry(r)?.[0]==="첨부 미표시"?"원문에 첨부 미표시":"공식 첨부 확인 필요";
    const accepts=(row,filter)=>{
      const local=!!row.localFiles.length,linked=!!files(row).length;
      return [true,local,!local,linked,!local&&linked,!linked][Number(filter)];
    };
    let limit=40,visible=[];
    const download=button("현재 게시물 목록 CSV",()=>{
      const csv=v=>{let s=String(v??"");if(/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';};
      const heads=["분류","게시물 ID","제목","게시일","제목상 시행일","근거","연결된 파일","공식 원문","공식 첨부 링크","첨부 확인 상태","공식 첨부 수"];
      const tables=[heads,...visible.map(v=>[v.category,v.id,v.title,v.posted,v.effective,v.ground,v.localFiles.join(" | "),v.url,files(v).map(f=>f[2]).join(" | "),status(v),files(v).length])];
      const data=new Blob(["\uFEFF",tables.map(line=>line.map(csv).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
      const url=URL.createObjectURL(data),a=node("a");a.href=url;a.download="HIRA_notice_register.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
    function render(n){limit=n;const t=inp.value.toLowerCase().trim(),v=sel.value,filter=st.value;
      const hits=rows.filter(r=>(!v||r.category===v)&&(!year.value||r.posted.startsWith(year.value))&&(!t||[r.title,r.ground,r.id,...(r.localFiles||[]),...files(r).map(f=>f[0])].join(" ").toLowerCase().includes(t))&&
        accepts(r,filter));
      visible=hits;download.disabled=!hits.length;
      summary.textContent=fmt(hits.length)+"개 게시물 · 공식 첨부 링크 "+fmt(hits.reduce((n,r)=>n+files(r).length,0))+"개";
      list.replaceChildren();hits.slice(0,n).forEach(r=>{const div=node("div",undefined,"boardrow");const url=official(r.url);div.append(url?link(r.title,url):node("span",r.title));
        div.append(node("small",r.category+" · 게시 "+r.posted+(r.effective?" · 제목상 시행 "+r.effective:"")+" · "+(r.localFiles.length?"기수집 원본 "+r.localFiles.length+"개":"보유 파일 미연결")));
        const set=attachmentIndex[r.category+"/"+r.id];
        if(set?.[1]?.length){
          const det=node("details");det.append(node("summary","공식 첨부 "+set[1].length+"개"));
          for(const [name,,href] of set[1]){const url=official(href);if(url){const line=node("div");line.append(link(name,url));det.append(line);}}
          div.append(det);
        }else div.append(node("small",status(r)));
        list.append(div);});more.hidden=n>=hits.length;}
    sel.onchange=year.onchange=st.onchange=inp.oninput=()=>render(40);root.replaceChildren(sel,year,st,inp,download,summary,list,more);render(40);
  }catch(e){boardLoaded=false;root.textContent=e.message;}
}
const updateClock = new Intl.DateTimeFormat("sv-SE", {
  timeZone:"Asia/Seoul", year:"numeric", month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit", hourCycle:"h23"
});
const metricColumns = ["자료 분류","마지막 업데이트","최근 게시일","게시물 수","검토 파일 수"];

function postedLink(notice) {
  if (!notice) return node("span","확인 필요");
  const url = official(notice.url);
  return url ? link(notice.posted, url) : node("span", notice.posted);
}

async function showCoverageMetrics(groups) {
  const root = $("metrics"), table = node("table", undefined, "coverage-table");
  const caption = node("caption","분류별 급여코드 자료 수록 현황","sr");
  const head = table.createTHead().insertRow();
  for (const label of metricColumns) {
    const th = node("th", label);
    th.scope = "col";
    head.append(th);
  }
  table.prepend(caption);
  const body = table.createTBody();
  let report;
  try { report = await json("coverage-metrics.json"); } catch { /* Search can still use the published indexes. */ }
  for (const meta of groups) {
    const record = report?.board === coverage.board ? report.groups?.[meta.key] : null;
    const stats = record?.codes === meta.codes && record.events === meta.events ? record : null;
    const split = meta.key === "fee";
    for (const kind of split ? ["행위","검사"] : [labels[meta.key]]) {
      const row = body.insertRow(), th = node("th",kind);
      th.scope = "row";
      const specific = split ? stats?.kinds?.[kind] : null;
      const codes = split ? meta.kinds[kind] : meta.codes;
      const events = split ? specific?.events : meta.events;
      let totals = fmt(codes || 0) + "개 코드";
      if (Number.isInteger(events)) totals += " · " + fmt(events) + "건 이력";
      th.append(node("small",totals));
      row.append(th);
      const cells = metricColumns.slice(1).map(label => {
        const cell = row.insertCell();
        cell.dataset.label = label;
        return cell;
      });
      if (!stats) {
        for (const cell of cells) cell.textContent = "집계 대기";
        continue;
      }
      const stamp = node("time",updateClock.format(new Date(stats.updatedAt)));
      stamp.dateTime = stats.updatedAt;
      cells[0].append(stamp);
      cells[1].append(postedLink(stats.latest));
      cells[2].append(fmt(stats.posts) + "건");
      cells[3].append(fmt(stats.reviewed) + "개");
      if (specific) {
        const sub = node("small","코드 출처 ");
        sub.append(postedLink(specific.latest));
        cells[1].append(sub);
        cells[2].append(node("small","코드 출처 " + fmt(specific.posts) + "건"));
        cells[3].append(node("small","코드 출처 " + fmt(specific.files) + "개"));
      } else if (meta.key === "drug") {
        cells[3].append(node("small","원본 해시 대조 확인분"));
      }
    }
  }
  const guide = node("p","업데이트 시각은 한국시간이며, 최근 게시일은 수록된 심평원 게시물의 등록일입니다. 날짜를 누르면 원문이 열립니다.","metric-guide");
  const shared = node("p","행위와 검사는 수가 자료실을 공유합니다. 두 행의 게시일·게시물·검토 파일 첫 줄은 공통 집계입니다. ‘코드 출처’는 각 분류의 코드와 연결된 게시물 및 게시물 대장과 대조된 원본 파일만 셉니다.","metric-guide");
  root.replaceChildren(table,guide);
  if (groups.some(group => group.key === "fee")) root.append(shared);
}

let glanceData=null;
function tryExample(word,kind){$("q").value=word;const r=document.querySelector('[name=kind][value="'+kind+'"]');if(r)r.checked=true;fieldChoices();run();$("resultTitle").scrollIntoView({behavior:"smooth",block:"start"});}
function idle(){
  const box=node("div","","idle");
  if(glanceData){
    const cards=node("div","","glance");
    for(const g of glanceData){
      const c=button("",()=>{const r=document.querySelector('[name=kind][value="'+g.kind+'"]');if(r){r.checked=true;fieldChoices();}$("q").focus();},"gcard");
      c.append(node("span",g.label,"glabel"),node("b",fmt(g.main)),node("small",g.mainNote),...g.sub.split(" · ").filter(Boolean).map(t=>node("small",t)));
      cards.append(c);
    }
    box.append(node("h3","분류별 현황"),cards);
  }
  const feats=node("div","","feats");
  for(const [title,text,word,kind] of [
    ["정확 일치와 연관 결과를 나눠 보여 줍니다","입력한 코드·명칭과 똑같은 항목을 맨 위에, 이름이 비슷하거나 같은 분류인 항목은 아래에 따로 묶습니다.","12200","행위"],
    ["코드마다 현재 상태와 변경 이력을 한 번에","현재 수록·현행 목록에 없음·삭제·시행 예정을 배지로 표시하고, 누르면 최근 금액과 변경 이력이 열립니다.","645302132","약제"],
    ["기준일 검색과 엑셀 받기","‘기준일’에 날짜를 넣으면 그날 급여 목록에 있던 코드만 남습니다. 결과는 엑셀·CSV로 받을 수 있습니다.","카테터","치료재료"]]){
    const f=node("div","","feat");f.append(node("h4",title),node("p",text),button("예시 보기: "+word,()=>tryExample(word,kind),"textbtn"));feats.append(f);
  }
  box.append(node("h3","검색하면 이렇게 보입니다"),feats);
  $("items").replaceChildren(box);$("pager").replaceChildren();
}
async function loadGlance(meta){
  const metrics=await json("coverage-metrics.json").catch(()=>null),g=metrics?.groups||{};
  const latest=k=>g[k]?.latest?.posted?"최근 게시 "+g[k].latest.posted:"";
  const cur=k=>meta[k]?.current;
  glanceData=[
    {kind:"약제",label:"약제",main:cur("drug")?.count||meta.drug.codes,mainNote:cur("drug")?"현재 급여목록 ("+cur("drug").effective+" 기준)":"수록 코드",sub:"이력 코드 "+fmt(meta.drug.codes)+" · "+latest("drug")},
    {kind:"행위",label:"행위 · 검사",main:cur("fee")?.count||meta.fee.codes,mainNote:cur("fee")?"현행 전체판 ("+cur("fee").effective+" 시행)":"수록 코드",sub:"이력 코드 "+fmt(meta.fee.codes)+" · "+latest("fee")},
    {kind:"치료재료",label:"치료재료",main:cur("material")?.count||meta.material.codes,mainNote:cur("material")?"현행 목록 ("+cur("material").effective+" 시행)":"수록 코드",sub:"이력 코드 "+fmt(meta.material.codes)+" · "+latest("material")},
    {kind:"포괄수가(DRG)",label:"포괄수가(DRG)",main:meta.drg.codes,mainNote:"질병군·DRG 항목",sub:"별도보상 등 연결 코드 "+fmt(meta.drg.linkCodes||0)+" · "+latest("drg")}];
  if(!$("q").value.trim()&&!$("items").querySelector(".hit"))idle();
}
function updateBanner(latest){
  const groups=Object.values(latest.groups||{}),changes=groups.reduce((a,g)=>a+Object.values(g.counts||{}).reduce((x,y)=>x+y,0),0);
  const b=$("updBanner");b.replaceChildren(node("b","최근 변경"),node("span",+latest.date.slice(5,7)+"월 "+(+latest.date.slice(8,10))+"일 점검 · 새 게시물 "+fmt(latest.posts.length)+"건 · 코드 변경 "+(changes?fmt(changes)+"건":"없음")),node("small","매주 월요일 자동 업데이트 · 자세히 보기"));
  b.hidden=false;
}

const updateGroups={fee:"행위 · 검사",material:"치료재료",drug:"약제"};
async function showUpdates(){
  const list=await json("updates/index.json").catch(()=>null);
  if(!Array.isArray(list)||!list.length)return;
  const latest=await json(list[0].file);
  updateBanner(latest);
  $("updDate").textContent=latest.date+" 점검 · 매주 월요일 자동 확인";
  const body=$("updBody"),groups=Object.entries(latest.groups||{}).filter(([,g])=>Object.keys(g.counts||{}).length);
  const parts=[];
  if(!latest.posts.length&&!groups.length)parts.push(node("p","이번 점검에서는 새 게시물과 코드 변경이 없었습니다.","upd-none"));
  if(latest.posts.length){
    const box=node("div","","upd-posts");box.append(node("h3","새 게시물 "+fmt(latest.posts.length)+"건"));
    const ul=node("ul");
    for(const n of latest.posts){const li=node("li");li.append(node("span",n.category,"tag")," ",link(n.title,n.url),node("small"," 게시 "+n.posted+(n.effective?" · 시행 "+n.effective:"")));ul.append(li);}
    box.append(ul);parts.push(box);
  }
  for(const [key,g] of groups){
    const box=node("div","","upd-group"),total=Object.values(g.counts).reduce((a,b)=>a+b,0);
    box.append(node("h3",(updateGroups[key]||key)+" 코드 "+fmt(total)+"건"));
    const chips=node("p","","upd-chips");for(const [k,v] of Object.entries(g.counts))chips.append(node("span",k+" "+fmt(v),"badge"));box.append(chips);
    for(const [k,rows] of Object.entries(g.samples||{})){
      const d=node("details"),sum=node("summary",k+" ("+fmt(g.counts[k])+"건"+(g.counts[k]>rows.length?", 앞의 "+rows.length+"건 표시":"")+")");d.append(sum);
      const ul=node("ul","","upd-codes");
      for(const [code,name,label,amount,day] of rows){const li=node("li"),a=node("a",code,"mono");a.href="?q="+encodeURIComponent(code)+"&code="+encodeURIComponent(code);li.append(a," "+name+(amount?" · "+amount:"")+" · "+label+" "+day);ul.append(li);}
      d.append(ul);box.append(d);
    }
    parts.push(box);
  }
  if(list.length>1){
    const d=node("details","","upd-past");d.append(node("summary","지난 점검 기록"));
    const ul=node("ul");for(const i of list.slice(1,13)){const total=Object.values(i.changes||{}).reduce((a,b)=>a+b,0);ul.append(node("li",i.date+" · 새 게시물 "+fmt(i.posts)+"건 · 코드 변경 "+fmt(total)+"건"));}
    d.append(ul);parts.push(d);
  }
  body.replaceChildren(...parts);$("updates").hidden=false;
}

async function init(){
  const p=new URLSearchParams(location.search);
  for(const t of types){const label=node("label"),radio=node("input");radio.type="radio";radio.name="kind";radio.value=t==="전체"?"":t;radio.checked=radio.value===(types.includes(p.get("kind"))?p.get("kind"):"");label.append(radio,document.createTextNode(t));$("types").append(label);}
  fieldChoices(p.get("field")||"");
  $("types").addEventListener("change",()=>{fieldChoices($("field").value);if(worker)run();});
  $("field").addEventListener("change",()=>{if(worker&&$("q").value.trim())run();});
  $("form").addEventListener("reset",()=>setTimeout(()=>fieldChoices(),0));
  $("form").onsubmit=e=>{e.preventDefault();run();};$("end").oninput=$("start").oninput=()=>$("end").setCustomValidity("");
  $("clear").onclick=()=>{$("form").reset();document.querySelector("[name=kind]").checked=true;$("q").value=$("asof-date").value=$("start").value=$("end").value=$("event").value="";$("end").setCustomValidity("");if(worker)worker.postMessage({type:"cancel",id:++generation});updateUrl(takeQuery());idle();$("status").textContent="검색 대기";$("q").focus();};
  $("close").onclick=()=>$("history").close();$("history").onclose=()=>{openToken++;current=null;};$("share").onclick=copyLink;$("board").ontoggle=showBoard;
  for(const [word,kind] of [["rituximab","약제"],["골수","검사"],["Q2861","행위"],["카테터","치료재료"],["G08100","포괄수가(DRG)"]])$("examples").append(button(word,()=>{$("q").value=word;document.querySelector('[name=kind][value="'+kind+'"]').checked=true;fieldChoices();run();}));
  try{
    if(!window.Worker || !window.DecompressionStream)throw new Error("최신 Chrome, Edge, Safari 또는 Firefox에서 열어 주세요.");
    coverage=await json("coverage.json");const groups=await Promise.all(coverage.groups.map(k=>json(k+".json")));
    meta=Object.fromEntries(groups.map(g=>[g.key,g]));$("asof").textContent=coverage.asof+" 자료 점검";
    const kinds=new Set(groups.flatMap(g=>g.labels));
    showUpdates().catch(()=>{});loadGlance(meta).catch(()=>{});
    showCoverageMetrics(groups).catch(()=>{$("metrics").textContent="수록 현황을 표시할 수 없습니다.";});
    [["추가 · 재등재","@add"],["변경 · 정정","@change"],["제외 · 삭제 · 중지","@remove"],["원문에 명시된 예정","@planned"]].forEach(([label,id])=>$("event").add(new Option(label,id)));
    const details=node("optgroup");details.label="원자료 이력 구분";
    [...kinds].sort((a,b)=>a.localeCompare(b,"ko")).forEach(l=>details.append(new Option(l,l)));
    $("event").append(details);
    const ul=node("ul");coverage.notes.forEach(t=>ul.append(node("li",t)));$("notes").replaceChildren(ul);
    if(coverage.edition==="quick"){const progress=node("p");progress.append("현재 우선 공개판입니다. ",link("전체 기간 자료 수집 진행 상황","https://github.com/mopic59-bit/mopic59-bit.github.io/actions/workflows/hira-public-build.yml"));$("notes").prepend(progress);}
    worker=new Worker("search.js?v=code-history-3");worker.onmessage=({data:m})=>{if(m.id!==generation)return;
      if(m.type==="progress")$("status").textContent="검색 중 "+Math.round(m.completed/m.total*100)+"%";
      if(m.type==="results")renderResults(m);
      if(m.type==="file"){const url=URL.createObjectURL(m.blob),a=node("a");a.href=url;a.download="HIRA_코드검색_"+koreaDay()+"."+m.format;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
        for(const b of document.querySelectorAll("#pager .export")){b.disabled=false;b.textContent=b.dataset.label;}}
      if(m.type==="error"){$("status").textContent="검색 오류";hint(m.message+" 다시 검색해 주세요.");}};
    worker.onerror=()=>{hint("검색 프로그램을 시작할 수 없습니다. 페이지를 새로 고쳐 주세요.");$("status").textContent="검색 오류";};
    worker.postMessage({type:"init",meta});
    if($("board").open)showBoard();
    $("q").value=p.get("q")||p.get("code")||"";$("asof-date").value=p.get("on")||"";$("start").value=p.get("from")||"";$("end").value=p.get("to")||"";$("event").value=p.get("event")||"";autoOpen=p.get("code")||"";
    if([...p].length)run(false);else{$("status").textContent="검색 대기";idle();}
  }catch(e){$("status").textContent="자료 로드 오류";hint(e.message);}
}
init();
