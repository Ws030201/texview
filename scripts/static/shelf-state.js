import {T} from "./language.js";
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
// Availability, source freshness and the reader's local progress are distinct.
export function readingLabel(doc,{resume=false,compact=false}={}){
  if(!doc?.pdf)return "";
  if(doc.status==="stale")return T("查看现有 PDF");
  if(updated(doc))return T("阅读新版");
  const page=pageFor(doc);
  if(page>1)return (compact?T("续读第 "):T("继续读第 "))+page+T(" 页");
  if(resume)return T("继续阅读");
  return doc.main?T("阅读文稿"):T("打开 PDF");
}

export function comparisonIds(selected,visible){
  const ids=selected.size?[...selected]:visible.map(d=>d.id);
  return ids.length===2&&ids[0]!==ids[1]?ids:[];
}
function groupStatus(group) {
  if (!group.available) return "unavailable";
  if (group.scanning || group.papers.some(p => p.status === "scanning")) return "scanning";
  if (!group.documents) return group.figures + group.notes + group.data ? "assets" : "empty";
  if (group.papers.length !== group.documents) return "scanning";
  if (group.documents === 1) return group.papers[0].status;
  if (!group.pdfs) return "missing";
  return group.papers.some(p => p.status !== "ready") ? "mixed" : "ready";
}

/** Preserve explicit publications ahead of PDF files discovered in the same directory. */
export function indexShelf(snapshot, byName) {
  const documentsById = new Map(snapshot.items.map(doc => [doc.id, doc]));
  const items = snapshot.projects.map(project => {
    const papers = project.ids.map(id => documentsById.get(id)).filter(Boolean);
    papers.sort((a, b) => Number(a.discovered) - Number(b.discovered) ||
      (b.updated || 0) - (a.updated || 0) || byName.compare(a.name, b.name));
    const freeImages = project.figures - papers.reduce((total, doc) => total + doc.figures, 0);
    const group = {...project, papers, freeImages};
    return {...group, status: groupStatus(group)};
  });
  return {items, documentsById};
}
