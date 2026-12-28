import {$,api,base,button,el,fail,fileUrl,icon,initIcons,label,qs,size,store,toast} from "./common.js";
initIcons();
const filters={all:"全部项目",starred:"已收藏",archived:"已归档"};
const states={ready:"可阅读",pending:"正在写入",missing:"等待 PDF",scanning:"同步中",stale:"待更新",ambiguous:"待选 PDF",unavailable:"目录不可用"};
const byName=new Intl.Collator("zh-CN",{numeric:true,sensitivity:"base"});
const all=selector=>Array.from(document.querySelectorAll(selector));
const pageFor=x=>Number(store("read:"+x.docId)?.page)||0;
const recent=()=>{const list=store("recentPapers");return Array.isArray(list)?list:[]};
const section=()=>Object.hasOwn(filters,location.hash.slice(1))?location.hash.slice(1):"all";
const chosen=new Set();
let items=[],visible=[],current=section(),view=store("library.view")==="grid"?"grid":"list";
let site=false,canOrganize=false;
let organize=false,csrf="",etag="",seen=false,packing=false,editing=false,menuButton=null;
let pollId=0,timer,previousVisits="";
$("sort").value=store("library.sort")||"updated";
if(!$("sort").value)$("sort").value="updated";
if(/Mac/.test(navigator.platform))$("keyHint").textContent="⌘ K";
function accessURL(x,hash=""){return "/?"+qs({p:x.id})+hash}
function link(x,cls,hash=""){
  const a=el("a",cls);
  a.href=accessURL(x,hash);a.target="_blank";a.rel="noopener";
  a.title=(hash?"打开图表 · ":"新标签页打开 · ")+x.name;
  return a;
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
const thumbs=new Map(),waiting=new Map(),busy=new Set();
const observe=new IntersectionObserver(entries=>{
  for(const entry of entries){
    const node=entry.target;
    if(entry.isIntersecting&&node.isConnected)waiting.set(node,node.paper);
    else waiting.delete(node);
  }
  draw();
},{rootMargin:"120px"});
function cover(x,cls){
  const a=link(x,"cover "+cls);
  a.setAttribute("aria-label","打开 "+x.name);a.tabIndex=-1;
  a.append(icon("pdf"));
  if(x.pdf){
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
}
function draw(){
  for(const [node,x] of waiting){
    if(busy.size>=2)break;
    const key=node.dataset.key;
    if(!node.isConnected){waiting.delete(node);continue}
    if(busy.has(key))continue;
    waiting.delete(node);
    if(thumbs.has(key)){paint(node,thumbs.get(key));continue}
    busy.add(key);
    drawOne(x,key).finally(()=>{busy.delete(key);draw()});
  }
}
async function drawOne(x,key){
  const controller=new AbortController();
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
function feature(x,resume){
  const area=$("featured");
  area.replaceChildren();area.hidden=!x;
  if(!x)return;
  const box=el("div","spot");
  const caption=el("div","sectionName");
  caption.append(icon(resume?"history":"book"),resume?"继续阅读":"最近更新");
  if(x.status==="stale")caption.append(status(x));
  const name=link(x,"bigName");name.textContent=x.name;
  const meta=el("div","metadata");
  meta.append(el("span","filename",base(x.pdf)),pages(x),el("span","",size(x.size)));
  const actions=el("div","spotActions"),read=link(x,"read");
  const page=pageFor(x);
  read.append(page>1?"继续读第 "+page+" 页":"打开论文",icon("external"));
  actions.append(read);
  if(x.figures||x.tables)actions.append(figures(x,"spotFigures"));
  box.append(caption,name,meta,actions);
  area.append(cover(x,"heroCover"),box);
}
function checkbox(x){
  const box=el("label","selectBox");
  const check=el("input");check.type="checkbox";check.checked=chosen.has(x.id);
  check.setAttribute("aria-label","选择 "+x.name);
  check.onchange=()=>{check.checked?chosen.add(x.id):chosen.delete(x.id);selection()};
  box.append(check);return box;
}
function row(x){
  const n=el("article","entry");
  n.dataset.id=x.id;
  const title=el("div","colTitle"),info=el("div","entryText");
  const name=x.status==="unavailable"?el("span","paperName"):link(x,"paperName");
  name.textContent=x.name;
  const desc=el("div","metadata");
  const file=el("span","filename",base(x.pdf||x.file));file.title=x.pdf||x.file;
  desc.append(file);
  if(x.pdf)desc.append(pages(x));
  if(x.figures||x.tables)desc.append(figures(x));
  info.append(name,desc);
  title.append(cover(x,"thumbnail"),info);
  const tools=el("div","colTools");
  if(organize){
    const star=label(button("",()=>change(x.starred?"unstar":"star",[x.id]),"square star","star"),x.starred?"取消收藏":"收藏");
    star.setAttribute("aria-pressed",String(x.starred));tools.append(star);
  }else if(x.starred){const saved=label(el("span","saved"),"已收藏");saved.append(icon("star"));tools.append(saved)}
  if(x.pdf)tools.append(download(x,true));
  const more=label(button("",()=>openMenu(x,more),"square more","more"),"更多操作 · "+x.name);
  more.setAttribute("aria-expanded","false");tools.append(more);
  const stamp=el("div","colTime");
  const when=el("time","",timeText(x.updated));
  if(x.updated){
    when.dateTime=new Date(x.updated*1000).toISOString();
    when.title=new Date(x.updated*1000).toLocaleString("zh-CN");
  }
  stamp.append(when);
  if(x.pdf)stamp.append(el("small","",size(x.size)));
  const state=el("div","colStatus");state.append(status(x));
  n.append(checkbox(x),title,state,stamp,tools);
  return n;
}
function selection(){
  const total=visible.length,n=chosen.size;
  $("selectAll").checked=!!n&&n===total;$("selectAll").indeterminate=!!n&&n<total;
  $("selectAll").disabled=!total;
  for(const node of all(".entry")){
    const on=chosen.has(node.dataset.id);
    node.classList.toggle("chosen",on);
    node.querySelector("input").checked=on;
  }
  $("batch").hidden=!n;
  $("selected").textContent="已选 "+n+" 项";
  const archive=current!=="archived";
  $("batchMove").hidden=!organize;
  $("batchMove").replaceChildren(icon(archive?"archive":"restore"),archive?"归档":"恢复");
  const downloadable=visible.filter(x=>chosen.has(x.id)&&x.pdf).length;
  for(const b of [$("batchPDF"),$("batchAll")]){
    b.disabled=packing||!downloadable||downloadable<n;
    b.title=downloadable<n?"所选论文有尚未生成的 PDF，请先取消选择":b===$("batchAll")?"打包 PDF、插图和题注":"仅打包 PDF";
  }
}
function render(){
  closeMenu();observe.disconnect();waiting.clear();
  const visits=recent(),q=$("filter").value.trim().toLocaleLowerCase();
  const active=items.filter(x=>!x.archived);
  const groups={all:active,starred:active.filter(x=>x.starred),archived:items.filter(x=>x.archived)};
  for(const b of all("[data-filter]")){
    b.querySelector("small").textContent=groups[b.dataset.filter].length;
    b.setAttribute("aria-current",b.dataset.filter===current?"page":"false");
  }
  const last=visits.map(id=>active.find(x=>x.id===id&&x.pdf)).filter(Boolean);
  $("recents").hidden=!last.length;
  $("recentList").replaceChildren(...last.slice(0,5).map(x=>{
    const a=link(x,"recent");a.append(icon("pdf"),el("span","",x.name));return a;
  }));
  $("headingText").textContent=q?"搜索结果":filters[current];
  document.title=filters[current]+" · texview";
  for(const b of all("[data-view].square"))b.setAttribute("aria-pressed",String(b.dataset.view===view));
  $("shelf").dataset.view=view;
  visible=groups[current].filter(x=>[x.name,x.file,x.pdf].filter(Boolean).some(v=>v.toLocaleLowerCase().includes(q)));
  const order=$("sort").value;
  const rank=x=>order==="visited"?-visits.indexOf(x.id):order==="added"?x.added:x.updated||x.added;
  const score=x=>order==="visited"&&!visits.includes(x.id)?-1000:rank(x);
  visible.sort((a,b)=>(order==="name"?0:score(b)-score(a))||byName.compare(a.name,b.name));
  const latest=visible.filter(x=>x.pdf).sort((a,b)=>b.updated-a.updated)[0];
  const featured=current==="all"&&!q&&view==="list"&&(last[0]||latest);
  feature(featured,!!last[0]);
  $("count").textContent=visible.length;
  $("headings").hidden=$("footerHint").hidden=!visible.length;
  $("emptyShelf").hidden=!!visible.length;
  $("items").replaceChildren(...visible.map(row));
  if(!visible.length){
    const title=q?"没有匹配的项目":current==="archived"?"没有已归档的论文":current==="starred"?"还没有收藏的项目":"把你的第一篇论文放进来";
    const prompt=q?"试试项目名或 PDF 文件名。":current==="archived"?"归档只改变分类。需要时可以在这里恢复。":current==="starred"?"收藏常读的论文，下次直接在这里打开。":"让正在写论文的 Agent 加入当前项目，论文和图表就会出现在这里。";
    $("emptyShelf").replaceChildren(icon(q?"search":current==="archived"?"archive":current==="starred"?"star":"book"),el("h2","",title),el("p","",prompt));
    if(q)$("emptyShelf").append(button("清除搜索",()=>{$("filter").value="";render()},"plain"));
    else if(current==="all")$("emptyShelf").append(button("复制给 Agent 的指令",addPaper,"primary","plus"));
    else $("emptyShelf").append(button("查看全部项目",()=>go("all"),"plain","files"));
  }
  $("footerHint").textContent=current==="archived"?"归档只整理项目列表。原文件仍在原处，更新会继续同步。":"点击项目在新标签页阅读 · 勾选多个项目可批量下载";
  for(const id of chosen)if(!visible.some(x=>x.id===id))chosen.delete(id);
  selection();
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
  if(x.status!=="unavailable"){
    const paper=link(x,"");paper.append(icon("external"),"在新标签页打开");menu.append(paper);
  }
  if(x.pdf){
    menu.append(download(x,false));
    action("下载 PDF 与图表 ZIP","package",()=>bundle([x],"figures"));
  }
  if(x.figures||x.tables){
    const gallery=link(x,"","#figures");gallery.append(icon("picture"),"查看图表");menu.append(gallery);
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
    current:["当前项目","当前正在写的论文","包含最新版 PDF 和图表"],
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
    code.value="用 texview 把"+target+"加入我的项目库，"+prompts[kind][2]+"。请用 add 登记，不要另开服务。";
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
  modal("添加项目",el("p","","切换到另一篇论文的项目，把以下指令发给那里的写作 Agent。"),modes,location,code,copy,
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
    const body={action,ids};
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
  if(rows.length>30){toast("每次最多打包 30 篇论文");return}
  packing=true;selection();
  toast("正在打包 "+rows.length+" 篇论文…",null,null,0);
  try{
    const res=await fetch("/api/bundle?"+qs({ids:rows.map(x=>x.id).join(","),v:rows.map(x=>x.v).join(","),mode}),{cache:"no-store"});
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
  if(sectionName!==current)location.hash=sectionName;
  $("filter").value="";chosen.clear();current=sectionName;
  render();document.querySelector("main").scrollTop=0;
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
    const visits=JSON.stringify(recent().map(k=>[k,pageFor(items.find(x=>x.id===k)||{})]));
    if(state&&state.h===etag&&state.csrf===csrf){
      if(visits!==previousVisits){previousVisits=visits;render()}
      for(const x of items){
        const when=$("items").querySelector('[data-id="'+x.id+'"] time');
        if(when)when.textContent=timeText(x.updated);
      }
    }else{
      const res=await api("/api/library");
      if(id!==pollId)return;
      const incoming=seen?res.items.filter(x=>!x.archived&&!items.some(y=>x.id===y.id)):[];
      items=res.items;csrf=res.csrf;organize=res.organize;etag=res.h;
      site=!!res.site;canOrganize=!!res.canOrganize;
      $("rights").textContent=organize?"可整理项目清单":canOrganize?"只读 · 可切换整理权限":"仅可查看与下载";
      $("account").classList.toggle("organizer",canOrganize&&organize);
      label($("account"),canOrganize?(organize?"切回只读或退出登录":"开启整理权限或退出登录"):"访问权限与退出登录");
      seen=true;render();previousVisits=visits;
      if(incoming.length&&!editing){
        toast(incoming.length===1?"已加入 · "+incoming[0].name:"已加入 "+incoming.length+" 个项目","查看",()=>go("all"));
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
$("filter").oninput=()=>{chosen.clear();render()};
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
window.addEventListener("hashchange",()=>{if(section()!==current)go(section())});
window.addEventListener("resize",closeMenu);
document.addEventListener("scroll",e=>{if(!$("options").contains(e.target))closeMenu()},true);
document.addEventListener("click",e=>{if(!menuButton?.contains(e.target))closeMenu()});
document.addEventListener("keydown",e=>{
  if($("sheet").open)return;
  if(e.key==="Escape"){
    if(menuButton){menuButton.focus();closeMenu()}
    else if($("filter").value){$("filter").value="";render()}
    else{chosen.clear();selection()}
  }
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){
    e.preventDefault();$("filter").focus();$("filter").select();
  }
});
document.addEventListener("visibilitychange",()=>{if(!document.hidden)sync()});
window.addEventListener("storage",e=>{
  if(e.key==="texview.2.theme"){document.documentElement.dataset.theme=store("theme");theme()}
  if(e.key==="texview.2.recentPapers")sync();
});
theme();sync(true);
