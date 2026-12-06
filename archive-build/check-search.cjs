// Run the browser worker against its real, compressed data files.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const zlib = require("node:zlib");
const root = path.resolve(process.argv[2]);
const messages = [];
const env = vm.createContext({
  self: {}, Response, Blob, TextEncoder, DecompressionStream, atob,
  fetch: async (url) => new Response(await fs.promises.readFile(path.join(root, url))),
  postMessage: (message) => messages.push(message),
});
const load = (file) => vm.runInContext(fs.readFileSync(path.join(root, file), "utf8"), env, {filename:file});
env.importScripts = (...files) => files.forEach(load);
load("search.js");
const send = (data) => env.self.onmessage({data});
const metadata = (key) => JSON.parse(fs.readFileSync(path.join(root, "data", key + ".json")));
const groupKeys = metadata("coverage").groups;
const meta = Object.fromEntries(groupKeys.map(key => [key, metadata(key)]));
const read = (name) => JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(root, "data", name))));
async function run(){
  await send({type:"init",meta});
  let id=0;
  for(const [kind, field, text, code] of [
    ["약제","주성분코드","687801ATB","677200290"],
    ["약제","성분명","gilteritinib","677200290"],
    ["약제","업체명","셀트리온"],
    ["행위","수가코드","Q2861","Q2861"],
    ["검사","수가코드","C8031","C8031"],
    ["검사","영문명","Bone Marrow Aspiration"],
    ["검사","분류번호","나803"],
    ["치료재료","중분류코드","900195"],
    ["치료재료","중분류","카테터"],
    ["치료재료","품명","메프로서지컬밴드"],
    ["포괄수가(DRG)","","G08100","G08100"]
  ]){
    messages.length=0;
    await send({type:"search",id:++id,query:{kind,field,text,start:"",end:"",label:""}});
    const error=messages.find(m=>m.type==="error");
    if(error)throw Error(error.message);
    const result=messages.find(m=>m.type==="results");
    assert.ok(result?.total>0,kind+" "+field+" "+text);
    const row=code?result.rows.find(r=>r[0]===code):result.rows[0];
    assert.ok(row,code);
    assert.equal(row[2],kind);
    const group=meta[row[3]], [key,events]=read(group.histories[row[4]])[row[5]];
    assert.equal(key,row[0]);
    assert.ok(events.length);
    if(field){
      assert.ok(row[9]?.[0],row[0]+" field edition");
      const s=read(group.sources)[row[9].at(-1)];
      assert.equal(new URL(s[2]).hostname,"www.hira.or.kr");
    }
    if(text==="gilteritinib"){
      await send({type:"export",id});
      const csv=await messages.find(m=>m.type==="csv").blob.text();
      for(const term of ["687801ATB","gilteritinib","업체명","항목 판본일"])assert.ok(csv.includes(term),term);
    }
    console.log(kind, field, text, result.total, row[0]);
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
