// Only opaque IDs and reading progress belong here. No documents or access tokens.
import {store,qs,clamp} from "./common.js";

export function recent(){
  const list=store("recentPapers");
  return Array.isArray(list)?list.slice(0,30):[];
}

export function rememberPDF(id,docId,v,pages){
  if(!id||!docId||!v||!pages)return;
  const record=store("viewed:"+docId);
  if(record?.v!==v||record.pages!==pages)store("viewed:"+docId,{v,pages});
  const history=recent();
  if(history[0]!==id)store("recentPapers",[id,...history.filter(k=>k!==id)].slice(0,30));
}

export function updated(doc){
  const last=doc?.docId&&store("viewed:"+doc.docId);
  return !!(doc?.pdf&&doc.v&&last?.v&&doc.v!==last.v);
}

export function pageFor(doc){
  if(!doc?.docId)return 0;
  const value=store("read:"+doc.docId)?.page;
  return Number.isInteger(value)&&value>0&&value<=20000?value:0;
}

export function recentPaper(papers,ids=recent()){
  const ready=new Map(papers.filter(d=>d.pdf).map(d=>[d.id,d]));
  for(const id of ids)if(ready.has(id))return ready.get(id);
}

// Construct share targets from known fields, never the current URL or its query.
export function paperPath(id,anchor){
  const path="/?"+qs({p:id});
  if(!anchor)return path;
  const offset=Math.round(clamp(anchor.ratio||0,0,1)*1000);
  return path+"#"+qs({page:anchor.page,...(offset?{offset}:{}),
    ...(anchor.zoom==="column"?{column:anchor.column?"right":"left"}:{})});
}

export function matchesTerms(q,...fields){
  if(!q)return true;
  const text=fields.filter(Boolean).join(" ").normalize("NFKC").toLocaleLowerCase();
  return q.toLocaleLowerCase().normalize("NFKC").trim().split(/\s+/).every(word=>text.includes(word));
}
// A translation and its original often both use the filename "main.pdf".
export function paperOptions(papers){
  const seen=new Set(),ambiguous=new Set();
  for(const d of papers){
    if(seen.has(d.name))ambiguous.add(d.name);
    seen.add(d.name);
  }
  return papers.map(d=>({id:d.id,title:ambiguous.has(d.name)?d.name+" · "+d.prefix+(d.pdf||d.file):d.name}));
}
