import {T,english,toggleLanguage,pageCount} from "./language.js";
import {$,el,store,qs,fileUrl,base,size,date,button,label,icon,initIcons,toast,fail,api} from "./common.js";
import {reviewDesk} from "./review.js";
import {navigation,searchResults} from "./navigation.js";
import {Reader,loadPDF} from "./reader.js";
import {desktop} from "./desk.js";
import {illustrations} from "./figures.js";
import {reading} from "./reading.js";
import {rememberPDF} from "./shelf-state.js";
import {workbench} from "./workbench.js";

initIcons();
const reader=new Reader($("book"),position);
const mobile=matchMedia("(max-width:760px)");
const app={
  reader,project:"",main:"",pdf:"",version:"",tab:"files",mode:"pdf",data:{},caps:{},
  projects:[],last:"",request:0,session:"",previous:null,
  subject:()=>app.main||app.pdf,
  freeze:()=>{if(currentRequest&&currentRequest!==reader.file?.controller){++app.request;currentRequest.abort();currentRequest=reader.file?.controller}},
  post:(url,body={})=>api(url,body,app.session),open:openDocument,refresh:()=>poll(true),
  selectProject,showTab,search,openDrawer,closeDrawer,showReader,modal,status,clearSearch,setReading,tree,position
};
const tools=app.tools=workbench(app);
app.review=reviewDesk(app);
app.figures=illustrations(app);
const current=()=>tools.active?.()||reader;
app.navigation=navigation(app,current);
app.reading=reading(app,current);
const savedFolderState={};
const groupLimits=new Map();
let fileFilter="";
let currentRequest,generation=0,searchTimer,pollTimer,projectPreference;

function recordVisiblePDF(){
  if(!app.caps.library||document.hidden||app.mode!=="pdf"||!reader.file||reader.node.hidden)return;
  const subject=app.data.mains?.find(m=>m.path===app.main)||app.data.pdfs?.find(f=>f.path===app.pdf);
  // A version downloaded in a background tab hasn't been read yet.
  if(subject&&reader.key==="read:"+subject.docId)rememberPDF(app.project,subject.docId,app.version,reader.sheets.length);
}

function position(anchor,count){
  if(document.activeElement!==$("page"))$("page").value=anchor.page;
  $("total").textContent="/ "+count;
  $("pages").textContent=pageCount(count);
  app.reading?.position(anchor,count);
  const zoom=anchor.zoom||reader.zoom;
  if(zoom && ![...$("zoom").options].some(o=>o.value===zoom)){
    $("zoom").querySelector("[data-custom]")?.remove();
    const opt=new Option(Math.round(Number(zoom)*100)+"%",zoom);
    opt.dataset.custom="";$("zoom").append(opt);
  }
  $("zoom").value=zoom;
  app.navigation?.position(anchor);
  tools.sync?.(anchor);
}
function setReading(enabled){
  const text=["source","diff"].includes(app.mode)&&!enabled;
  $("top").classList.toggle("text-mode",text);
  $("textTools").hidden=!text;
  $("lineJump").hidden=$("copyLocation").hidden=$("wrapLines").hidden=app.mode!=="source";
  for(const key of ["page","minus","plus","zoom","find"])$(key).disabled=!enabled;
  if(!enabled){
    $("prev").disabled=$("next").disabled=true;
    $("page").value="";$("total").textContent="/ —";$("pages").textContent="";
  }else if(current().file)position(current().anchor,current().sheets.length);
}
function hideContent(){
  $("preview").hidden=$("book").hidden=$("sidebook").hidden=$("modebar").hidden=$("empty").hidden=true;
}
function showReader(){
  hideContent();
  app.mode="pdf";
  $("book").hidden=!reader.file;
  if(reader.file){
    setReading(true);reader.layout();updateThumbs();
  }else empty(()=>[T("尚未生成 PDF"),T("保存主稿并编译后，此处会自动更新。")]);
  status();
}
let placeholder;
function empty(render){
  placeholder=render;
  const [title,message,action]=render();
  hideContent();
  setReading(false);
  const area=$("empty");
  area.replaceChildren(icon("book"),el("h2","",title),el("p","",message));
  if(action)area.append(action);
  area.hidden=false;
}
function closeDrawer(){$("shell").classList.remove("drawer");}
function openDrawer(){
  app.unfocus?.();
  $("shell").classList.remove("collapsed");
  if(mobile.matches)$("shell").classList.add("drawer");
}
function updateThumbs(){app.navigation.update()}
function showTab(tab){
  app.tab=tab;
  for(const b of document.querySelectorAll("[data-tab]")){
    const on=b.dataset.tab===tab;
    b.setAttribute("aria-selected",String(on));
    $(b.dataset.tab).hidden=!on;
  }
  if(tab==="history")tools.history().catch(fail);
  updateThumbs();
}
function modal(title,...content){
  $("modalTitle").textContent=title;
  $("modal").removeAttribute("data-view");
  $("modalBody").replaceChildren(...content);
  if(!$("modal").open)$("modal").showModal();
}
function badge(m){
  if(!m)return app.pdf&&app.mode==="pdf"?[T("可阅读"),"ok"]:["",""];
  if(m.ambiguous)return [T("同名待确认"),"warn"];
  return !m.pdf?[T("无 PDF"),""]:m.stale?[T("待重新编译"),"warn"]:[T("最新"),"ok"];
}
function status(){
  const m=app.data.mains?.find(x=>x.path===app.main);
  const [msg,c]=badge(m);
  const waiting=app.caps.preview&&reader.file&&app.mode==="pdf"&&!app.data.pdfs?.length;
  $("pageLink").hidden=!app.caps.library||app.mode!=="pdf"||!reader.file||waiting;
  $("siblingList").hidden=!app.caps.library||!app.data.groupId;
  $("fresh").hidden=!(msg||waiting);
  $("fresh").className="badge "+c;
  $("fresh").textContent=msg;
  if(waiting){
    $("fresh").className="badge warn";
    $("fresh").textContent=T("等待新 PDF · 正在显示上一版");
  }
  const pdf=app.data.pdfs?.find(x=>x.path===app.pdf);
  app.figures.update(m,pdf);
  app.reading.status(m);
  $("mainName").textContent=base((app.caps.preview&&app.pdf)||app.main||app.pdf||T("未选择主稿"));
  $("mainName").title=[app.main,app.pdf].filter(Boolean).join(" → ");
  $("download").hidden=!app.pdf||waiting;
  $("download").href=!app.pdf?"#":app.caps.library?"/api/download?"+qs({p:app.project,v:app.version}):fileUrl(app.project,app.pdf,app.version);
  if(app.mode==="history"||app.mode==="compare"){
    $("fresh").hidden=false;$("fresh").textContent=app.mode==="history"?T("历史版本"):T("对比中");
    $("fresh").className="badge busy";
    $("download").hidden=app.mode==="compare";
    if(current()?.file)$("download").href=current().file.url;
  }
  $("source").disabled=!app.main;
  $("source").hidden=!app.caps.source;
  $("build").hidden=!app.caps.build;
  $("build").disabled=!app.main;
  $("sideFoot").hidden=!app.caps.source&&!app.caps.build;
  $("diagnostics").hidden=!app.caps.source;
  $("manage").hidden=!app.caps.manage;
  tools.status();
}
function section(title,count,open,folderKey=title){
  const node=el("details"),sum=el("summary");
  node.open=savedFolderState[folderKey]??open;
  node.ontoggle=()=>savedFolderState[folderKey]=node.open;
  sum.append(icon("down"),el("span","",title));
  if(count!=null)sum.append(el("span","count",count));
  node.append(sum);
  return node;
}
function fileGroup(title,items,kind,expanded){
  if(!items?.length)return null;
  const group=section(title,items.length,expanded,"section/"+kind);
  const folders=new Map();
  const limit=groupLimits.get(kind)||120;
  for(const item of items.slice(0,limit)){
    let target=group,prefix=kind+"/";
    if(kind!=="main"){
      for(const path of item.path.split("/").slice(0,-1)){
        prefix+=path+"/";
        if(!folders.has(prefix)){
          const d=section(path,null,true,prefix);
          folders.set(prefix,d);
          target.append(d);
        }
        target=folders.get(prefix);
      }
    }
    const selected=kind==="main"?app.main===item.path:
      kind==="pdf"?(!app.main&&app.pdf===item.path):app.source===item.path;
    const run=()=>{
      if(kind==="main")openDocument(item,item.pdf);
      else if(kind==="pdf")openDocument(null,item.path);
      else tools.source(item.path);
      closeDrawer();
    };
    const b=button("",run,"row "+kind+(selected?" active":""),kind==="pdf"?"pdf":kind==="docs"?"text":"code");
    b.title=item.path+" · "+date(item.mtime)+" · "+size(item.size);
    const name=el("span");
    name.append(el("b","",kind==="main"?item.path:base(item.path)));
    if(kind==="main"){
      name.append(el("small","",item.pdf?(item.ambiguous?item.pdf:base(item.pdf)):T("待编译")));
      if(item.ambiguous)b.title=T("同名 PDF 也属于另一份主稿，请核对 ")+item.pdf;
      const [msg,c]=badge(item);
      b.append(name,el("span","badge "+c,msg));
    }else b.append(name);
    target.append(b);
  }
  if(items.length>limit){
    group.append(button(T("再显示 ")+Math.min(items.length-limit,120)+T(" 项"),()=>{
      groupLimits.set(kind,limit+120);tree();
    },"load-commits","down"));
  }
  return group;
}
function tree(){
  const n=$("files"),d=app.data;
  const offset=n.scrollTop;
  n.replaceChildren();
  if(d.scanning)n.append(el("p","hint",T("正在建立目录索引…")));
  if(d.partial)n.append(el("p","hint",T("目录较大，已限制扫描范围。可指定主稿或缩小项目根目录。")));
  if(!d.scanning && !d.mains?.length && !d.pdfs?.length)n.append(el("p","hint",T("此项目尚无主稿或 PDF。")));
  const active=new Set(d.mains?.map(m=>m.path));
  const rest=d.sources?.filter(s=>!active.has(s.path));
  const results=el("div","file-results");
  const linked=new Set(d.mains?.filter(m=>!m.ambiguous).map(m=>m.pdf));
  const pdfs=d.pdfs?.filter(f=>!linked.has(f.path)||(!app.main&&f.path===app.pdf));
  const bib=d.docs?.filter(f=>/\.bib$/i.test(f.path)),docs=d.docs?.filter(f=>!/\.bib$/i.test(f.path));
  const groups=[[T("主稿"),d.mains,"main",true],[T("章节与源码"),rest,"src",true],
    [T("参考文献"),bib,"bib",false],[linked.size?T("其他 PDF"):"PDF",pdfs,"pdf",true],[T("文档"),docs,"docs",false]];
  const quick=button(T("搜索文件与操作"),()=>app.commands(),"quick-open","search");
  quick.append(el("kbd","",/Mac/.test(navigator.platform)?"⌘ K":"Ctrl K"));
  if(!app.caps.preview)n.prepend(quick);
  if(app.caps.preview){
    const paper=d.mains?.find(m=>m.path===app.main);
    if(paper?.figures?.length){
      const entry=button(T("查看图表 · ")+paper.figures.length,app.figures.start,"gallery-entry","picture");
      n.append(entry);
    }
  }
  function redraw(){
    results.replaceChildren();
    const term=fileFilter.trim().toLowerCase();
    for(const [title,items,kind,open] of groups){
      const filtered=term?items?.filter(s=>s.path.toLowerCase().includes(term)):items;
      const group=fileGroup(title,filtered,kind,open||!!term);
      if(group)results.append(group);
    }
    if(term&&!results.childNodes.length)results.append(el("p","hint",T("没有匹配的文件")));
  }
  if(fileFilter||groups.reduce((total,g)=>total+(g[1]?.length||0),0)>40){
    const field=el("input","file-filter");
    field.type="search";field.placeholder=T("筛选文件路径");field.value=fileFilter;
    field.setAttribute("aria-label",field.placeholder);
    let timer;
    field.oninput=()=>{
      fileFilter=field.value;groupLimits.clear();
      clearTimeout(timer);timer=setTimeout(redraw,120);
    };
    n.append(field);
  }
  n.append(results);redraw();
  n.scrollTop=offset;
}
function clearSearch(){
  clearTimeout(searchTimer);
  $("searchbar").hidden=true;
  $("hits").replaceChildren();$("hits").hidden=true;
  $("query").value="";$("matches").textContent="";
  if(current().file)current().search("",()=>{});
}
function clearFiles(){
  app.review.reset();
  tools.changeProject?.();
  currentRequest?.abort();
  app.previous?.close();app.previous=null;
  reader.file?.close();reader.reset();
  app.navigation.clear();clearSearch();tools.leave();
  app.main=app.pdf=app.version=app.source="";
}
async function openDocument(main,path,force=false){
  const pdf=app.data.pdfs?.find(p=>p.path===path);
  const subject=main||pdf;
  const v=pdf?.v||main?.pdf_v||"";
  const same=app.main===(main?.path||"") && app.pdf===(path||"");
  if(same&&reader.file&&app.version===v&&!force){tools.leave();showReader();app.review.back();tree();return;}
  if(subject?.tracking&&subject.tracking!=="ready"&&!subject.archive&&
      (["waiting","saving"].includes(subject.tracking)||subject.tracking.includes("未写入完整"))){
    if(!same||!reader.file){
      if(!same)clearFiles();
      app.main=main?.path||"";app.pdf=path||"";
      empty(()=>[T("正在检查外部 PDF"),T("确认文件写入完成后，将自动打开。")]);
      tree();status();
    }
    app.review.index();
    return;
  }
  const older=reader.file;
  const updating=!!(same&&older&&v!==app.version);
  const oldAnchor=updating?{...reader.anchor}:null;
  const id=++app.request;
  if(currentRequest&&currentRequest!==older?.controller)currentRequest.abort();
  const controller=currentRequest=new AbortController();
  if(!updating){
    app.review.reset();
    tools.leave();
    app.previous?.close();app.previous=null;
    clearSearch();
    older?.close();reader.reset();
  }
  app.mode="pdf";
  app.source="";
  app.main=main?.path||"";app.pdf=path||"";
  if(!updating)app.version="";
  store("doc:"+app.project,{main:app.main,pdf:app.pdf});
  tree();status();
  if(!path){
    app.review.opened(subject,null).catch(fail);
    updateThumbs();
    if(app.caps.preview){
      if(main?.ambiguous)empty(()=>[T("有多份同名 PDF"),T("请让 Agent 指定本次编译的 PDF。")]);
      else empty(()=>[app.data.pendingPdf?T("PDF 尚未写入完整"):T("等待论文编译"),T("生成完整 PDF 后，正文会自动出现在这里。"),main?.figures?.length?
        button(T("先看图表"),app.figures.start,"primary","picture"):null]);
    }else empty(()=>[T("尚未生成 PDF"),app.caps.auto?T("等待编译完成，页面将自动更新。"):T("可在终端编译，或启动时添加 --build。"),
      app.caps.source&&app.main?button(T("查看源码"),()=>tools.source(app.main),"primary","code"):null]);
    return;
  }
  if(!updating)empty(()=>[T("正在打开 PDF"),path]);
  try{
    const archived=subject?.archive?"/api/version?"+qs({p:app.project,m:app.subject(),id:subject.archive}):"";
    const load=url=>loadPDF(url,controller,error=>{
      if(id===app.request){fail(error);app.last="";}
    });
    let file;
    if(archived){
      try{file=await load(archived)}catch(error){if(controller.signal.aborted)throw error}
    }
    if(!file)file=await load(fileUrl(app.project,path,v));
    if(id!==app.request||app.mode!=="pdf"){file.close();return;}
    if(updating&&pauseForNote(true)){
      file.close();currentRequest=older.controller;return;
    }
    hideContent();
    await reader.open(file,"read:"+subject.docId,oldAnchor);
    if(id!==app.request)return;
    app.version=v;
    setReading(true);
    updateThumbs();status();tree();
    document.title=(app.data.name||base(path))+" · texview";
    recordVisiblePDF();
    if(updating){
      app.previous?.close();
      app.previous=older;
      if(!$("searchbar").hidden)search(true);
    }
    app.review.opened(subject,file,updating).catch(fail);
  }catch(e){
    if(id!==app.request||e.name==="AbortError")return;
    controller.abort();
    if(updating){
      toast(T("新版 PDF 暂未就绪，保留上次阅读内容"));
      currentRequest=older.controller;
      showReader();
    }else empty(()=>[T("PDF 暂时无法打开"),e.message,button(T("重试"),()=>openDocument(main,path,true),"primary","refresh")]);
    app.last="";
  }
}
async function selectProject(p){
  generation++;
  app.request++;
  clearFiles();
  app.mode="pdf";
  app.project=p;
  fileFilter="";groupLimits.clear();
  app.data={};
  if(p)store("project",p);
  $("projects").value=p;
  tree();status();showTab("files");closeDrawer();
  if(!p&&app.caps.library){
    $("libraryHome").href="/";$("libraryHome").title=T("返回项目库");
    $("libraryHome").querySelector("span").textContent=T("项目库");
    empty(()=>[T("这篇论文暂时不可用"),T("项目可能已移除或目录发生变化。请让 Agent 核实后重新加入。"),
      button(T("返回项目库"),()=>location.assign("/"),"primary","files")]);
    return;
  }
  empty(()=>[p?T("正在读取项目"):T("没有已加载的项目"),app.caps.library?T("正在同步论文和图表…"):p||T("可通过管理入口添加已授权目录。")]);
  if(p)await loadIndex();
}
async function loadIndex(){
  const g=++generation;
  const d=await api("/api/files?"+qs({p:app.project}));
  if(g!==generation)return;
  if(pauseForNote(true))return;
  app.data=d;
  if(app.caps.library&&d.groupId){
    $("libraryHome").href="/#project="+d.groupId;
    $("libraryHome").title=T("返回所属项目");
    $("libraryHome").querySelector("span").textContent=T("返回项目");
  }
  if(d.name)document.title=d.name+" · texview";
  if(d.scanning){tree();app.last="";return;}
  tree();status();
  app.review.index();
  if(app.tab==="history")tools.history().catch(fail);
  tools.refresh?.();
  if(tools.fromURL?.() || app.mode!=="pdf")return;
  const old=app.main||app.pdf?{main:app.main,pdf:app.pdf}:store("doc:"+app.project);
  const main=d.mains.find(m=>m.path===old?.main);
  const pdf=d.pdfs.find(f=>f.path===old?.pdf);
  const m=main||(!pdf&&(d.mains.find(x=>x.pdf)||d.mains[0]))||null;
  const path=m?m.pdf:(pdf||d.pdfs[0])?.path;
  if(app.caps.preview&&reader.file&&!path&&!m?.ambiguous&&(!m||app.main===m.path)){
    // Some build systems truncate or unlink the target before writing its replacement.
    status();
    return;
  }
  if(m||path){
    if(app.pdf!==path || app.main!==(m?.path||"") || !reader.file ||
        app.version!==(m?.pdf_v||pdf?.v||d.pdfs.find(f=>f.path===path)?.v))
      openDocument(m,path);
  }else{
    clearFiles();status();
    if(app.caps.preview)empty(()=>[d.pendingPdf?T("PDF 尚未写入完整"):T("等待论文编译"),T("生成完整 PDF 后，正文会自动出现在这里。")]);
    else empty(()=>[T("没有找到主稿或 PDF"),T("保存含有 \\documentclass 的 .tex 文件，或将 PDF 放到项目中。")]);
  }
}
function pauseForNote(changed){
  if(!$("modal").open||$("modal").dataset.view!=="remark")return false;
  if(changed)$("remarkUpdates").hidden=false;
  app.deferRefresh=true;
  return true;
}
async function poll(force=false){
  const seq=++poll.sequence;
  clearTimeout(pollTimer);
  try{
    const scoped=projectPreference&&(app.caps.library||new URLSearchParams(location.search).has("p"));
    const s=await api("/api/state"+(scoped?"?"+qs({p:projectPreference}):""));
    if(seq!==poll.sequence)return;
    $("live").className="live online";$("live").lastElementChild.textContent=T("同步正常");
    app.session=s.csrf;
    if(s.caps.preview&&!app.caps.preview){
      document.body.classList.add("paper-preview");
      $("shell").classList.toggle("collapsed",store("collapsed")!==false);
    }
    app.caps=s.caps;
    $("libraryHome").hidden=!s.caps.library;
    document.body.classList.toggle("library-reader",!!s.caps.library);
    if(force||s.h!==app.last){
      if(pauseForNote(s.h!==app.last))return;
      app.last=s.h;app.projects=s.projects;
      const p=s.caps.library?(app.projects.includes(projectPreference)?projectPreference:""):
        app.projects.includes(app.project)?app.project:
        app.projects.includes(projectPreference)?projectPreference:app.projects[0]||"";
      $("projects").replaceChildren(...app.projects.map(n=>new Option(n,n)));
      $("projects").value=p;
      if(p!==app.project || !p)await selectProject(p);
      else await loadIndex();
    }
  }catch(e){
    app.last="";
    $("live").className="live error";$("live").lastElementChild.textContent=T("重连中");
    if(force)fail(e);
  }finally{
    if(seq===poll.sequence)pollTimer=setTimeout(()=>poll(),3000);
  }
}
poll.sequence=0;
$("modal").addEventListener("close",()=>{
  if(app.deferRefresh){app.deferRefresh=false;poll(true)}
});
window.addEventListener("online",()=>poll(true));
document.addEventListener("visibilitychange",()=>{if(!document.hidden){recordVisiblePDF();poll()}});
function search(preserve=false,direct=false){
  const reader=current();
  if(!reader.file)return;
  $("matches").textContent="…";
  reader.search($("query").value,(count,done)=>{
    if(reader!==current()||$("searchbar").hidden)return;
    if(done||count<=36)searchResults(reader);
    if(direct&&mobile.matches)$("hits").hidden=true;
    $("matches").textContent=count?(reader.selected+1)+"/"+count+(done?"":"…"):done?"0":"…";
  },preserve===true?reader.anchor.page:0).catch(fail);
}
function step(n){
  const reader=current();
  reader.move(n);searchResults(reader);
  if(reader.matches.length)$("matches").textContent=(reader.selected+1)+"/"+reader.matches.length;
}
function theme(){
  const dark=document.documentElement.dataset.theme==="dark";
  $("theme").replaceChildren(icon(dark?"sun":"moon"));
  label($("theme"),dark?T("切换至亮色"):T("切换至暗色"));
}
$("theme").onclick=()=>{
  const root=document.documentElement;
  root.dataset.theme=root.dataset.theme==="dark"?"light":"dark";
  store("theme",root.dataset.theme);theme();
};
$("manage").onclick=()=>{
  const roots=el("select"),path=el("input"),form=el("form");
  roots.setAttribute("aria-label",T("已授权父目录"));
  app.caps.roots.forEach((name,i)=>roots.append(new Option(name,i)));
  path.placeholder=T("子目录相对路径");path.required=true;
  const submit=el("button","primary",T("添加到当前实例"));
  const note=el("p","bad");
  async function modify(body){
    try{
      const response=await app.post("/api/projects",body);
      $("modal").close();
      await poll(true);
      if(body.action==="add")await selectProject(response.p);
      toast(body.action==="add"?T("已加载项目"):T("项目已移出当前实例"));
    }catch(e){note.textContent=e.message}
  }
  form.append(roots,path,submit);
  form.onsubmit=e=>{e.preventDefault();modify({action:"add",root:Number(roots.value),path:path.value})};
  const remove=button(T("移出当前项目"),()=>{
    const chosen=app.project;
    modal(T("移出项目"),el("p","",T("移出 ")+chosen+T(" 将停止该项目的构建，保留磁盘上的所有文件。")),
          button(T("确认移出"),()=>modify({action:"remove",p:chosen}),"primary"),note);
  },"bad");
  remove.disabled=!app.project;
  modal(T("管理项目"),el("p","",T("选择已授权的父目录。项目列表的改动仅对当前实例生效。")),form,remove,note);
};
$("projects").onchange=()=>selectProject($("projects").value).catch(fail);
$("shade").onclick=closeDrawer;
mobile.onchange=closeDrawer;
document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>showTab(b.dataset.tab));
$("prev").onclick=()=>current().turn(-1);
$("next").onclick=()=>current().turn(1);
$("page").onfocus=e=>e.target.select();
$("page").onblur=e=>current().go(+e.target.value||current().anchor.page);
$("page").onkeydown=e=>{if(e.key==="Enter")e.target.blur()};
$("zoom").onchange=e=>current().setZoom(e.target.value);
$("minus").onclick=()=>current().zoomBy(-1);
$("plus").onclick=()=>current().zoomBy(1);
$("find").onclick=()=>{$("searchbar").hidden=false;$("query").focus();$("query").select()};
$("findClose").onclick=clearSearch;
$("findNext").onclick=()=>step(1);
$("findPrev").onclick=()=>step(-1);
$("query").onfocus=()=>{if(current().matches.length)searchResults(current())};
$("query").oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(search,220)};
$("query").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();step(e.shiftKey?-1:1)}};
$("modalClose").onclick=()=>$("modal").close();
$("source").onclick=()=>tools.source(app.main);
$("compare").onclick=()=>{openDrawer();showTab("history")};
$("account").onclick=()=>{
  const info=el("p","",app.caps.admin?T("已使用管理口令登录。"):app.caps.preview?T("当前链接仅供阅读这篇论文和相关图表。"):app.caps.source?T("当前可阅读 PDF、源码和诊断。"):T("当前仅可阅读 PDF。"));
  const content=[info,button(english?"切换为中文":"Switch to English",()=>{$("modal").close();toggleLanguage()},"plain","globe")];
  if(app.caps.canLogin&&!app.caps.admin){
    const form=el("form"),input=el("input");
    input.type="password";input.placeholder=T("输入管理口令");input.autocomplete="current-password";
    const submit=el("button","primary",T("切换到管理会话"));
    const error=el("p","bad");
    form.append(input,submit,error);
    form.onsubmit=async e=>{
      e.preventDefault();
      try{await api("/api/login",{token:input.value});location.reload()}catch(err){error.textContent=err.message}
    };
    content.push(form);
  }
  content.push(button(T("退出登录"),async()=>{await app.post("/api/logout");location.replace("/")}));
  modal(T("会话与权限"),...content);
};
document.addEventListener("keydown",e=>{
  if($("modal").open)return;
  if(e.key==="Escape"){
    if($("shell").classList.contains("drawer"))closeDrawer();
    else if(!$("searchbar").hidden)clearSearch();
    else if(!document.body.classList.contains("concentrate")&&["source","diff","compare","history"].includes(app.mode))tools.back();
    return;
  }
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="f"&&!$("find").disabled){e.preventDefault();$("find").click();return;}
  const reader=current();
  if(/INPUT|SELECT|TEXTAREA|BUTTON/.test(e.target.tagName)||!reader.file||reader.node.hidden)return;
  if(["ArrowRight","PageDown","ArrowLeft","PageUp"].includes(e.key)){
    e.preventDefault();reader.turn(["ArrowRight","PageDown"].includes(e.key)?1:-1);
  }
});
document.addEventListener("texview:language",()=>{
  // Redraw the interface only. Retain the loaded PDF, text selection, search, zoom and current review.
  theme();$("toast").hidden=true;
  const live=$("live");
  if(live.classList.contains("online"))live.lastElementChild.textContent=T("同步正常");
  if(live.classList.contains("error"))live.lastElementChild.textContent=T("重连中");
  if(app.caps.library){
    label($("libraryHome"),app.data.groupId?T("返回所属项目"):T("返回项目库"));
    $("libraryHome").querySelector("span").textContent=app.data.groupId?T("返回项目"):T("项目库");
  }
  const tab=$(app.tab),offset=tab.scrollTop;
  reader.relabel();tree();status();tools.relabel();app.review.draw();app.review.index();
  if(current().file&&!current().node.hidden)position(current().anchor,current().sheets.length);
  if(!$("hits").hidden)searchResults(current());
  app.navigation.update();tab.scrollTop=offset;
  if(!$("empty").hidden&&placeholder)empty(placeholder);
});
desktop(app,current);
theme();showTab("files");setReading(false);
projectPreference=new URLSearchParams(location.search).get("p")||store("project");
poll(true);
