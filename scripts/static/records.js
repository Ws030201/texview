import {T} from "./language.js";
import {toast} from "./common.js";

// Only review metadata crosses this boundary. Keys use the server's stable,
// opaque document ID, scoped by the browser to the current origin.
let pending,warned=false;
const memory=new Map(),snapshots=new Map();
const empty=()=>({confirmed:null,marks:[],pairs:{}});
const clone=value=>JSON.parse(JSON.stringify(value));
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
let channel,notify=()=>{};
function announce(id){
  try{channel?.postMessage(id)}catch{}
}

// Merge only the entries changed in this tab. A bookmark, a page checkbox
// or an edit in one review must not undo work in another open paper link.
function patch(before,next,current){
  const result=new Map(Object.entries(current||{}));
  for(const k of Object.keys(before||{}))if(!Object.hasOwn(next||{},k))result.delete(k);
  for(const [k,v] of Object.entries(next||{}))if(!equal(before?.[k],v))result.set(k,v);
  return Object.fromEntries(result);
}
function listPatch(before,next,current,key){
  const map=values=>Object.fromEntries((values||[]).map(v=>[key(v),v]));
  return Object.values(patch(map(before),map(next),map(current)));
}
export function mergeReviews(before,next,current=empty()){
  if(equal(current,before))return next;
  const confirmed=equal(before.confirmed,next.confirmed)?current.confirmed:next.confirmed;
  const marks=listPatch(before.marks,next.marks,current.marks,String).sort((a,b)=>a-b);
  const pairs={...current.pairs};
  const diag=d=>JSON.stringify([d.kind,d.file,d.line,d.message]);
  const note=n=>n.uid||String(n.edited);
  for(const key of new Set([...Object.keys(before.pairs),...Object.keys(next.pairs)])){
    const a=before.pairs[key],b=next.pairs[key],c=current.pairs[key];
    if(equal(a,b))continue;
    const pages=patch(a?.pages,b?.pages,c?.pages);
    const diagnostics=listPatch(a?.diagnostics,b?.diagnostics,c?.diagnostics,diag);
    const annotations=listPatch(a?.annotations,b?.annotations,c?.annotations,note);
    if(Object.keys(pages).length||diagnostics.length||annotations.length)
      pairs[key]={...(b||c),pages,diagnostics,annotations};
    else delete pairs[key];
  }
  return {confirmed,marks,pairs};
}
function temporary(){
  if(warned)return;
  warned=true;
  toast(T("浏览器存储不可用，审阅记录仅在本次打开期间保留。"),null,null,11000);
}
function database(){
  if(!pending)pending=new Promise((resolve,reject)=>{
    const req=indexedDB.open("texview-review",1);
    req.onupgradeneeded=()=>req.result.createObjectStore("docs");
    req.onsuccess=()=>resolve(req.result);
    req.onerror=req.onblocked=()=>reject(req.error);
  });
  return pending;
}
async function transact(action,mode){
  const db=await database();
  return new Promise((resolve,reject)=>{
    const tx=db.transaction("docs",mode);
    const req=action(tx.objectStore("docs"));
    tx.oncomplete=()=>resolve(req.result);
    tx.onabort=tx.onerror=()=>reject(tx.error);
  });
}
export async function records(id){
  if(memory.has(id))return memory.get(id);
  let data;
  try{data=await transact(table=>table.get(id),"readonly")}catch{temporary()}
  if(memory.has(id))return memory.get(id);
  const state={...empty(),...data};
  memory.set(id,state);
  snapshots.set(id,clone(state));
  return state;
}
export async function save(id){
  if(!id||!memory.has(id))return;
  const before=snapshots.get(id),next=clone(memory.get(id));
  snapshots.set(id,next);
  try{
    let merged;
    // One read/write transaction serializes concurrent saves across tabs.
    await transact(table=>{
      const req=table.get(id);
      req.onsuccess=()=>{
        merged=mergeReviews(before,next,req.result);
        table.put(merged,id);
      };
      return req;
    },"readwrite");
    announce(id);
    if(!equal(merged,next))notify(id);
  }catch{temporary()}
}
export async function erase(id){
  memory.delete(id);snapshots.delete(id);
  try{
    await transact(table=>table.delete(id),"readwrite");
    announce(id);return true;
  }catch{temporary();return false}
}

// Broadcast the opaque key only. Re-read the same-origin database after an
// open editor closes, so the text and the version being reviewed stay put.
export function watchRecords(current,dialog,refresh){
  let queued=false;
  notify=async id=>{
    if(!id||id!==current()||!memory.has(id)||warned)return;
    const prior=snapshots.get(id);
    if(dialog.open||document.hidden){queued=true;return}
    queued=false;
    try{
      const remote=await transact(table=>table.get(id),"readonly")||empty();
      if(current()!==id||snapshots.get(id)!==prior||equal(prior,remote))return;
      if(dialog.open||document.hidden){queued=true;return}
      snapshots.set(id,clone(remote));
      Object.assign(memory.get(id),remote);
      refresh(!equal(prior.confirmed,remote.confirmed));
    }catch{temporary()}
  };
  try{
    channel=new BroadcastChannel("texview-review");
    channel.onmessage=e=>notify(e.data);
  }catch{}
  dialog.addEventListener("close",()=>{if(queued)notify(current())});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)notify(current())});
  window.addEventListener("focus",()=>{if(queued||!channel)notify(current())});
  return notify;
}
export const ref=item=>item?{id:item.id||"",v:item.v||"",t:item.t||0}:null;
export const revision=item=>item?.id||item?.v||"";
export const keyOf=(left,right)=>JSON.stringify([revision(left),revision(right)]);
export function pairRecord(data,left,right){
  const key=keyOf(left,right);
  return data.pairs[key]||{left:ref(left),right:ref(right),pages:{},diagnostics:[],annotations:[]};
}
export function savePair(id,pair){
  const data=memory.get(id);
  if(!data||!pair?.right)return;
  const key=keyOf(pair.left,pair.right);
  pair.edited=Date.now();
  if(Object.keys(pair.pages).length||pair.diagnostics.length||pair.annotations?.length)data.pairs[key]=pair;
  else delete data.pairs[key];
  return save(id);
}
