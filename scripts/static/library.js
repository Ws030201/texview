import {$,api,base,button,el,fail,fileUrl,icon,initIcons,label,qs,size,store,toast} from "./common.js";
import {projectSpace} from "./project.js";
import {matchesTerms,pageFor,paperPath,recent,recentPaper,updated} from "./shelf-state.js";
import {quickOpen} from "./shelf-search.js";
import {copyText} from "./feedback.js";
initIcons();
const filters={all:"全部项目",updates:"有更新",starred:"已收藏",archived:"已归档"};
const states={assets:"有资料",empty:"待添加",mixed:"部分待更新",ready:"可阅读",pending:"正在写入",missing:"等待 PDF",scanning:"同步中",stale:"待更新",ambiguous:"待选 PDF",unavailable:"目录不可用"};
const byName=new Intl.Collator("zh-CN",{numeric:true,sensitivity:"base"});
const all=selector=>Array.from(document.querySelectorAll(selector));
const hasUpdate=g=>g.papers.some(updated);
let viewedChanges=0;
const viewState=()=>JSON.stringify([recent().map(k=>[k,pageFor(documentsById.get(k))]),visits(),viewedChanges]);
function route(){
  const raw=location.hash.slice(1),args=new URLSearchParams(raw);
  const from=args.get("from")||raw;
  const id=args.get("project"),paper=args.get("paper");
  return {section:Object.hasOwn(filters,from)?from:"all",project:/^[0-9a-f]{20}$/.test(id)?id:"",tab:args.get("tab")||"overview",paper:/^[0-9a-f]{20}$/.test(paper)?paper:""};
}
const visits=()=>Array.isArray(store("recentProjects"))?store("recentProjects"):[];
let current=route().section,active=route().project,tab=route().tab,scope=route().paper,detail=null;
let documentsById=new Map(),previousSearch="",previousScroll=0;
const chosen=new Set();
let items=[],visible=[],view=store("library.view")==="list"?"list":"grid";
let site=false,canOrganize=false;
let organize=false,csrf="",etag="",seen=false,packing=false,editing=false,menuButton=null;
let pollId=0,timer,storageTimer,previousVisits="";
$("sort").value=store("library.sort")||"updated";
if(!$("sort").value)$("sort").value="updated";
if(/Mac/.test(navigator.platform))$("keyHint").textContent="⌘ K";
function accessURL(x,hash=""){return paperPath(x.id)+hash}
function link(x,cls,hash=""){
  const a=el("a",cls);
  a.href=accessURL(x,hash);a.target="_blank";a.rel="noopener";
  a.title=(hash?"打开图表 · ":"新标签页打开 · ")+x.name;
  return a;
}
function projectURL(x,section="overview",paper="",from=current){
  return "#"+qs({project:x.id,...(section!=="overview"?{tab:section}:{}),...(paper?{paper}:{}),...(from!=="all"?{from}:{})});
}
function copyProject(g){
  const path=g.id===active?projectURL(g,tab,scope,"all"):projectURL(g,"overview","","all");
  copyText({modal},location.origin+"/"+path,"已复制项目链接，打开时仍需访问权限");
}
function groupLink(x,cls,section){
  const a=el("a",cls);a.href=projectURL(x,section);a.title="进入项目 · "+x.name;
  return a;
}
function groupSummary(x){
  return [[x.documents,"篇文稿"],[x.figures,"张图"],[x.tables,"个表"],[x.notes,"份笔记"],[x.data,"份数据"]]
    .filter(([n])=>n).map(([n,text])=>n+" "+text).join("  ·  ")||"等待项目内容";
}
function groupStatus(g){
  if(!g.available)return "unavailable";
  if(g.scanning||g.papers.some(p=>p.status==="scanning"))return "scanning";
  if(!g.documents)return g.figures+g.notes+g.data?"assets":"empty";
  if(g.documents===1)return g.papers[0].status;
  if(!g.pdfs)return "missing";
  return g.papers.some(p=>p.status!=="ready")?"mixed":"ready";
}
function download(x,compact){
  const a=label(el("a",compact?"square getPdf":"getPdf"),"下载 PDF · "+x.name);
  a.href="/api/download?"+qs({p:x.id,v:x.v});
  a.download=x.name+".pdf";a.append(icon("download"));
  if(!compact)a.append("下载 PDF");
  return a;
}
function timeText(t){
  if(!t)return "—";
  const d=new Date(t*1000),today=new Date();
  const diff=(today-t*1000)/60000;
  if(diff>=0&&diff<1)return "刚刚";
  if(diff>=1&&diff<60)return Math.floor(diff)+" 分钟前";
  const fmt=(o)=>d.toLocaleString("zh-CN",o);
  if(today.toDateString()===d.toDateString())return "今天 "+fmt({hour:"2-digit",minute:"2-digit",hour12:false});
  return fmt({year:today.getFullYear()!==d.getFullYear()?"numeric":undefined,month:"short",day:"numeric"});
}
function status(x){
  const tag=el("span","state "+x.status,states[x.status]||"未知");
  if(x.status==="stale")tag.title="源稿或引用的图片比 PDF 新，请让写作 Agent 更新 PDF";
  if(x.status==="ambiguous")tag.title="请让 Agent 指定这篇论文对应的 PDF";
  if(x.status==="unavailable")tag.title="请让 Agent 核实项目目录并重新加入";
  return tag;
}
function figures(x,cls="figureLink"){
  const a=link(x,cls,"#figures");
  a.append(icon("picture"),[x.figures?x.figures+" 图":"",x.tables?x.tables+" 表":""].filter(Boolean).join(" · "));
  return a;
}

// First pages are rendered locally. Limit concurrent workers and the memory cache.
const thumbs=new Map(),waiting=new Map(),busy=new Map();
const observe=new IntersectionObserver(entries=>{
  for(const entry of entries){
    const node=entry.target;
    if(entry.isIntersecting&&node.isConnected)waiting.set(node,node.paper);
    else waiting.delete(node);
  }
  draw();
},{rootMargin:"120px"});
function cover(x,cls,group){
  const a=group?groupLink(group,"cover "+cls):link(x,"cover "+cls);
  a.setAttribute("aria-label","打开 "+(group||x).name);a.tabIndex=-1;
  a.append(icon(group?"folder":"pdf"));
  if(x?.pdf){
    a.dataset.key=x.id+"-"+x.v;
    a.paper=x;
    if(thumbs.has(a.dataset.key))paint(a,thumbs.get(a.dataset.key));
    else observe.observe(a);
  }
  return a;
}
function paint(node,data){
  const img=el("img");
  img.alt="";img.src=data.src;
  node.replaceChildren(img);
  node.classList.add("loaded");node.dataset.pages=data.pages;
  observe.unobserve(node);
  if(node.classList.contains("heroCover"))progress(node.paper,data.pages);
}
function draw(){
  for(const [node,x] of waiting){
    if(busy.size>=2)break;
    const key=node.dataset.key;
    if(!node.isConnected){waiting.delete(node);continue}
    if(busy.has(key))continue;
    waiting.delete(node);
    if(thumbs.has(key)){paint(node,thumbs.get(key));continue}
    const controller=new AbortController();
    busy.set(key,controller);
    drawOne(x,key,controller).finally(()=>{busy.delete(key);draw()});
  }
}
async function drawOne(x,key,controller){
  const expire=setTimeout(()=>controller.abort(),22000);
  try{
    const {loadPDF,raster}=await import("./reader.js");
    const file=await loadPDF(fileUrl(x.id,x.pdf,x.v),controller,()=>{});
    const page=await file.doc.getPage(1);
    const canvas=await raster(page,480/page.getViewport({scale:1}).width,380000);
    const data={src:canvas.toDataURL("image/jpeg",.83),pages:file.doc.numPages};
    thumbs.set(key,data);
    if(thumbs.size>40)thumbs.delete(thumbs.keys().next().value);
    for(const node of all(".cover[data-key]")){
      if(node.dataset.key===key){waiting.delete(node);paint(node,data)}
    }
    for(const node of all(".pageCount"))if(node.dataset.key===key)node.textContent=data.pages+" 页";
  }catch{
    // A malformed or in-progress PDF must never block the rest of the shelf.
  }finally{clearTimeout(expire);controller.abort()}
}
function pages(x){
  const node=el("span","pageCount");
  node.dataset.key=x.id+"-"+x.v;
  const known=thumbs.get(node.dataset.key);
  if(known)node.textContent=known.pages+" 页";
  return node;
}
// A small, locally drawn contour map sits behind the paper in the reading banner.
function contours(){
  const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
  svg.setAttribute("viewBox","0 0 630 216");
  svg.setAttribute("preserveAspectRatio","none");svg.setAttribute("aria-hidden","true");
  svg.classList.add("contours");
  for(let i=0;i<32;i++){
    const path=document.createElementNS(ns,"path");
    const y=i*5;
    path.setAttribute("d",["M -5",163+y,"C 130",140+y*1.3,158,20+y*1.8,276,63+y,
      "S 426",153-y*.27,503,64-y*.77,"S 620",-13+y,675,-25+y].join(" "));
    svg.append(path);
  }
  return svg;
}
function progress(doc,total){
  const meter=$("resumeProgress"),page=pageFor(doc);
  if(!meter||meter.dataset.id!==doc.id||!total)return;
  const current=Math.min(page,total);
  meter.hidden=false;
  const fill=el("span","resumeFill");
  fill.style.setProperty("--read",100*current/total+"%");
  if(page)meter.replaceChildren(fill,el("span","",current+" / "+total+" 页"));
  else meter.replaceChildren(el("span","","共 "+total+" 页"));
  if(page>total)$("resumePage").textContent="继续读第 "+current+" 页";
}
function feature(group,doc,resume){
  const area=$("featured");
  area.replaceChildren();area.hidden=!doc;
  if(!doc)return;
  const box=el("div","spot"),caption=el("div","sectionName");
  caption.append(icon(resume?"history":"book"),resume?"最近阅读":"最近更新");
  if(updated(doc))caption.append(el("span","newEdition","有新版"));
  const name=link(doc,"bigName");name.textContent=doc.name;
  const meta=el("div","resumeMeta"),folder=groupLink(group,"parentProject");
  if(group.name===doc.name)folder.append(icon("folder"),el("span","",size(doc.size)+" · "+timeText(doc.updated)+"更新"));
  else folder.append(icon("folder"),el("span","",group.name));
  const meter=el("div","resumeMeter");meter.id="resumeProgress";meter.dataset.id=doc.id;meter.hidden=true;
  meta.append(folder,meter);
  const actions=el("div","spotActions"),read=link(doc,"read"),page=pageFor(doc);
  const text=el("span","",page>1?"继续读第 "+page+" 页":resume?"继续阅读":doc.discovered?"打开 PDF":"阅读最新稿");
  text.id="resumePage";
  read.append(icon("book"),text);
  const open=groupLink(group,"spotFigures");open.append("查看项目",icon("right"));
  actions.append(read,open);
  box.append(caption,name,meta,actions);
  const sample=el("div","heroPaper");
  area.append(contours(),box,sample);
  sample.append(cover(doc,"heroCover"));
  const saved=store("viewed:"+doc.docId);
  if(saved?.v===doc.v)progress(doc,saved.pages);
}
function reading(group){
  return recentPaper(group.papers)||group.papers.find(x=>x.pdf);
}
function groupTools(x,inside=false){
  const tools=el("div","colTools");
  if(organize){
    const star=label(button("",()=>change(x.starred?"unstar":"star",[x.id]),"square star","star"),x.starred?"取消收藏":"收藏");
    star.setAttribute("aria-pressed",String(x.starred));tools.append(star);
  }else if(x.starred){const saved=label(el("span","saved"),"已收藏");saved.append(icon("star"));tools.append(saved)}
  if(inside)tools.append(label(button("",()=>copyProject(x),"square copyProject","link"),"复制项目链接"));
  else if(x.pdfs===1)tools.append(download(x.papers.find(d=>d.pdf),true));
  else if(x.pdfs||x.freeImages)tools.append(label(button("",()=>bundle([x],"figures"),"square getPdf","package"),"打包 PDF 和插图"));
  const more=label(button("",()=>openMenu(x,more),"square more","more"),"更多操作 · "+x.name);
  more.setAttribute("aria-expanded","false");tools.append(more);
  return tools;
}
function checkbox(x){
  const box=el("label","selectBox");
  const check=el("input");check.type="checkbox";check.checked=chosen.has(x.id);
  check.setAttribute("aria-label","选择 "+x.name);
  check.onchange=()=>{check.checked?chosen.add(x.id):chosen.delete(x.id);selection()};
  box.append(check);return box;
}
function summaryLinks(x){
  const list=el("div","summaryLinks");
  for(const [section,amount,title] of [["papers",x.documents,"篇文稿"],["figures",x.figures,"张图"],["tables",x.tables,"个表"],
    ["notes",x.notes,"份笔记"],["data",x.data,"份数据"]]){
    if(!amount)continue;
    const item=groupLink(x,"summaryLink",section);
    item.textContent=amount+" "+title;item.title="查看"+item.textContent;
    list.append(item);
  }
  if(!list.childElementCount)list.textContent="等待项目内容";
  return list;
}
function matchingPapers(group,q){
  return q&&!matchesTerms(q,group.name)?group.papers.filter(d=>matchesTerms(q,group.name,d.name,d.prefix+d.file,d.prefix+(d.pdf||""))):[];
}
function row(x,q){
  const n=el("article","entry projectEntry");n.dataset.id=x.id;
  const title=el("div","colTitle"),info=el("div","entryText");
  const name=groupLink(x,"paperName");name.textContent=x.name;
  const matches=matchingPapers(x,q);
  const desc=view==="grid"?summaryLinks(x):el("div","metadata",groupSummary(x));desc.title=groupSummary(x);
  info.append(name,desc);
  const newer=x.papers.find(updated);
  const doc=matches.length?matches.find(d=>d.pdf):newer||reading(x),art=el("div","projectArt");
  if(matches.length){
    const hits=el("div","paperHits");
    for(const d of matches.slice(0,view==="grid"?3:1)){
      const target=d.pdf?link(d,"paperHit"):groupLink(x,"paperHit","papers");
      target.append(icon(d.pdf?"book":"pdf"),el("span","",d.name),icon(d.pdf?"external":"right"));
      hits.append(target);
    }
    if(matches.length>hits.childElementCount)hits.append(el("small","","另有 "+(matches.length-hits.childElementCount)+" 篇匹配"));
    info.append(hits);
  }
  if(newer){
    n.classList.add("hasUpdate");
    name.title+=" · 有新版";
  }
  const mark=el("span","folderMark");mark.append(icon("folder"));
  art.append(mark);
  if(view==="grid"){
    const front=cover(doc,"thumbnail",x);
    const enter=el("span","enterProject");enter.append(newer?"有新版":"打开项目",icon("right"));
    art.append(front,enter);
  }
  title.append(art,info);
  const stamp=el("div","colTime");
  const when=el("time","",timeText(x.updated));
  if(x.updated){
    when.dateTime=new Date(x.updated*1000).toISOString();
    when.title=new Date(x.updated*1000).toLocaleString("zh-CN");
  }
  stamp.append(when);
  if(doc){
    const quick=link(doc,"quickRead");
    const page=pageFor(doc);
    quick.append(icon("book"),updated(doc)?"阅读新版":page>1?"续读第 "+page+" 页":"打开 PDF");
    stamp.append(quick);
  }
  const state=el("div","colStatus");state.append(status(x));
  n.append(checkbox(x),title,state,stamp,groupTools(x));
  n.addEventListener("click",e=>{
    if(!e.target.closest("button,a,label,input")&&!window.getSelection()?.toString())name.click();
  });
  return n;
}
function selection(){
  const total=visible.length,n=chosen.size;
  $("selectAll").checked=!!n&&n===total;$("selectAll").indeterminate=!!n&&n<total;
  $("selectAll").disabled=!total;
  for(const node of all(active?".paperCard:has(.selectBox)":".entry")){
    const on=chosen.has(node.dataset.id);
    node.classList.toggle("chosen",on);
    node.querySelector("input").checked=on;
  }
  $("batch").hidden=!n;
  $("batchPair").hidden=!active||n!==2;
  $("selected").textContent="已选 "+n+(active?" 篇":" 项");
  const archive=current!=="archived";
  $("batchMove").hidden=!organize||!!active;
  $("batchMove").replaceChildren(icon(archive?"archive":"restore"),archive?"归档":"恢复");
  const selected=visible.filter(x=>chosen.has(x.id)),totalPDF=active?selected.length:selected.reduce((sum,x)=>sum+x.pdfs,0);
  const images=selected.some(x=>x.freeImages);
  for(const b of [$("batchPDF"),$("batchAll")]){
    b.disabled=packing||(!totalPDF&&!(images&&b===$("batchAll")));
    b.title=b===$("batchAll")?"打包可用的 PDF、插图和题注":"仅打包已生成的 PDF";
  }
}
function render(){
  closeMenu();observe.disconnect();waiting.clear();
  // Release abandoned preview workers without cancelling covers reused by this render.
  if(busy.size)queueMicrotask(()=>{
    const remain=new Set(all(".cover[data-key]").map(node=>node.dataset.key));
    for(const [key,controller] of busy)if(!remain.has(key))controller.abort();
  });
  const q=$("filter").value.trim().toLocaleLowerCase();
  const activeItems=items.filter(x=>!x.archived);
  const groups={all:activeItems,updates:activeItems.filter(hasUpdate),starred:activeItems.filter(x=>x.starred),archived:items.filter(x=>x.archived)};
  for(const b of all("[data-filter]")){
    if(b.dataset.filter==="updates")b.hidden=!groups.updates.length&&current!=="updates";
    b.querySelector("small").textContent=groups[b.dataset.filter].length;
    b.setAttribute("aria-current",!active&&b.dataset.filter===current?"page":"false");
  }
  const recentIds=[...new Set([...visits(),...recent().map(id=>documentsById.get(id)?.groupId)])];
  const last=recentIds.map(id=>activeItems.find(x=>x.id===id)).filter(Boolean);
  $("recents").hidden=!last.length;
  $("recentList").replaceChildren(...last.slice(0,5).map(x=>{
    const a=groupLink(x,"recent");a.append(icon("folder"),el("span","",x.name));
    if(x.id===active)a.setAttribute("aria-current","page");
    return a;
  }));
  $("shelfPage").hidden=!!active;
  $("projectSpace").hidden=!active;
  document.body.classList.toggle("inProject",!!active);
  const placeholder=active?"搜索项目内的文件、图表题注":"搜索项目或文件名";
  $("filter").placeholder=placeholder;$("filter").setAttribute("aria-label",placeholder);
  if(active){
    const project=items.find(x=>x.id===active);
    space.render(project,detail?.project.id===active?detail:null,tab,q,current,scope);
    const cards=new Set(all(".paperCard:has(.selectBox)").map(c=>c.dataset.id));
    visible=project?.papers.filter(d=>cards.has(d.id))||[];
    for(const id of chosen)if(!cards.has(id))chosen.delete(id);
    selection();picker.refresh();
    if(project&&detail&&detail.project.id===active){
      const args=new URLSearchParams(location.hash.slice(1));
      if(args.has("compare")){
        const pair=args.get("compare").split(",");
        args.delete("compare");
        history.replaceState(null,"",location.pathname+"#"+args);
        if(pair.length===2&&new Set(pair).size===2&&pair.every(id=>project.papers.some(d=>d.id===id&&d.pdf)))space.compare(pair);
        else toast("对照中的文稿暂不可用");
      }
    }
    return;
  }
  space.clear();
  $("headingText").textContent=q?"搜索结果":filters[current];
  document.title=filters[current]+" · texview";
  for(const b of all("[data-view].square"))b.setAttribute("aria-pressed",String(b.dataset.view===view));
  $("shelf").dataset.view=view;
  visible=groups[current].filter(x=>!q||matchesTerms(q,x.name)||matchingPapers(x,q).length);
  const order=$("sort").value;
  const rank=x=>order==="visited"?-recentIds.indexOf(x.id):order==="added"?x.added:x.updated||x.added;
  const score=x=>order==="visited"&&!recentIds.includes(x.id)?-1000:rank(x);
  visible.sort((a,b)=>(order==="name"?0:score(b)-score(a))||byName.compare(a.name,b.name));
  const candidates=current==="all"&&!q?activeItems.filter(x=>x.available).flatMap(g=>g.papers).filter(d=>d.pdf):[];
  const lastRead=recentPaper(candidates);
  const next=lastRead||candidates.sort((a,b)=>Number(a.discovered)-Number(b.discovered)||b.updated-a.updated)[0];
  feature(next&&activeItems.find(g=>g.id===next.groupId),next,!!lastRead);
  $("count").textContent=visible.length;
  const check=$("allCheck");
  if(view==="grid")$("heading").insertBefore(check,$("sortBox"));
  else $("headings").prepend(check);
  check.hidden=$("footerHint").hidden=!visible.length;
  $("headings").hidden=!visible.length||view==="grid";
  $("emptyShelf").hidden=!!visible.length;
  $("items").replaceChildren(...visible.map(x=>row(x,q)));
  if(!visible.length){
    const title=q?"没有匹配的项目":current==="updates"?"已读文稿暂无新版":current==="archived"?"没有已归档的项目":current==="starred"?"还没有收藏的项目":"加入你的第一个项目";
    const prompt=q?"试试项目名或 PDF 文件名。":current==="updates"?"在此浏览器读过的论文有新版时，对应项目会出现在这里。":current==="archived"?"归档只改变分类。需要时可以在这里恢复。":current==="starred"?"收藏常用的项目，下次直接在这里打开。":"让正在写论文的 Agent 加入当前项目，论文和图表就会出现在这里。";
    $("emptyShelf").replaceChildren(icon(q?"search":current==="archived"?"archive":current==="starred"?"star":"book"),el("h2","",title),el("p","",prompt));
    if(q)$("emptyShelf").append(button("清除搜索",()=>{$("filter").value="";render()},"plain"));
    else if(current==="all")$("emptyShelf").append(button("复制给 Agent 的指令",addPaper,"primary","plus"));
    else $("emptyShelf").append(button("查看全部项目",()=>go("all"),"plain","files"));
  }
  $("footerHint").textContent=current==="archived"?"归档只整理项目列表。原文件仍在原处，更新会继续同步。":current==="updates"?"仅标记本浏览器读过、之后有新版的文稿。":"勾选项目可批量下载 PDF 和插图";
  for(const id of chosen)if(!visible.some(x=>x.id===id))chosen.delete(id);
  selection();picker.refresh();
}
function closeMenu(){
  if(menuButton)menuButton.setAttribute("aria-expanded","false");
  $("options").hidden=true;menuButton=null;
}
function openMenu(x,trigger){
  const active=menuButton===trigger;
  closeMenu();if(active)return;
  menuButton=trigger;trigger.setAttribute("aria-expanded","true");
  const menu=$("options");menu.replaceChildren();
  function action(title,glyph,run){
    menu.append(button(title,()=>{closeMenu();run()},"",glyph));
  }
  const project=groupLink(x,"");project.target="_blank";project.rel="noopener";
  project.append(icon("external"),"新标签页打开项目");menu.append(project);
  action("复制项目链接","link",()=>copyProject(x));
  if(x.pdfs===1)menu.append(download(x.papers.find(d=>d.pdf),false));
  if(x.pdfs>1)action("打包全部 PDF","download",()=>bundle([x],"pdf"));
  if(x.pdfs||x.freeImages)action("下载 PDF 与插图 ZIP","package",()=>bundle([x],"figures"));
  if(x.figures||x.tables){
    const gallery=groupLink(x,"",x.figures?"figures":"tables");gallery.append(icon("picture"),"查看图表");menu.append(gallery);
  }
  if(organize){
    if(menu.childElementCount)menu.append(el("hr"));
    action("修改显示名称","note",()=>rename(x));
    action(x.archived?"恢复项目":"归档项目",x.archived?"restore":"archive",()=>change(x.archived?"restore":"archive",[x.id]));
  }
  if(!menu.childElementCount)menu.append(el("p","muted","请让 Agent 重新加入项目"));
  menu.hidden=false;
  const r=trigger.getBoundingClientRect(),height=menu.offsetHeight;
  menu.style.left=Math.max(8,Math.min(innerWidth-8,r.right)-menu.offsetWidth)+"px";
  menu.style.top=Math.max(8,r.bottom+height+14>innerHeight?r.top-height-5:r.bottom+5)+"px";
  menu.querySelector("a,button")?.focus({preventScroll:true});
}
function modal(title,...nodes){
  closeMenu();
  $("sheetTitle").textContent=title;
  $("details").replaceChildren(...nodes);
  $("details").onsubmit=e=>e.preventDefault();
  $("sheet").showModal();
}
function addPaper(){
  const code=el("textarea");
  code.readOnly=true;code.rows=4;code.setAttribute("aria-label","发给 Agent 的指令");
  const prompts={
    current:["整个项目","当前写作项目","请先核实目录范围并避开私人资料。使用 add . --project，展示 PDF、图片、Markdown 和 CSV。有主稿时一并指定主稿和 PDF，保留图表题注"],
    tex:["LaTeX","当前 LaTeX 主稿","用 --main 指定主稿和引用的图表，按需用 --pdf 指定编译产物"],
    word:["Word","当前 Word 文稿","用 --docx 读取图表，用 --pdf 指定已导出的 PDF"],
    pdf:["仅 PDF","当前论文的 PDF","只登记这一个 PDF 文件"]
  };
  let kind="current";
  const modes=el("div","addModes"),filename=el("input"),location=el("label","addLocation");
  modes.setAttribute("role","group");modes.setAttribute("aria-label","添加哪类论文");
  filename.type="text";filename.autocomplete="off";filename.maxLength=600;filename.spellcheck=false;
  location.append("文件名或服务器路径（可选）",filename);
  function refresh(){
    const name=kind==="current"?"":filename.value.trim();
    const target=name?("文件 "+JSON.stringify(name)):prompts[kind][1];
    code.value="用 texview 把"+target+"加入我的项目库，"+prompts[kind][2]+"。"+(kind==="current"?"":"请用 add 登记，")+"不要另开服务。";
    code.rows=Math.min(7,Math.max(3,Math.ceil(code.value.length/23)));
  }
  function choose(key){
    kind=key;
    for(const b of modes.children)b.setAttribute("aria-pressed",String(b.dataset.kind===key));
    location.hidden=key==="current";
    filename.placeholder={tex:"例如 main.tex",word:"例如 manuscript.docx",pdf:"例如 build/paper.pdf"}[key]||"";
    filename.value="";refresh();
  }
  for(const [key,[title]] of Object.entries(prompts)){
    const b=button(title,()=>choose(key));
    b.dataset.kind=key;modes.append(b);
  }
  choose(kind);filename.oninput=refresh;
  const copy=button("复制给 Agent",async()=>{
    try{
      if(!navigator.clipboard?.writeText)throw new Error();
      await navigator.clipboard.writeText(code.value);
    }catch{
      code.focus();code.select();
      if(!document.execCommand("copy")){copy.textContent="已选中，请手动复制";return}
    }
    $("sheet").close();toast("已复制，粘贴给另一篇论文所在项目的 Agent 即可");
  },"primary","copy");
  modal("添加项目",el("p","","把指令发给项目里的 Agent。同一目录的文稿会合并在一张项目卡里。"),modes,location,code,copy,
        el("p","fine","请使用同一台服务器、同一个 Linux 账户。登记后约 3 秒自动出现，后续更新 PDF 无需再添加。"));
  copy.focus();
}
function rename(x){
  const input=el("input");input.value=x.name;input.maxLength=120;input.required=true;
  input.setAttribute("aria-label","项目显示名称");
  const save=button("保存",null,"primary","check");save.type="submit";
  modal("修改显示名称",input,el("p","","只修改项目库里的名称，原文件名保持不变。"),save);
  input.focus();input.select();
  $("details").onsubmit=e=>{
    e.preventDefault();
    if(!input.value.trim()){input.focus();return}
    $("sheet").close();change("rename",[x.id],input.value.trim());
  };
}
async function change(action,ids,name){
  if(editing||!organize||!ids.length)return;
  editing=true;
  try{
    const body={action,ids,scope:"project"};
    if(name)body.name=name;
    await api("/api/library",body,csrf);
    if(["archive","restore"].includes(action))chosen.clear();
    await sync(true);
    const undo={archive:"restore",restore:"archive"}[action];
    if(undo)toast((action==="archive"?"已归档 ":"已恢复 ")+ids.length+" 个项目","撤销",()=>change(undo,ids));
    if(action==="rename")toast("已更新显示名称");
  }catch(err){fail(err);sync(true)}
  finally{editing=false}
}
async function bundle(rows,mode){
  if(packing||!rows.length)return;
  const papers=!rows[0].papers;
  if(rows.length>30||(!papers&&rows.reduce((sum,x)=>sum+x.pdfs,0)>30)){toast("一次最多打包 30 个项目、30 份 PDF，请减少选择或逐篇下载");return}
  packing=true;selection();
  toast("正在打包 "+rows.length+(papers?" 篇文稿…":" 个项目的可用文件…"),null,null,0);
  try{
    const ids=rows.map(x=>x.id).join(",");
    const params=papers?{ids,v:rows.map(x=>x.v).join(","),mode}:{projects:ids,mode};
    const res=await fetch("/api/bundle?"+qs(params),{cache:"no-store"});
    if(!res.ok)throw new Error((await res.json().catch(()=>({}))).error||"下载失败，请刷新后重试");
    const a=el("a");
    a.href=URL.createObjectURL(await res.blob());
    const name=res.headers.get("Content-Disposition")?.match(/filename\*=UTF-8''(.+)$/i);
    a.download=name?decodeURIComponent(name[1]):"texview.zip";
    document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(a.href),60000);
    toast("已开始下载 "+a.download);
  }catch(err){fail(err)}
  finally{packing=false;selection()}
}
function go(sectionName){
  if(active||sectionName!==current){location.hash=sectionName;navigate();return}
  $("filter").value="";chosen.clear();render();document.querySelector("main").scrollTop=0;
}
function navigate(){
  const r=route(),scroll=document.querySelector("main");
  if(r.section===current&&r.project===active&&r.tab===tab&&r.paper===scope)return;
  if(!active&&r.project){previousSearch=$("filter").value;previousScroll=scroll.scrollTop}
  const leaving=!!active&&!r.project;
  const restore=leaving&&r.section===current;
  const different=active!==r.project;
  if(different||current!==r.section)$("filter").value=restore?previousSearch:"";
  current=r.section;active=r.project;tab=r.tab;scope=r.paper;
  if(different){detail=null;space.clear()}
  chosen.clear();
  if(seen)render();
  scroll.scrollTop=restore?previousScroll:0;
  if(active&&different)sync(true);
}
function theme(){
  const dark=document.documentElement.dataset.theme==="dark";
  label($("appearance"),dark?"切换到浅色":"切换到深色").replaceChildren(icon(dark?"sun":"moon"));
}
function connection(ok){
  $("connection").className=ok?"online":"offline";
  $("connection").lastElementChild.textContent=ok?"自动同步":"正在重连";
}
async function sync(force=false){
  const id=++pollId;
  clearTimeout(timer);
  if(force)$("sync").classList.add("working");
  try{
    const state=force||!seen?null:await api("/api/state");
    if(id!==pollId)return;
    const visitState=viewState();
    if(state&&state.h===etag&&state.csrf===csrf&&(!active||detail?.project.id===active)){
      if(visitState!==previousVisits&&!menuButton&&!document.hidden){previousVisits=visitState;render()}
      for(const when of all("#items time")){
        const stamp=Date.parse(when.dateTime);
        if(stamp)when.textContent=timeText(stamp/1000);
      }
    }else{
      const projectId=active;
      const res=await api("/api/library");
      if(id!==pollId)return;
      const found=projectId&&res.projects.some(x=>x.id===projectId);
      const data=found?await api("/api/project?"+qs({id:projectId})):null;
      if(id!==pollId)return;
      const incoming=seen?res.projects.filter(x=>!x.archived&&!items.some(y=>x.id===y.id)):[];
      documentsById=new Map(res.items.map(d=>[d.id,d]));
      items=res.projects.map(p=>{
        const papers=p.ids.map(k=>documentsById.get(k)).filter(Boolean)
          .sort((a,b)=>Number(a.discovered)-Number(b.discovered)||(b.updated||0)-(a.updated||0)||byName.compare(a.name,b.name));
        const group={...p,papers,freeImages:p.figures-papers.reduce((n,d)=>n+d.figures,0)};
        group.status=groupStatus(group);
        return group;
      });
      if(found&&active===projectId){
        detail=data;
        if(visits()[0]!==active)store("recentProjects",[active,...visits().filter(k=>k!==active)].slice(0,30));
      }else detail=null;
      csrf=res.csrf;organize=res.organize;etag=res.h;
      site=!!res.site;canOrganize=!!res.canOrganize;
      $("rights").textContent=organize?"可整理项目清单":canOrganize?"只读 · 可切换整理权限":"仅可查看与下载";
      $("account").classList.toggle("organizer",canOrganize&&organize);
      label($("account"),canOrganize?(organize?"切回只读或退出登录":"开启整理权限或退出登录"):"访问权限与退出登录");
      seen=true;render();previousVisits=viewState();
      if(incoming.length&&!editing){
        toast(incoming.length===1?"已加入 · "+incoming[0].name:"已加入 "+incoming.length+" 个项目","查看",()=>{
          if(incoming.length===1)location.hash=projectURL(incoming[0]);
          else go("all");
        });
      }
    }
    connection(true);$("failure").hidden=true;
  }catch(err){
    if(id!==pollId)return;
    connection(false);
    $("failure").hidden=false;
    $("failure").textContent=err.message.includes("项目库")?err.message:
      site?"暂时无法连接私人论文库。请检查局域网连接，恢复后会自动同步。":"连接暂时中断，请检查网络或启动器。恢复后会自动同步。";
    if(!seen)$("emptyShelf").replaceChildren(button("重试",()=>sync(true),"plain","refresh"));
  }finally{
    if(id===pollId){$("sync").classList.remove("working");timer=setTimeout(()=>sync(),3000)}
  }
}
$("account").onclick=()=>{
  const parts=[
    el("p","",organize?"可查看和下载论文，也可收藏、改名和归档。":"可查看和下载项目库中的论文与图表。")
  ];
  const wasOrganizer=organize;
  const access=el("input"),error=el("p","accessError");
  const toggle=button(wasOrganizer?"切回只读":"开启整理权限",null,"primary","shield");
  if(canOrganize){
    toggle.type="submit";toggle.id="switchAccess";
    if(!wasOrganizer){
      const field=el("label","accessLabel","整理口令");
      access.type="password";access.id="organizerToken";access.required=true;
      access.placeholder="输入整理口令，即可收藏、改名和归档";
      access.autocomplete="off";access.maxLength=128;access.spellcheck=false;
      field.append(access);parts.push(field);
    }
    error.hidden=true;error.setAttribute("role","alert");
    parts.push(error,toggle);
  }
  parts.push(el("p","fine","论文原文件始终只读。阅读进度和审阅意见保存在当前浏览器中。"),
    button("退出登录",async()=>{
      $("sheet").close();
      try{await api("/api/logout",{},csrf);location.replace("/")}catch(err){fail(err)}
    },"plain","user"));
  modal(site?(wasOrganizer?"私人论文库 · 整理":"私人论文库 · 只读"):"项目库权限",...parts);
  if(!canOrganize)return;
  $("sheet").addEventListener("close",()=>{access.value=""},{once:true});
  $("details").onsubmit=async event=>{
    event.preventDefault();
    if(toggle.disabled)return;
    if(wasOrganizer!==organize){$("sheet").close();toast("权限已在其他标签页中更新");return}
    toggle.disabled=true;error.hidden=true;
    const body=wasOrganizer?{role:"read"}:{role:"organizer",token:access.value};
    access.value="";
    try{
      await api("/api/library/access",body,csrf);
      if(toggle.isConnected)$("sheet").close();
      await sync(true);
      toast(wasOrganizer?"已切回只读":"已开启整理权限，论文原文件仍只读");
    }catch(err){
      error.textContent=err.message;error.hidden=false;access.focus();
    }finally{toggle.disabled=false}
  };
  if(!wasOrganizer)access.focus();
};
$("addPaper").onclick=addPaper;
$("sync").onclick=()=>sync(true);
$("appearance").onclick=()=>{
  const root=document.documentElement;
  root.dataset.theme=root.dataset.theme==="dark"?"light":"dark";
  store("theme",root.dataset.theme);theme();
};
$("cancel").onclick=()=>$("sheet").close();
$("filter").oninput=()=>{chosen.clear();render();document.querySelector("main").scrollTop=0};
$("sort").onchange=()=>{store("library.sort",$("sort").value);render()};
$("selectAll").onchange=()=>{
  chosen.clear();if($("selectAll").checked)for(const x of visible)chosen.add(x.id);
  selection();
};
$("clear").onclick=()=>{chosen.clear();selection()};
$("batchMove").onclick=()=>change(current==="archived"?"restore":"archive",[...chosen]);
$("batchPDF").onclick=()=>bundle(visible.filter(x=>chosen.has(x.id)),"pdf");
$("batchAll").onclick=()=>bundle(visible.filter(x=>chosen.has(x.id)),"figures");
for(const b of all("[data-filter]"))b.onclick=()=>go(b.dataset.filter);
for(const b of all("[data-view].square"))b.onclick=()=>{view=b.dataset.view;store("library.view",view);render()};
window.addEventListener("hashchange",navigate);
window.addEventListener("resize",closeMenu);
document.addEventListener("scroll",e=>{if(!$("options").contains(e.target))closeMenu()},true);
document.addEventListener("click",e=>{if(!menuButton?.contains(e.target))closeMenu()});
document.addEventListener("keydown",e=>{
  if(e.isComposing||document.querySelector("dialog[open]"))return;
  if(e.key==="Escape"){
    if(menuButton){menuButton.focus();closeMenu()}
    else if($("filter").value){$("filter").value="";render()}
    else{chosen.clear();selection()}
  }
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){
    e.preventDefault();picker.open();
  }else if(e.key==="/"&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&!e.target.closest?.("input,textarea,select")){
    e.preventDefault();$("filter").focus();$("filter").select();
  }
});
document.addEventListener("visibilitychange",()=>{if(!document.hidden)sync()});
window.addEventListener("storage",e=>{
  if(e.key==="texview.2.theme"){document.documentElement.dataset.theme=store("theme");theme()}
  if(e.key?.startsWith("texview.2.viewed:")||!e.key)viewedChanges++;
  // Multiple changes from one reader tab are a single local UI update.
  if(!e.key||e.key==="texview.2.recentPapers"||e.key?.startsWith("texview.2.viewed:")||(!active&&e.key==="texview.2.recentProjects")){
    clearTimeout(storageTimer);
    storageTimer=setTimeout(()=>{
      if(seen&&!document.hidden&&!menuButton&&viewState()!==previousVisits){previousVisits=viewState();render()}
    },90);
  }
});
const space=projectSpace({link,cover,pages,checkbox,groupTools,groupSummary,projectURL,figures,reading,pageFor,
  download,status,timeText,render,filters,addPaper,bundle});
const picker=quickOpen(()=>{
  const g=items.find(x=>x.id===active);
  const actions=[
    {name:"添加项目",glyph:"plus",run:addPaper},
    {name:"查看全部项目",glyph:"files",run:()=>go("all")},
    {name:"上次阅读后有更新",glyph:"layers",run:()=>go("updates")},
    {name:"已收藏",glyph:"star",run:()=>go("starred")},
    {name:"已归档",glyph:"archive",run:()=>go("archived")},
    {name:"切换明暗主题",glyph:"moon",run:()=>$("appearance").click()},
    {name:"立即刷新",glyph:"refresh",run:()=>sync(true)}
  ];
  if(g)actions.unshift({name:"复制项目链接",glyph:"link",run:()=>copyProject(g)});
  if(g?.pdfs>1)actions.unshift({name:"对照阅读",glyph:"columns",run:()=>space.compare([...chosen])});
  return {projects:items,active,projectURL,actions,assets:space.search};
});
function sidebar(mini){
  document.body.classList.toggle("compactRail",mini);
  label($("navToggle"),mini?"展开侧栏":"收起侧栏").setAttribute("aria-expanded",String(!mini));
}
sidebar(!!store("library.compact"));
$("navToggle").onclick=()=>{
  const mini=!document.body.classList.contains("compactRail");
  sidebar(mini);store("library.compact",mini);
};
$("batchPair").onclick=()=>space.compare([...chosen]);
theme();sync(true);
