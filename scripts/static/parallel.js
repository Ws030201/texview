import {T} from "./language.js";
// Two different publications, independent of the revision/diff workbench.
// Reuse the PDF reader's range loader, text selection and virtualized canvases.
import {$,button,clamp,el,fileUrl,icon,label,store,toast} from "./common.js";
import {paperOptions,paperPath} from "./shelf-state.js";

const maximum=node=>Math.max(0,node.scrollHeight-node.clientHeight);
const progress=node=>node.scrollTop/Math.max(1,maximum(node));
const narrowWidth="(max-width: 760px)";

export function parallelReading(){
  const dialog=$("parallel"),stage=$("pairBooks"),mobile=matchMedia(narrowWidth);
  const tabs=$("pairSwitch"),zoom=$("pairZoom"),lock=$("pairLock"),message=$("pairMessage");
  let group=null,panes=[],linked=true,delta=0,active=0,session=0,loading=false;
  const loaded=()=>panes.length===2&&panes.every(p=>p.ready);
  function select(i){
    active=i;
    if(panes[i]?.ready&&zoom.value!==panes[i].book.zoom)showZoom(panes[i].book.zoom);
    for(const [index,p] of panes.entries()){
      p.root.inert=mobile.matches&&index!==i;
      p.root.classList.toggle("current",index===i);
      p.tab.setAttribute("aria-pressed",String(index===i));
    }
  }
  function distance(){
    return progress(panes[1].node)-progress(panes[0].node);
  }
  function follow(i){
    if(!linked||loading||!loaded())return;
    const other=panes[1-i],from=panes[i];
    const ratio=progress(from.node)+(i?-delta:delta);
    other.node.scrollTop=clamp(ratio,0,1)*maximum(other.node);
    // Guard the destination's native scroll event, including fractional rounding.
    other.ignore=other.node.scrollTop;
  }
  function showZoom(value){
    if(!Array.from(zoom.options).some(o=>o.value===value)){
      zoom.querySelector("[data-extra]")?.remove();
      const option=new Option(Math.round(Number(value)*100)+"%",value);
      option.dataset.extra="";zoom.append(option);
    }
    zoom.value=value;
  }
  function setZoom(value){
    if(!loaded())return;
    showZoom(String(value));
    for(const p of panes){p.book.setZoom(value);p.ignore=p.node.scrollTop}
    if(linked)delta=distance();
  }
  function scale(direction){
    if(!loaded())return;
    const values=[.25,.33,.5,.67,.75,.9,1,1.1,1.25,1.5,1.75,2,2.5,3,4];
    const now=panes[active].book.scale*.75;
    setZoom(direction>0?values.find(v=>v>now+.005)||4:values.reverse().find(v=>v<now-.005)||.25);
  }
  function syncControls(){
    for(const control of [zoom,$("pairSmaller"),$("pairLarger"),$("pairSwap"),lock])
      control.disabled=!loaded()||loading;
    lock.setAttribute("aria-pressed",String(linked));
    lock.replaceChildren(icon("link"),el("span","",linked?T("已同步"):T("独立滚动")));
    lock.setAttribute("aria-label",linked?T("已同步滚动，点击改为独立滚动"):T("独立滚动，点击开启同步"));
    for(const p of panes){
      p.select.disabled=loading;
      for(const opt of p.select.options)opt.disabled=opt.value===panes[1-p.i]?.doc?.id;
    }
  }
  function create(Reader,i){
    const letter=i?"B":"A",root=el("section","readingPane"),bar=el("div","sideBar");
    const selectDoc=el("select","sideDoc"),tag=el("span","sideLabel",letter);
    selectDoc.setAttribute("aria-label",T("文稿 ")+letter);
    const tab=button(letter,()=>select(i),"sideToggle");
    label(tab,T("查看文稿 ")+letter);
    tabs.append(tab);
    const node=el("div","reader pairReader"),page=el("input","sidePage"),total=el("span","sideTotal","/ —");
    node.tabIndex=0;node.setAttribute("aria-label",T("阅读文稿 ")+letter);
    page.inputMode="numeric";page.autocomplete="off";page.setAttribute("aria-label",T("文稿 ")+letter+T(" 页码"));
    page.disabled=true;page.maxLength=5;
    const before=label(button("",()=>book.turn(-1),"square sidePrev","left"),T("上一页"));
    const next=label(button("",()=>book.turn(1),"square sideNext","right"),T("下一页"));
    const open=label(el("a","square sideOpen"),T("从本页打开完整阅读器"));
    open.append(icon("external"));open.target="_blank";open.rel="noopener";open.hidden=true;
    bar.append(tag,selectDoc,before,page,total,next,open);
    root.append(bar,node);stage.append(root);
    const p={root,node,select:selectDoc,tab,open,i,page,total,before,next};
    const book=p.book=new Reader(node,(anchor,count)=>{
      if(document.activeElement!==page)page.value=anchor.page;
      total.textContent="/ "+count;
      before.disabled=anchor.page<=1;next.disabled=anchor.page>=count;
      open.href=paperPath(p.doc.id,anchor);
      if(p.i===active&&p.ready&&zoom.value!==book.zoom)showZoom(book.zoom);
    });
    book.onWheelZoom=step=>{select(p.i);scale(step)};
    page.onfocus=()=>page.select();
    page.onkeydown=e=>{
      if(e.key==="Enter"){e.preventDefault();page.blur()}
      if(e.key==="Escape"){e.preventDefault();page.value=book.anchor.page;page.blur()}
    };
    page.onblur=()=>{if(p.ready)book.go(Number(page.value)||book.anchor.page)};
    selectDoc.onchange=()=>{
      const doc=group.papers.find(d=>d.id===selectDoc.value&&d.pdf);
      if(doc&&doc.id!==panes[1-p.i].doc.id)load([p],[doc],false);
    };
    root.addEventListener("pointerdown",()=>select(p.i));
    root.addEventListener("focusin",()=>select(p.i));
    node.addEventListener("scroll",()=>{
      if(!p.ready||loading||Math.abs(node.scrollTop-p.ignore)<.75)return;
      p.ignore=NaN;
      if(mobile.matches&&p.i!==active)return;
      select(p.i);follow(p.i);
    },{passive:true});
    return p;
  }
  function options(p){
    const ready=group.papers.filter(d=>d.pdf);
    p.select.replaceChildren(...paperOptions(ready).map(d=>new Option(d.title,d.id)));
    p.select.value=p.doc.id;p.select.title=p.doc.name+" · "+p.doc.prefix+p.doc.pdf;
    const title=p.select.selectedOptions[0]?.textContent||p.doc.name;
    const other=panes[1-p.i]?.select.selectedOptions[0]?.textContent;
    label(p.tab,T("查看 ")+title);
    let short=title;
    if(other&&other.slice(0,5)===title.slice(0,5)){
      let first=0;
      while(first<title.length&&title[first]===other[first])first++;
      short="…"+title.slice(Math.max(0,first-1));
    }
    if(!p.tab.querySelector(".tabName"))p.tab.append(el("span","tabName"));
    p.tab.lastElementChild.textContent=short;
  }
  function release(p){
    p.ready=false;
    p.book.reset();p.controller?.abort();
    p.controller=null;
  }
  function failed(p,error){
    release(p);
    p.node.replaceChildren(el("p","pairError",error.message||T("无法载入此文稿")),
      button(T("重试"),()=>load([p],[group.papers.find(d=>d.id===p.doc.id)||p.doc],true),"plain","refresh"));
    p.before.disabled=p.next.disabled=p.page.disabled=p.open.hidden=true;
    syncControls();
  }
  async function fill(p,doc,keep){
    const saved=keep&&p.ready?p.book.current():store("read:"+doc.docId);
    release(p);
    const controller=p.controller=new AbortController();
    p.doc=doc;p.ignore=NaN;
    p.before.disabled=p.next.disabled=p.page.disabled=p.open.hidden=true;
    p.page.value="";p.total.textContent="/ —";
    options(p);
    p.node.replaceChildren(el("p","assetNotice",T("正在打开 PDF…")));
    try{
      const {loadPDF}=await import("./reader.js");
      if(controller.signal.aborted)return;
      const file=await loadPDF(fileUrl(doc.id,doc.pdf,doc.v),controller,error=>{
        if(p.controller===controller)failed(p,error);
      });
      if(controller.signal.aborted)return;
      // Comparison never overwrites the full reader's page, zoom, or review state.
      await p.book.open(file,null,{page:saved?.page||1,ratio:saved?.ratio||0,zoom:zoom.value});
      if(controller.signal.aborted)return;
      p.page.disabled=p.open.hidden=false;
      p.ready=true;p.ignore=p.node.scrollTop;
    }catch(error){
      if(!controller.signal.aborted)failed(p,error);
    }
  }
  async function load(sides,docs,keep){
    const epoch=session;
    loading=true;syncControls();
    await Promise.all(sides.map((p,index)=>fill(p,docs[index],keep)));
    if(epoch!==session||!dialog.open)return;
    loading=false;syncControls();
    if(loaded()){
      if(keep)delta=distance();
      else{delta=0;follow(sides.length===1?1-sides[0].i:0)}
    }
    update(group);
  }
  function update(next){
    if(!dialog.open)return;
    if(!next||next.id!==group?.id){close();return}
    group=next;$("pairProject").textContent=group.name;
    if(!panes.length)return;
    const changed=[],docs=[];
    for(const p of panes){
      const doc=group.papers.find(d=>d.id===p.doc.id);
      if(!doc||doc.status==="unavailable"){
        close();toast(T("文稿已移除，已返回所属项目"));return;
      }
      if(!doc.pdf)continue; // An external compiler may temporarily truncate a PDF.
      if(doc.v!==p.doc.v||doc.pdf!==p.doc.pdf){changed.push(p);docs.push(doc)}
      else p.doc=doc;
      if(!loading)options(p);
    }
    syncControls();
    message.hidden=!changed.length;
    if(changed.length){
      const refresh=button(T("载入新版"),()=>load(changed,docs,true),"","refresh");
      refresh.disabled=loading;message.replaceChildren(el("span","",T("对照中的文稿有更新")),refresh);
    }else message.replaceChildren();
  }
  function cleanup(){
    session++;group=null;
    for(const p of panes){release(p);p.book.resize.disconnect()}
    panes=[];loading=false;
    stage.replaceChildren();tabs.replaceChildren();message.replaceChildren();message.hidden=true;
  }
  function close(){
    if(dialog.open)dialog.close();
    if(group)cleanup();
  }
  async function open(next,ids=[]){
    if(dialog.open)return;
    if(group)cleanup();
    const ready=next.papers.filter(d=>d.pdf);
    const candidates=new Map(ready.map(d=>[d.id,d]));
    if(ids.length!==2||ids[0]===ids[1]||!ids.every(id=>candidates.has(id))){
      toast(T("请先选择两篇可阅读的文稿"));return;
    }
    const chosen=ids.map(k=>candidates.get(k));
    const epoch=++session;
    active=0;group=next;linked=true;delta=0;zoom.value="width";
    $("pairProject").textContent=group.name;
    loading=true;syncControls();
    dialog.showModal();
    try{
      const {Reader}=await import("./reader.js");
      if(epoch!==session||!dialog.open)return;
      panes=[create(Reader,0),create(Reader,1)];
      select(0);
      await load(panes,chosen,false);
    }catch{
      if(epoch===session){close();toast(T("暂时无法打开对照阅读，请刷新后重试"))}
    }
  }
  document.addEventListener("texview:language",()=>{
    if(!dialog.open)return;
    for(const p of panes){
      const letter=p.i?"B":"A";
      p.select.setAttribute("aria-label",T("文稿 ")+letter);
      p.node.setAttribute("aria-label",T("阅读文稿 ")+letter);
      p.page.setAttribute("aria-label",T("文稿 ")+letter+T(" 页码"));
      label(p.before,T("上一页"));label(p.next,T("下一页"));label(p.open,T("从本页打开完整阅读器"));
      p.book.relabel();
    }
    syncControls();
  });
  mobile.addEventListener("change",()=>{if(dialog.open)select(active)});
  $("pairClose").onclick=close;
  dialog.addEventListener("close",()=>{if(group&&!dialog.open)cleanup()});
  $("pairSwap").onclick=()=>{
    if(!loaded())return;
    panes.reverse();active=1-active;delta=-delta;
    for(const [i,p] of panes.entries()){
      p.i=i;
      const letter=i?"B":"A";
      p.root.querySelector(".sideLabel").textContent=letter;
      p.tab.firstElementChild.textContent=letter;
      p.select.setAttribute("aria-label",T("文稿 ")+letter);
      p.node.setAttribute("aria-label",T("阅读文稿 ")+letter);
      p.page.setAttribute("aria-label",T("文稿 ")+letter+T(" 页码"));
      stage.append(p.root);tabs.append(p.tab);
    }
    select(active);syncControls();
  };
  lock.onclick=()=>{
    linked=!linked;
    if(linked)delta=distance();
    syncControls();
  };
  zoom.onchange=()=>setZoom(zoom.value);
  $("pairSmaller").onclick=()=>scale(-1);$("pairLarger").onclick=()=>scale(1);
  dialog.addEventListener("keydown",e=>{
    if(!loaded()||e.ctrlKey||e.metaKey||e.altKey||e.target.closest("input,select"))return;
    if(["ArrowLeft","PageUp","ArrowRight","PageDown"].includes(e.key)){
      e.preventDefault();
      panes[active].book.turn(["ArrowLeft","PageUp"].includes(e.key)?-1:1);
    }
    if(mobile.matches&&["a","b"].includes(e.key.toLowerCase()))select(e.key.toLowerCase()==="a"?0:1);
  });
  return {open,close,update};
}
