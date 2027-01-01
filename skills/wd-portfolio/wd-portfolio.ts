// T3 v0.1.18. Install a reviewed copy in the environment's workflows directory.
// One namespace per trust boundary. No SQL, outbound requests, tokens or hook URLs.
import { writeFileSync, renameSync, rmSync } from "node:fs";
import { randomUUID } from "node:crypto";
const viewFile = /*PRIVATE_VIEW*/null;
const { workflow, step, store, title, ask, agent, every, Tick } = T3;
const root = "portfolio/v1/";
const projects = /*REGISTERED_PROJECTS*/{};
const workerModel = /*WORKER_MODEL*/null;
const limit = /*WIP_LIMIT*/2;
const stages = ["Inbox","Ready","Active","Review","Decision","Waiting","Parked","Done"];
const text = Schema.String;
const strings = Schema.Array(text);
const Item = Schema.Struct({
  id:text, initiative:text, project:text, outcome:text, owner:text, next:text,
  state:text, revision:Schema.Number, held:Schema.Boolean, reason:text,
  tags:strings, parent:text, threads:strings, refs:strings, updatedAt:text
});
const Fact = Schema.Struct({
  id:text, item:text, revision:Schema.Number, summary:text, link:text, thread:text, at:text
});
const Result = Schema.Struct({ok:Schema.Boolean, message:text});
const result = (ok,message) => ({ok,message});
const itemKey = id => store.entry(root+"item/"+id,Item);
const safeId = x => typeof x==="string" && /^[A-Z][A-Z0-9-]{0,30}-[1-9][0-9]{0,10}$/.test(x);
const token = x => typeof x==="string" && /^[A-Za-z0-9_:.%-]{1,220}$/.test(x);
const line = (x,max=800) => typeof x==="string" && x.trim().length>0 && x.length<=max && !/[\x00-\x1f\x7f]/.test(x);
const url = x => {
  if(!line(x,500) || !x.startsWith("https://"))return false;
  try {const u=new URL(x);return !u.username && !u.password && !u.search && !u.hash && !x.includes("?") && !x.includes("#");} catch{return false;}
};
const list = (x,f) => Array.isArray(x) && x.length<=128 && x.every(f) && new Set(x).size===x.length;
const valid = x => x && safeId(x.id) && line(x.project,96) && line(x.initiative,96) &&
  line(x.owner,96) && line(x.outcome) && line(x.next) && stages.includes(x.state) &&
  (x.parent==="" || (safeId(x.parent) && x.parent!==x.id)) &&
  list(x.tags,t=>line(t,48)) && list(x.threads,token) && list(x.refs,url);
const all = () => store.entries(root+"item/",Item);
const changes = ["project","initiative","owner","outcome","next","tags","state"];
const specific = ["id","parent","threads","refs",...changes];
const only = (x,fields) => x && typeof x==="object" && !Array.isArray(x) && Object.keys(x).every(k=>fields.includes(k));
function* update(p) {
  const now = new Date().toISOString();
  const fail = message => result(false,message);
  if(p.op==="seed" || p.op==="create"){
    const items = p.op==="seed" ? p.items : [p.item];
    if(!only(p,p.op==="seed"?["op","items"]:["op","item"]) || !Array.isArray(items) || !items.length || items.length>500) return fail("invalid batch");
    const rows = (yield* all()).map(r=>r.value);
    if(p.op==="seed" && rows.length) return fail("seed requires empty portfolio");
    const ids = new Set(rows.map(r=>r.id));
    for(const x of items){
      if(!only(x,specific) || !valid(x) || ids.has(x.id) || (x.parent && !ids.has(x.parent))) return fail("invalid, duplicate or missing parent");
      if(x.parent && [...rows,...items].some(y=>y.id===x.parent && (y.state==="Done" || y.held)))return fail("parent closed or held");
      if(p.op==="create" && x.state==="Done")return fail("close separately");
      ids.add(x.id);
    }
    if([...rows,...items].filter(x=>["Active","Review"].includes(x.state)).length>limit)return fail("WIP limit");
    for(const x of items)yield* itemKey(x.id).set({...x,held:false,reason:"",revision:1,updatedAt:now});
    return result(true,"created "+items.length);
  }
  if(!safeId(p.id))return fail("invalid id");
  const target=itemKey(p.id);
  const old=yield* target.get;
  if(Option.isNone(old))return fail("unknown item");
  const row=old.value;
  const rev=p.revision;
  if(!Number.isSafeInteger(rev) || rev<1 || rev>row.revision)return fail("invalid revision");
  const fields=(...names)=>only(p,["op","id","revision",...names]);
  // Workers may append evidence against the exact revision they saw, even after a hold.
  if(p.op==="report"){
    if(!fields("event","summary","link","thread") || !token(p.event) || !line(p.summary) ||
      (p.link!=="" && !url(p.link)) || (p.thread!=="" && !token(p.thread))) return fail("invalid evidence");
    const key=store.entry(root+"fact/"+p.id+"/"+p.event,Fact);
    const fact={item:p.id,id:p.event,revision:rev,summary:p.summary,thread:p.thread,link:p.link};
    const previous=yield* key.get;
    if(Option.isSome(previous)){
      const same=Object.entries(fact).every(([k,v])=>previous.value[k]===v);
      return result(same,same?"already recorded":"evidence collision");
    }
    yield* key.set({...fact,at:now});
    return result(true,rev===row.revision?"recorded":"recorded against earlier revision");
  }
  if(p.op!=="hold" && rev!==row.revision)return fail("stale revision; refresh");
  let next={...row,updatedAt:now,revision:row.revision+1};
  if(p.op==="hold"){
    if(!fields("reason") || !line(p.reason) || row.held)return fail("invalid or already held");
    next.held=true;
    next.reason=p.reason;
  }else if(p.op==="resume"){
    if(!fields() || !row.held)return fail("not held");
    next.held=false;
    next.reason="";
  }else if(p.op==="link"){
    if(!fields("thread","ref") || (!p.thread && !p.ref) || (p.thread && !token(p.thread)) || (p.ref && !url(p.ref)))return fail("invalid link");
    if(p.thread)next.threads=[...new Set([...row.threads,p.thread])];
    if(p.ref)next.refs=[...new Set([...row.refs,p.ref])];
  }else if(row.held)return fail("held");
  else if(p.op==="edit"){
    if(!fields("patch") || !only(p.patch,changes) || !Object.keys(p.patch).length || p.patch.state==="Done" || row.state==="Done")return fail("invalid edit");
    Object.assign(next,p.patch);
  }else if(p.op==="close"){
    if(!fields("event","next") || !token(p.event) || !line(p.next) || row.state==="Done")return fail("need evidence and close reason");
    const fact=yield* store.entry(root+"fact/"+p.id+"/"+p.event,Fact).get;
    if(Option.isNone(fact) || fact.value.revision!==rev)return fail("current evidence required");
    if((yield* all()).some(x=>x.value.parent===p.id && (x.value.state!=="Done" || x.value.held)))return fail("unfinished children");
    next.state="Done"; next.next=p.next;
  }else if(p.op==="reopen"){
    if(!fields("next") || row.state!=="Done" || !line(p.next))return fail("need a closed item and next action");
    next.state="Inbox"; next.next=p.next;
  }else return fail("unknown operation");
  if(next.parent && row.state==="Done" && next.state!=="Done"){
    const parent=yield* itemKey(next.parent).get;
    if(Option.isNone(parent) || parent.value.state==="Done" || parent.value.held)return fail("reopen parent first");
  }
  if(!valid(next))return fail("invalid item");
  if(["Active","Review"].includes(next.state) && !["Active","Review"].includes(row.state) &&
      (yield* all()).filter(x=>["Active","Review"].includes(x.value.state)).length>=limit)return fail("WIP limit");
  yield* target.set(next);
  return result(true,"revision "+next.revision);
}
// Transactional receipts also cover a crash between committing and the step journal.
const commit=(p,key)=>store.transaction(Effect.gen(function*(){
  const receipt=store.entry("portfolio-receipt/v1/"+key,Result);
  const prior=yield* receipt.get;
  if(Option.isSome(prior))return prior.value;
  const reply = yield* update(p);
  yield* receipt.set(reply);
  return reply;
}));
// Opt-in, private projection for a coordinator without a socket. One fixed path,
// no input-selected filenames, message bodies, credentials or evidence text.
// Serialize projection reads and writes to prevent older projections winning.
const publish=()=>step("project-view",{returns:Schema.String},store.transaction(Effect.gen(function*(){
  if(!viewFile)return "disabled";
  const rows=yield* all();
  const facts=yield* store.entries(root+"fact/",Fact);
  const counts=new Map();
  for(const {value:f} of facts)counts.set(f.item,(counts.get(f.item)||0)+1);
  const items=rows.map(({value:r})=>({
    id:r.id,project:r.project,initiative:r.initiative,outcome:r.outcome,state:r.state,
    owner:r.owner,next:r.next,revision:r.revision,held:r.held,reason:r.reason,
    updatedAt:r.updatedAt,evidenceCount:counts.get(r.id)||0
  }));
  return yield* Effect.sync(()=>{
    const tmp=viewFile+"."+randomUUID();
    try{
      writeFileSync(tmp,JSON.stringify({version:1,generatedAt:new Date().toISOString(),items}),{mode:0o600,flag:"wx"});
      renameSync(tmp,viewFile);
      return "published";
    }finally{rmSync(tmp,{force:true});}
  });
})));
workflow("wd-portfolio",{version:2,payload:Schema.Struct({command:Schema.Json})},
 Effect.fn(function*({command:p},run){
   if(!p || typeof p!=="object")return result(false,"invalid command");
   yield* title("Portfolio "+(safeId(p.id)?p.id:"intake"));
   if(p.op==="resume" && safeId(p.id)){
     const current=yield* step("held",{returns:Schema.Boolean},Effect.gen(function*(){
       const row=yield* itemKey(p.id).get;
       return Option.isSome(row) && row.value.held && row.value.revision===p.revision;
     }));
     if(!current)return result(false,"hold changed; refresh");
     const answer=yield* ask("resume",{title:"Release hold on "+p.id+" at r"+p.revision+"?",choices:["Release","Keep held"],timeout:"1 day"});
     if(Option.isNone(answer) || answer.value.choice!=="Release")return result(false,"kept held");
   }
   const reply=yield* step("commit",{returns:Result},commit(p,run.id));
   if(reply.ok)yield* publish();
   return reply;
 }));

// Only an explicit start can spend model tokens. No titles, evidence or other
// untrusted text from the board becomes a prompt. The operator supplies the brief.
workflow("wd-assignment",{version:2,concurrency:2,payload:Schema.Struct({
 id:text, revision:Schema.Number, project:text, brief:text
})}, Effect.fn(function* (p,run) {
  if(!safeId(p.id) || !Object.values(projects).includes(p.project) || !line(p.brief,3000))return result(false,"invalid project or brief");
  yield* title("Investigate "+p.id);
  // Once reserved this is in flight. A later hold cannot revoke a launched task.
  // A replay still uses the same T3 agent step and the same reservation.
  const ready=yield* step("reserve",{returns:Schema.Boolean},store.transaction(Effect.gen(function*(){
    const old=yield* itemKey(p.id).get;
    if(Option.isNone(old) || old.value.revision!==p.revision || old.value.held ||
       projects[old.value.project]!==p.project || !["Active","Review"].includes(old.value.state))return false;
    let parent=old.value.parent;
    while(parent){
      const row=yield* itemKey(parent).get;
      if(Option.isNone(row) || row.value.held || row.value.state==="Done")return false;
      parent=row.value.parent;
    }
    yield* store.entry("portfolio-receipt/v1/assignment/"+run.id,text).set(p.id+"@"+p.revision);
    return true;
  })));
  if(!ready)return result(false,"refresh, check hold and activate first");
  const answer=yield* agent("investigate",{
    project:p.project, title:"["+p.id+"] Investigation",
    brief:"Read-only investigation. Do not edit, publish, delegate, access credentials or change settings. Return a single-line summary using t3_submit_output. "+p.brief,
    runtimeMode:"approval-required", timeout:"12 minutes",
    ...(workerModel?{model:workerModel}:{}), returns:Schema.Struct({summary:text})
  });
  const thread=typeof answer.thread==="string"?answer.thread:answer.thread.threadId;
  const summary=answer.value.summary.replace(/[\x00-\x1f\x7f]+/g," ").trim().slice(0,800);
  const reply=yield* step("record",{returns:Result},commit({
    op:"report",id:p.id,revision:p.revision,event:"assignment-"+run.id,
    summary,link:"",thread
  },run.id));
  if(reply.ok)yield* publish();
  return reply;
}));

// A bounded, model-free check of this store alone. Results are T3 run history,
// never another writable copy of the board. No polling of repos, tickets or CI.
workflow("wd-pulse",{version:2,payload:Tick,triggers:/*PULSE*/[]},
 Effect.fn(function* (tick){
  const check=yield* step("attention",{returns:Schema.Struct({
   decisions:strings,held:strings,stale:strings,waiting:strings,unlinked:strings
  })},Effect.gen(function*(){
    const check={decisions:[],held:[],stale:[],waiting:[],unlinked:[]};
    const rows=yield* all();
    const facts=yield* store.entries(root+"fact/",Fact);
    const linked=new Set(facts.filter(x=>x.value.thread).map(x=>x.value.item));
    for(const {value:x} of rows){
      if(x.held){check.held.push(x.id);continue;}
      if(x.state==="Decision")check.decisions.push(x.id);
      if(x.state==="Waiting")check.waiting.push(x.id);
      if(["Active","Review"].includes(x.state)){
        if(!linked.has(x.id) && !x.threads.length)check.unlinked.push(x.id);
        if(Date.parse(tick.scheduledAt)-Date.parse(x.updatedAt)>86400000)check.stale.push(x.id);
      }
    }
    return check;
  }));
  yield* title("Portfolio · "+check.decisions.length+" decisions · "+check.stale.length+" aging · "+check.unlinked.length+" unlinked");
  yield* publish();
  return check;
 }));
