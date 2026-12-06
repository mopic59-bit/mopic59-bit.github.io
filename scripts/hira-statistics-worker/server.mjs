import assets from './assets.generated.mjs';
const provider='https://apis.data.go.kr/B551182/diseaseInfoService1/';
const searchOp='getDissNameCodeList1';
const statsOps=new Set(['getDissByGenderAgeStats1','getDissByHsptlzFrgnStats1','getDissByClassesStats1','getDissByAreaStats1']);
const storagePath='hira/config-key-v1';
const responseHeaders={'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Cache-Control':'no-store'};
const json=(obj,status=200)=>new Response(JSON.stringify(obj),{status,headers:{...responseHeaders,'Content-Type':'application/json; charset=utf-8'}});
const fail=(text,status)=>json({message:text},status);
function cleanKey(value){if(typeof value!=='string')return '';let key=value.trim();try{if(key.includes('%'))key=decodeURIComponent(key)}catch{return ''}return /^[A-Za-z0-9+/_=-]{8,256}$/.test(key)?key:''}
const encode=bytes=>btoa(String.fromCharCode(...new Uint8Array(bytes)));
const decode=text=>Uint8Array.from(atob(text),c=>c.charCodeAt(0));
async function cryptoKey(env){return crypto.subtle.importKey('raw',decode(env.CONFIG_WRAP_KEY),{name:'AES-GCM'},false,['encrypt','decrypt'])}
async function setKey(env,key){const iv=crypto.getRandomValues(new Uint8Array(12));const bytes=await crypto.subtle.encrypt({name:'AES-GCM',iv},await cryptoKey(env),new TextEncoder().encode(key));await env.CONFIG.put(storagePath,JSON.stringify({iv:encode(iv),ct:encode(bytes)}))}
async function readKey(env){if(env.HIRA_SERVICE_KEY)return cleanKey(env.HIRA_SERVICE_KEY);const object=await env.CONFIG?.get(storagePath);if(!object)return '';const {iv,ct}=await object.json();const bytes=await crypto.subtle.decrypt({name:'AES-GCM',iv:decode(iv)},await cryptoKey(env),decode(ct));return new TextDecoder().decode(bytes)}
async function configured(env){return Boolean(env.HIRA_SERVICE_KEY||await env.CONFIG?.head(storagePath))}
function ownerStatus(req,env){const email=req.headers.get('oai-authenticated-user-email');if(!email||!req.headers.get('oai-authenticated-user-id'))return 401;return env.SITE_OWNER_EMAIL&&email.trim().toLowerCase()===env.SITE_OWNER_EMAIL.trim().toLowerCase()?200:403}
function parameters(op,input){
  if(![searchOp,...statsOps].includes(op))return null;
  const allowed=op===searchOp?['searchText','diseaseType','sickType','medTp','pageNo','numOfRows']:['sickCd','year','sickType','medTp','pageNo','numOfRows'];
  if([...input.keys()].some(k=>!allowed.includes(k))||allowed.some(k=>input.getAll(k).length!==1))return null;
  const p=Object.fromEntries(input);if(!['1','2'].includes(p.sickType)||!['1','2'].includes(p.medTp)||!/^\d{1,4}$/.test(p.pageNo)||+p.pageNo<1||+p.pageNo>1000||!/^\d{1,3}$/.test(p.numOfRows)||+p.numOfRows<1||+p.numOfRows>100)return null;
  if(op===searchOp){if(!['SICK_CD','SICK_NM'].includes(p.diseaseType)||!p.searchText.trim()||p.searchText.length>80||/[\u0000-\u001F]/.test(p.searchText))return null;}
  else if(!/^[A-Z][0-9][A-Z0-9]{1,6}$/.test(p.sickCd)||!/^\d{4}$/.test(p.year)||+p.year<2000||+p.year>2100)return null;
  return new URLSearchParams(allowed.map(k=>[k,p[k]]));
}
async function lookup(op,p,key){
  const target=new URL(op,provider);target.search=new URLSearchParams([...p,['serviceKey',key]]).toString();
  let resp;try{resp=await fetch(target,{redirect:'error',signal:AbortSignal.timeout(14000),headers:{Accept:'application/xml'}})}catch{return {status:502,message:'심평원 서버에 연결할 수 없습니다.'}}
  if(!resp.ok)return {status:resp.status===429?429:502,message:resp.status===429?'심평원 호출 한도에 도달했습니다.':'심평원에서 요청을 처리하지 못했습니다.'};
  const body=await resp.text();if(body.length>1800000||!/^\s*<(?:\?xml|response\b|OpenAPI_ServiceResponse\b|serviceResponse\b)/i.test(body))return {status:502,message:'심평원 응답 형식을 확인할 수 없습니다.'};
  const code=body.match(/<(?:resultCode|returnReasonCode)>\s*([^<\s]+)/i)?.[1];
  if(!['0','00','0000'].includes(code)||!/<body\b/i.test(body))return {status:['20','30','31','32'].includes(code)?401:code==='22'?429:502,message:code==='22'?'심평원 호출 한도에 도달했습니다.':['20','30','31','32'].includes(code)?'심평원 인증키 또는 서비스 활용 승인을 확인하세요.':'심평원 응답 오류'+(/^\d{1,4}$/.test(code||'')?' '+code:'')};
  return {status:200,body:body.replaceAll(key,'').replaceAll(encodeURIComponent(key),'')};
}
const cacheHeaders={...responseHeaders,'Content-Type':'application/xml; charset=utf-8'};
export default {async fetch(req,env,ctx){try{
  const url=new URL(req.url),path=url.pathname;
  if(path==='/api/status'&&req.method==='GET')return json({configured:await configured(env)});
  if(path==='/api/manage'){
    const auth=ownerStatus(req,env);if(auth!==200)return fail('운영자 로그인이 필요합니다.',auth);
    if(req.method==='GET')return json({configured:await configured(env)});
    if(req.method!=='POST')return fail('지원하지 않는 요청입니다.',405);
    if(req.headers.get('Origin')!==url.origin||!req.headers.get('Content-Type')?.startsWith('application/json'))return fail('요청 출처를 확인할 수 없습니다.',403);
    const body=await req.text();if(body.length>800)return fail('입력값을 확인하세요.',400);
    let key;try{key=cleanKey(JSON.parse(body).key)}catch{}if(!key)return fail('올바른 인증키를 입력하세요.',400);
    const check=await lookup(searchOp,new URLSearchParams({searchText:'C91',diseaseType:'SICK_CD',sickType:'1',medTp:'1',pageNo:'1',numOfRows:'1'}),key);
    if(check.status!==200)return fail(check.message,check.status);if(!env.CONFIG||!env.CONFIG_WRAP_KEY)return fail('설정 저장소가 연결되지 않았습니다.',503);
    await setKey(env,key);return json({message:'심평원 연결을 확인하고 저장했습니다. 이제 모든 방문자가 인증키 없이 조회할 수 있습니다.'});
  }
  if(path.startsWith('/api/hira/')){
    if(req.method!=='GET')return fail('지원하지 않는 요청입니다.',405);
    const op=path.slice(10),p=parameters(op,url.searchParams);if(!p)return fail('조회 조건을 확인하세요.',400);
    const supplied=req.headers.get('X-Hira-Key');const key=supplied?cleanKey(supplied):await readKey(env);if(!key)return fail('공용 또는 개인 인증키를 연결한 후 조회하세요.',supplied?401:503);
    const cacheKey=new Request(url.origin+'/cached/v1/'+op+'?'+p.toString());
    const cache=typeof caches!=='undefined'&&!supplied?caches.default:null;
    if(cache){const hit=await cache.match(cacheKey);if(hit)return new Response(hit.body,{headers:cacheHeaders})}
    const result=await lookup(op,p,key);if(result.status!==200)return fail(result.message,result.status);
    if(cache&&ctx)ctx.waitUntil(cache.put(cacheKey,new Response(result.body,{headers:{'Content-Type':cacheHeaders['Content-Type'],'Cache-Control':'public, max-age=21600'}})).catch(()=>{}));
    return new Response(result.body,{headers:cacheHeaders});
  }
  if(!['HEAD','GET'].includes(req.method))return fail('지원하지 않는 요청입니다.',405);
  const file=assets[path];if(!file)return fail('페이지를 찾을 수 없습니다.',404);
  return new Response(req.method==='HEAD'?null:file[1],{headers:{...responseHeaders,'Content-Type':file[0],'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'self'"}});
}catch{return fail('서비스 연결에 실패했습니다. 잠시 후 다시 시도하세요.',503)}}};

