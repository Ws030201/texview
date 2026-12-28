import {T} from "./language.js";
import {$,button,el,label} from "./common.js";
import {records,pairRecord,watchRecords} from "./records.js";
import {editComment,figureContext,selected} from "./annotations.js";
import {noteRows,justOne,markdown,copyText} from "./feedback.js";
import {highlight} from "./marks.js";

// A linked figure uses the very same document key and PDF revision as the reader.
// Standalone project files have a separate key; never guess which paper they belong to.
export function figureNotes(){
  const dialog=$("modal"),host=$("assetPreview");
  $("modalClose").onclick=()=>dialog.close();
  let current=null;
  const app={
    modal(title,...parts){
      dialog.removeAttribute("data-view");
      $("modalTitle").textContent=title;$("modalBody").replaceChildren(...parts);
      if(!dialog.open)dialog.showModal();
    },
    copied(value){
      const text=$("commentCopied");
      if(text)text.textContent=value;
    }
  };
  const sync=watchRecords(()=>current?.id,dialog,()=>current?.draw());
  dialog.addEventListener("close",()=>{
    if(!dialog.open)$("modalBody").replaceChildren();
  });
  function clear(){
    current=null;
    $("assetReview")?.remove();
  }
  async function attach(group,f,paper,art,signal){
    const linked=!!(paper?.docId&&paper.v);
    const id=linked?paper.docId:"asset:"+group.id+":"+f.id;
    const right=linked?{v:paper.v,t:paper.updated}:{v:f.v,t:f.mtime};
    const context=figureContext(f);
    const title=(paper?.name||group.name||group.title||f.path)+" / "+(linked?(paper.main||paper.pdf):f.path);
    const data=await records(id);
    if(signal.aborted)return;
    const tools=el("div","asset-review");tools.id="assetReview";
    const filter={};
    const write=button(T("写意见"),()=>edit(pairRecord(data,null,right)),"asset-comment","note");
    const list=button("",showList,"asset-comments","list");
    tools.append(write,list);
    $("assetInfo").append(tools);
    function entries(){
      // Keep earlier comments accessible on a replaced image, without projecting
      // their coordinates on the new pixels or including them in a new export.
      return Object.values(data.pairs).flatMap(record=>(record.annotations||[])
        .filter(note=>note.target===f.id).map(note=>({record,note})))
        .sort((a,b)=>b.note.edited-a.note.edited);
    }
    function matches(record,note){
      return record.right.v===right.v&&(!note.assetVersion||note.assetVersion===f.v);
    }
    function draw(){
      if(signal.aborted)return;
      const count=entries().length;
      list.hidden=!count;
      list.replaceChildren(document.createTextNode(T("意见")+" "+count));
      label(list,T("查看所有意见")+" · "+count);
      if(dialog.open&&dialog.dataset.view==="asset-notes")showList();
    }
    function edit(record,existing=null){
      const same=!existing||matches(record,existing);
      editComment({app,id,record,context:existing||context,existing,
        preview:same?()=>({node:copyMedia(art)}):null,
        onChange:(saved,continuing)=>{
          draw();
          if(continuing)return;
          if(!signal.aborted&&same&&saved?.region)highlight($("assetBody"),saved.region,art);
          if(!signal.aborted&&saved)list.focus({preventScroll:true});
        }});
    }
    function showList(){
      const notes=entries(),active=notes.filter(({record,note})=>matches(record,note));
      const old=notes.filter(({record,note})=>!matches(record,note));
      const status=el("small");status.id="commentCopied";status.role="status";
      const copy=record=>copyText(app,markdown(title,record,false),T("已复制 Markdown 审阅清单"));
      const actions=el("div","note-controls");
      const chosen=active.filter(x=>selected(x.note)).map(x=>x.note);
      const batch=button(T("复制清单")+" · "+chosen.length,()=>copy({...pairRecord(data,null,right),annotations:chosen}),"primary","copy");
      batch.disabled=!chosen.length;
      actions.append(status,batch);
      const parts=[actions];
      if(active.length)parts.push(noteRows({notes:active,id,filter,refresh:draw,edit,
        open:(record,note)=>{dialog.close();highlight($("assetBody"),note.region,art)},
        copyOne:(record,note)=>copy(justOne(record,note))}));
      if(old.length){
        parts.push(el("p","hint",T("以前版本的意见，仅供回看，不计入本次清单。")));
        for(const {record,note} of old)parts.push(button(note.note,()=>edit(record,note),"past-asset-note","history"));
      }
      app.modal(context.figure,...parts);dialog.dataset.view="asset-notes";
    }
    current={id,draw};
    signal.addEventListener("abort",()=>{
      if(dialog.open&&dialog.dataset.view==="remark")$("remarkUpdates").hidden=false;
      if(dialog.open&&dialog.dataset.view==="asset-notes")dialog.close();
      clear();
    },{once:true});
    draw();sync(id);
  }
  return {attach};
}

// Keep the project gallery in place behind its editor. The copy only exists
// while the modal is open, and never enters review records or the clipboard.
function copyMedia(art){
  const node=el("canvas");
  const w=art.naturalWidth||art.width,h=art.naturalHeight||art.height;
  const scale=Math.min(1,3000/Math.max(w,h),Math.sqrt(5200000/(w*h)));
  node.width=Math.max(1,w*scale);node.height=Math.max(1,h*scale);
  node.getContext("2d").drawImage(art,0,0,node.width,node.height);
  return node;
}
