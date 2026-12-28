import {T} from "./language.js";
// The project view only receives the server's publication list and opaque asset IDs.
// Source paths never become links to a filesystem or a remote Markdown resource.
import {$,api,base,button,el,icon,label,qs,size} from "./common.js";
import {matchesTerms as matches,paperOptions,paperPath,readingLabel,updated} from "./shelf-state.js";
import {figureNotes} from "./figure-notes.js";
import {parallelReading} from "./parallel.js";

const kinds={
  papers:["文稿","book"],figures:["插图","picture"],tables:["表格","table"],
  notes:["笔记","text"],data:["数据","grid"]
};
const typeOf=f=>({table:"tables",markdown:"notes",csv:"data"})[f.kind]||"figures";
const titleOf=f=>f.caption||f.label||base(f.path)||T("文中图表");
const directory=path=>path.includes("/")?path.slice(0,path.lastIndexOf("/")):"";
const format=f=>({table:T("表格"),inline:T("文中插图"),missing:T("图片缺失"),unsupported:T("文中查看")})[f.kind]||
  f.path.split(".").pop().toUpperCase();
const canDraw=f=>["image","pdf"].includes(f.kind);
const keyOf=f=>(f.paper||"")+":"+f.id;
const byDate=(a,b)=>b.mtime-a.mtime||a.path.localeCompare(b.path,"zh-CN",{numeric:true});
const urlOf=(group,f)=>f.paper?"/api/figure?"+qs({p:f.paper,m:f.main,id:f.id,v:f.v}):
  "/api/project/file?"+qs({project:group.id,id:f.id,v:f.v});

function markdown(text){
  // Only structural Markdown. HTML, links, remote images and code are inert text.
  const article=el("article","noteText");
  let code=null,list=null,paragraph=[],count=0;
  function flush(){
    if(paragraph.length)article.append(el("p","",paragraph.join("\n")));
    paragraph=[];list=null;
  }
  const lines=text.split(/\r?\n/);
  for(const line of lines){
    if(++count>4000)break;
    if(/^\s*```/.test(line)){
      flush();
      if(code)code=null;
      else {code=el("pre");article.append(code)}
      continue;
    }
    if(code){code.append(document.createTextNode(line+"\n"));continue}
    const heading=/^(#{1,6})\s+(.+)/.exec(line),bullet=/^\s*([-*+]|\d+\.)\s+(.+)/.exec(line);
    if(!line.trim()){flush();continue}
    if(heading){flush();article.append(el("h"+Math.min(4,heading[1].length+1),"",heading[2]));continue}
    if(bullet){
      const tag=bullet[1].endsWith(".")?"ol":"ul";
      if(list?.localName!==tag){flush();list=el(tag);article.append(list)}
      list.append(el("li","",bullet[2]));continue;
    }
    if(list)flush();
    if(line.startsWith("> ")){flush();article.append(el("blockquote","",line.slice(2)));continue}
    paragraph.push(line);
  }
  flush();
  if(!text)article.append(el("p","",T("笔记内容为空")));
  if(count>4000)article.append(el("small","",T("仅预览前 4,000 行。")));
  return article;
}
function csvTable(rows){
  const wrap=el("div","csvView"),tools=el("div","csvTools");
  const field=el("input"),summary=el("small");
  field.type="search";field.placeholder=T("筛选行");field.setAttribute("aria-label",T("筛选数据行"));
  if(!rows.length)return el("p","assetNotice",T("表格内容为空"));
  const box=el("div","csvScroll"),table=el("table");
  const columns=Math.max(...rows.map(row=>row.length));
  const tr=table.createTHead().insertRow();tr.append(el("th","","#"));
  for(let i=0;i<columns;i++)tr.append(el("th","",rows[0][i]||T("列 ")+(i+1)));
  const body=table.createTBody();
  for(let n=1;n<rows.length;n++){
    const tr=body.insertRow();
    tr.append(el("th","",n));
    for(let i=0;i<columns;i++)tr.append(el("td","",rows[n][i]||""));
  }
  function filter(){
    let count=0;
    const q=field.value.trim().toLocaleLowerCase();
    for(const [i,tr] of Array.from(body.rows).entries()){
      tr.hidden=!!q&&!rows[i+1].some(value=>String(value).toLocaleLowerCase().includes(q));
      if(!tr.hidden)count++;
    }
    summary.textContent=count+T(" 行 · ")+columns+T(" 列");
  }
  field.oninput=filter;filter();tools.append(field,summary);
  box.append(table);wrap.append(tools,box);
  return wrap;
}

function previews(){
  const notes=figureNotes();
  const dialog=$("assetPreview"),body=$("assetBody"),info=$("assetInfo"),actions=$("assetActions");
  let generation=null,focus=null,focusRevision="",images=[],group=null;
  const strip=$("assetStrip"),caption=$("assetCaption");
  const waiting=new Set(),live=new Map(),tiles=new Map();
  // Keep small canvases in this project only. A filter or progress update
  // can reuse them without re-fetching and re-rendering every illustration.
  const tileKey=f=>urlOf(group,f)+":"+(f.page||1);
  function paint(node,art){
    if(node.classList.contains("stripTile")||art.isConnected){
      const copy=el("canvas");
      const scale=node.classList.contains("stripTile")?Math.min(1,168/Math.max(art.width,art.height)):1;
      copy.width=Math.max(1,art.width*scale);copy.height=Math.max(1,art.height*scale);
      copy.getContext("2d").drawImage(art,0,0,copy.width,copy.height);
      node.replaceChildren(copy);
    }else node.replaceChildren(art);
  }
  const observer=new IntersectionObserver(entries=>{
    for(const e of entries){
      if(e.isIntersecting&&e.target.isConnected)waiting.add(e.target);
      else waiting.delete(e.target);
    }
    drawNext();
  },{rootMargin:"100px"});
  async function draw(node){
    const controller=new AbortController(),signal=controller.signal;
    live.set(node,controller);
    try{
      const {illustration}=await import("./figures.js");
      if(signal.aborted)return;
      const key=tileKey(node.item);
      if(tiles.has(key)){paint(node,tiles.get(key));return}
      const [art]=await illustration(node.item,urlOf(group,node.item),signal,false);
      if(signal.aborted)return;
      tiles.set(key,art);
      if(tiles.size>(innerWidth<=760?12:24))tiles.delete(tiles.keys().next().value);
      if(node.isConnected)paint(node,art);
    }catch{if(!signal.aborted)node.replaceChildren(icon("picture"),T("暂不可预览"))}
    finally{live.delete(node);drawNext()}
  }
  function drawNext(){
    for(const node of waiting){
      if(live.size>=3)break;
      waiting.delete(node);observer.unobserve(node);
      if(node.isConnected)draw(node);
    }
  }
  function stop(){
    observer.disconnect();waiting.clear();
    for(const c of live.values())c.abort();
  }
  function observe(node,item){
    node.item=item;
    const cached=tiles.get(tileKey(item));
    if(cached)paint(node,cached);
    else observer.observe(node);
  }
  function filmstrip(f){
    for(const node of strip.children){observer.unobserve(node);waiting.delete(node);live.get(node)?.abort()}
    strip.replaceChildren();
    const index=f?images.findIndex(x=>keyOf(x)===keyOf(f)):-1;
    strip.hidden=index<0||images.length<2;
    if(strip.hidden)return;
    const limit=7,first=Math.max(0,Math.min(index-3,images.length-limit));
    for(const [i,item] of images.slice(first,first+limit).entries()){
      const pick=label(button("",()=>show(item),"stripTile"),(i+first+1)+" · "+titleOf(item));
      pick.append(el("span","",first+i+1));
      if(index===i+first)pick.setAttribute("aria-current","true");
      strip.append(pick);observe(pick,item);
    }
  }
  function move(delta){
    const n=images.findIndex(f=>keyOf(f)===keyOf(focus));
    if(images[n+delta])show(images[n+delta]);
  }
  let origin=null,scroll=0;
  const main=document.querySelector("main");
  function dismiss(){
    const target=origin;
    origin=null;
    if(target){
      main.scrollTop=scroll;
      const card=Array.from(document.querySelectorAll(".assetCard")).find(c=>c.dataset.key===target);
      card?.focus({preventScroll:true});
    }
    generation?.abort();focus=null;filmstrip(null);caption.replaceChildren();caption.hidden=true;
    body.replaceChildren();actions.replaceChildren();info.replaceChildren();
  }
  async function show(f){
    generation?.abort();generation=new AbortController();
    const signal=generation.signal;
    focus=f;
    const version=group.papers.find(p=>p.id===f.paper)?.v;
    focusRevision=version;
    const url=urlOf(group,f),name=titleOf(f);
    const paper=group.papers.find(d=>d.id===f.paper);
    const heading=paper&&f.caption?paper.name:name;
    $("assetHeading").textContent=heading;$("assetHeading").title=heading;
    caption.textContent=f.caption||"";caption.hidden=!f.caption;
    const hadFocus=actions.contains(document.activeElement)||strip.contains(document.activeElement);
    filmstrip(f);
    body.className="";dialog.dataset.kind=f.kind;
    body.replaceChildren(el("p","assetNotice",T("正在读取…")));actions.replaceChildren();
    const meta=el("span","assetMeta");
    info.replaceChildren(meta);
    const describe=extra=>{
      meta.textContent=[f.path,extra,size(f.size)].filter(Boolean).join(" · ");
      meta.title=meta.textContent;
    };
    describe();
    if(canDraw(f)){
      const n=images.findIndex(x=>keyOf(x)===keyOf(f));
      if(n>=0&&images.length>1){
        const prev=label(button("",()=>move(-1),"square","left"),T("上一张"));
        const next=label(button("",()=>move(1),"square","right"),T("下一张"));
        prev.disabled=!n;next.disabled=n===images.length-1;
        actions.append(prev,el("small","",n+1+" / "+images.length),next);
      }
      const enlarge=label(button("",()=>{
        const zoom=body.classList.toggle("zoomed");
        enlarge.replaceChildren(icon(zoom?"shrink":"expand"));
        label(enlarge,zoom?T("适合窗口"):T("放大插图"));
      },"square","expand"),T("放大插图"));
      const save=label(el("a","square"),T("下载插图"));
      save.href=url;save.download=base(f.path);save.append(icon("download"));
      actions.append(enlarge,save);
      enlarge.id="assetZoom";
      if(f.paper){
        const go=el("a","openContext",T("在论文中查看"));go.target="_blank";go.rel="noopener";
        go.href="/?"+qs({p:f.paper})+"#"+qs({figure:f.id});go.append(icon("external"));info.append(go);
      }
    }
    if(!dialog.open){
      origin=keyOf(f);scroll=main.scrollTop;
      if(history.state?.asset!==origin)history.pushState({asset:origin},"",location.href);
      dialog.showModal();
    }
    else if(hadFocus)$("assetClose").focus({preventScroll:true});
    try{
      if(canDraw(f)){
        const {illustration}=await import("./figures.js");
        if(signal.aborted)return;
        const [art,dimensions]=await illustration(f,url,signal,true);
        if(signal.aborted)return;
        describe(dimensions);body.replaceChildren(art);
        notes.attach(group,f,paper,art,signal);
      }else{
        const data=await api(url);
        if(signal.aborted)return;
        body.replaceChildren(f.kind==="csv"?csvTable(data.rows):markdown(data.text));
        if(data.partial)info.append(el("small","limitNotice",T("文件较大，已截取部分内容")));
      }
      body.scrollTop=body.scrollLeft=0;
    }catch(e){
      if(!signal.aborted)body.replaceChildren(el("p","assetNotice",e.message||T("文件暂不可预览")));
    }
  }
  // A deliberate horizontal gesture changes the figure. Preserve zoom and panning.
  let start;
  body.addEventListener("touchstart",e=>{
    start=focus&&canDraw(focus)&&!body.classList.contains("zoomed")&&e.touches.length===1?
      [e.touches[0].clientX,e.touches[0].clientY]:null;
  },{passive:true});
  body.addEventListener("touchcancel",()=>start=null);
  body.addEventListener("touchend",e=>{
    if(!start||!e.changedTouches.length)return;
    const dx=e.changedTouches[0].clientX-start[0],dy=e.changedTouches[0].clientY-start[1];
    start=null;
    if(Math.abs(dx)>55&&Math.abs(dx)>Math.abs(dy)*1.8)move(dx<0?1:-1);
  },{passive:true});
  body.addEventListener("dblclick",e=>{
    if(e.target.matches("canvas,img"))$("assetZoom")?.click();
  });
  $("assetClose").onclick=()=>dialog.close();
  // One history entry per preview session, regardless of how many figures are viewed.
  window.addEventListener("popstate",e=>{
    if(dialog.open&&!e.state?.asset){dialog.close();dismiss()}
    else if(e.state?.asset&&!dialog.open){
      const tile=Array.from(document.querySelectorAll(".assetCard")).find(c=>c.dataset.key===e.state.asset);
      if(tile)tile.click();
      else history.replaceState(null,"",location.href);
    }
  });
  dialog.addEventListener("close",()=>{
    if(!dialog.open&&focus){
      dismiss();
      if(history.state?.asset)history.back();
    }
  });
  dialog.addEventListener("keydown",e=>{
    if(!focus||!canDraw(focus)||e.ctrlKey||e.metaKey||e.altKey)return;
    if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();move(e.key==="ArrowLeft"?-1:1)}
  });
  return {observe,show,stop,
    update(project,assets,catalog=assets){
      const prior=images;
      group=project;images=assets.filter(canDraw);
      if(dialog.open&&focus){
        const current=catalog.find(f=>keyOf(f)===keyOf(focus));
        if(!current)dialog.close();
        else{
          if(!images.some(f=>keyOf(f)===keyOf(focus))&&canDraw(focus))images=catalog.filter(canDraw);
          const changed=images.length!==prior.length||images.some((f,i)=>keyOf(f)!==keyOf(prior[i])||f.v!==prior[i].v);
          if(current.v!==focus.v||group.papers.find(p=>p.id===current.paper)?.v!==focusRevision||titleOf(current)!==titleOf(focus)||(changed&&canDraw(focus)))show(current);
          else if(canDraw(focus))filmstrip(current);
        }
      }
    },
    clear(){stop();tiles.clear();images=[];if(dialog.open)dialog.close()}
  };
}
export function projectSpace(ui){
  const host=$("projectSpace"),preview=previews(),pair=parallelReading();
  let subtree="",limit=48,previous="",model=null;
  function compare(selected=[]){
    if(!model)return;
    if(selected.length===2)pair.open(model.group,selected);
  }
  function search(q){
    if(!model)return [];
    const {byId,collection,group}=model,results=[];
    for(const item of collection){
      const doc=byId.get(item.paper);
      if(!matches(q,titleOf(item),item.path,item.label,doc?.name))continue;
      const row={key:"f"+keyOf(item),name:titleOf(item),note:doc?.name||item.path,glyph:kinds[typeOf(item)][1],
        hint:format(item)};
      if(canDraw(item)||!doc)row.run=()=>{preview.update(group,collection);preview.show(item)};
      else {row.href=paperPath(item.paper)+"#"+qs({figure:item.id});row.paper=true}
      results.push(row);
      if(results.length>=20)break;
    }
    return results;
  }
  function clear(){
    pair.close();model=null;preview.clear();host.replaceChildren();subtree="";limit=48;previous="";
  }
  function paper(d,multiple){
    const card=el("article","paperCard");card.dataset.id=d.id;
    const text=el("div","paperDetails"),title=ui.link(d,"paperName");
    const top=el("div","paperTop"),meta=el("div","paperMeta"),actions=el("div","paperActions");
    const path=d.prefix+(d.pdf||d.file),doc=el("div","paperPath",path);
    doc.title=path;
    title.textContent=d.name;
    const type=d.main?d.main.toLowerCase().endsWith(".docx")?"Word":"LaTeX":"PDF";
    top.append(el("small","paperType",type),ui.status(d));
    if(d.status!=="stale"&&updated(d))top.append(el("small","newEdition",T("有新版")));
    if(multiple&&d.pdf)top.append(ui.checkbox(d));
    if(d.pdf){
      const read=ui.link(d,"openPaper");
      read.append(readingLabel(d,{compact:true}),icon("external"));
      actions.append(read);
      meta.append(ui.pages(d),el("span","",size(d.size)),el("span","","PDF · "+ui.timeText(d.updated)));
    }
    if(d.figures||d.tables)actions.append(ui.figures(d));
    if(d.pdf)actions.append(label(button("",()=>ui.copyPaper(d),"square paperLink","link"),T("复制文稿直达链接 · ")+d.name),ui.download(d,true));
    if(!actions.childElementCount)actions.append(el("small","",T("生成 PDF 后会自动显示")));
    text.append(top,title,doc,meta,actions);
    card.append(ui.cover(d,"paperCover"),text);
    return card;
  }
  function entry(f,byId){
    const tab=typeOf(f),parent=byId.get(f.paper);
    const line=canDraw(f)||!parent?button("",()=>preview.show(f)):ui.link(parent,"","#"+qs({figure:f.id}));
    line.className="assetCard";line.dataset.id=f.id;line.dataset.key=keyOf(f);
    const heading=titleOf(f);
    const type=el("span","assetType",format(f));
    const meta=el("span","assetLabel");
    const title=el("span","assetName",heading);
    const path=parent?parent.name:f.path;
    line.title=heading+" · "+path;
    if(tab==="figures"){
      const stage=el("span","imageTile");stage.append(icon("picture"));
      if(canDraw(f))preview.observe(stage,f);
      else stage.append(el("small","",format(f)));
      line.append(stage);
      const caption=el("span","assetSource");
      caption.append(type,el("span","",parent?.name||directory(f.path)||T("项目根目录")));
      meta.append(title,caption);line.append(meta);
    }else{
      const mark=el("span","assetMark");mark.append(icon(kinds[tab][1]));
      const subtitle=parent?parent.name:[directory(f.path)||T("项目根目录"),size(f.size),ui.timeText(f.mtime)].join(" · ");
      meta.append(title,el("span","assetSource",subtitle));
      line.append(mark,meta,type,icon(parent?"external":"right"));
    }
    return line;
  }
  function render(g,data,target,q,from,selectedPaper){
    preview.stop();
    const back=el("a","backProjects");back.href="#"+from;back.id="backProjects";
    back.append(icon("left"),ui.filters[from]);host.replaceChildren();
    const top=el("div","projectTop");top.append(back);
    host.append(top);
    document.title=(g?.name||T("项目"))+" · texview";
    if(!g||!data||!g.available){
      preview.clear();model=null;pair.close();
      const message=!g?T("项目已移除或链接无效"):!g.available?T("项目目录暂不可用"):T("正在读取项目…");
      host.append(el("p","assetNotice",message));return;
    }
    const marker=el("span","projectScope");
    marker.append(icon(g.directory?"refresh":"shield"),g.directory?T("目录同步"):T("指定文稿"));
    marker.title=g.directory?T("跟随已授权目录中的 PDF、图片、Markdown 和 CSV"):T("只展示已登记的文稿与引用的图表");
    top.append(el("span","grow"),marker,ui.groupTools(g,true));
    pair.update(g);
    const byId=new Map(g.papers.map(d=>[d.id,d]));
    const source=byId.get(selectedPaper);
    if(selectedPaper&&!source){
      preview.clear();model=null;pair.close();
      const notice=el("div","noContent"),all=el("a","plain",T("查看项目首页"));
      all.href=ui.projectURL(g);notice.append(icon("files"),el("h2","",T("此文稿已移除或暂不可用")),all);
      host.append(notice);return [];
    }
    const tab=Object.hasOwn(kinds,target)?target:"overview";
    const collection=[...data.figures,...[...data.assets].sort(byDate)];
    model={byId,source,group:g,collection};
    const href=key=>ui.projectURL(g,key,["notes","data"].includes(key)?"":source?.id);
    const header=el("div","projectIntro"),desc=el("div","projectDesc"),summary=el("div","projectSummary");
    summary.append(el("span","",ui.groupSummary(g)));
    if(g.archived)summary.append(el("span","archivedLabel",T("已归档")));
    const projectName=el("h1","",g.name);projectName.title=g.name;
    desc.append(projectName,summary);
    const actions=el("div","projectActions");
    header.append(desc,actions);host.append(header);
    if(g.partial||g.scanning)host.append(el("p","limitNotice",g.scanning?T("正在同步目录…"):T("部分内容未能索引或已达预览上限。可以让 Agent 单独登记需要的文稿。")));
    const pathOf=f=>(byId.get(f.paper)?.prefix||"")+(f.path||f.main);
    const documentPath=d=>d.prefix+(d.pdf||d.file);
    const folders=new Set(),paths=[...g.papers.map(documentPath),...collection.map(pathOf)];
    for(const path of paths){
      const folder=directory(path);
      if(folder)folders.add(folder);
    }
    if(!folders.has(subtree))subtree="";
    const inFolder=path=>!subtree||path.startsWith(subtree+"/");
    const contents={papers:g.papers.filter(d=>(!source||d.id===source.id)&&inFolder(documentPath(d))&&matches(q,d.name,d.main,documentPath(d))),
                    figures:[],tables:[],notes:[],data:[]};
    const filtered=collection.filter(f=>(!source||f.paper===source.id||["markdown","csv"].includes(f.kind))&&
      inFolder(pathOf(f))&&matches(q,f.caption,f.label,pathOf(f),f.main,byId.get(f.paper)?.name));
    preview.update(g,filtered,collection);
    for(const f of filtered)contents[typeOf(f)].push(f);
    // Choose actions only after resolving the complete result set, before pagination.
    const candidates=tab==="overview"||tab==="papers"?contents.papers.filter(d=>d.pdf):[];
    if(candidates.length===1){
      const doc=candidates[0],read=ui.link(doc,"readProject");
      read.append(icon("book"),el("span","",readingLabel(doc)+" · "+doc.name));
      actions.append(read);
    }
    if(candidates.length>1){
      const open=button(candidates.length===2?T("对照这两篇"):T("选择两篇对照"),ui.compareSelection,"plain openPair","columns");
      open.title=candidates.length===2?candidates.map(d=>d.name).join(" / "):T("指定两份 PDF");
      actions.append(open);
    }
    if(g.pdfs||g.freeImages)actions.append(label(button(T("打包整个项目"),()=>ui.bundle([g],"figures"),"plain projectBundle","package"),
      T("打包整个项目的 PDF 和插图，笔记和数据不打包")));
    const tools=el("div","projectFilters"),tabs=el("nav","categoryTabs");
    tabs.setAttribute("aria-label",T("项目内容分类"));
    const trail=el("a","",T("概览"));trail.href=href("overview");trail.dataset.tab="overview";
    if(tab==="overview")trail.setAttribute("aria-current","page");
    tabs.append(trail);
    for(const [key,[title]] of Object.entries(kinds)){
      if(key!==tab&&!g[key==="papers"?"documents":key])continue;
      const item=el("a","",T(title));item.href=href(key);item.dataset.tab=key;
      item.append(el("small","",contents[key].length));
      if(key===tab)item.setAttribute("aria-current","page");
      tabs.append(item);
    }
    const more=el("label","moreCategories");
    const menu=el("select");menu.setAttribute("aria-label",T("所有内容分类"));
    const links=Array.from(tabs.children);
    links.forEach((a,i)=>{
      menu.append(new Option(a.textContent,a.hash));
      if(i>1&&a!==tabs.querySelector('[aria-current="page"]'))a.classList.add("secondaryTab");
    });
    menu.value=links.find(a=>a.dataset.tab===tab)?.hash;
    menu.onchange=()=>location.hash=menu.value;
    more.append(T("更多"),icon("down"),menu);
    if(links.length>3)tabs.append(more);
    tools.append(tabs);
    const filters=el("div","contentFilters");
    if(g.documents>1&&!["notes","data"].includes(tab)){
      const selector=el("select");selector.id="paperFilter";
      selector.setAttribute("aria-label",T("按文稿筛选图表"));
      selector.append(new Option(T("全部文稿"),""));
      for(const d of paperOptions(g.papers))selector.append(new Option(d.title,d.id));
      selector.value=source?.id||"";
      selector.title=source?T("只看此文稿与它的图表 · ")+source.name:T("按文稿筛选图表");
      selector.onchange=()=>{subtree="";location.hash=ui.projectURL(g,tab,selector.value)};
      filters.append(selector);
    }
    if(folders.size&&paths.some(p=>directory(p)!==directory(paths[0]))){
      const folder=el("select");folder.id="folderFilter";folder.setAttribute("aria-label",T("筛选项目子目录"));
      folder.append(new Option(T("全部目录"),""));
      for(const path of [...folders].sort())folder.append(new Option(path,path));
      folder.value=subtree;folder.onchange=()=>{subtree=folder.value;ui.render()};
      filters.append(folder);
    }
    if(filters.childElementCount){
      const toggle=button(source||subtree?T("已筛选"):T("筛选"),()=>{
        const open=tools.classList.toggle("filterOpen");
        toggle.setAttribute("aria-expanded",String(open));
      },"filterToggle","down");
      toggle.setAttribute("aria-expanded","false");toggle.setAttribute("aria-controls","selectionFilters");
      filters.id="selectionFilters";
      if(source||subtree)toggle.classList.add("filtered");
      tools.append(toggle,filters);
    }
    host.append(tools);
    const activeTab=tabs.querySelector('[aria-current="page"]');
    if(activeTab)tabs.scrollLeft=Math.max(0,activeTab.offsetLeft-tabs.offsetLeft-(tabs.clientWidth-activeTab.offsetWidth)/2);
    const scope=JSON.stringify([g.id,tab,q,subtree,source?.id]);
    if(scope!==previous){limit=48;previous=scope}
    let count=0;
    for(const [key,[title,glyph]] of Object.entries(kinds)){
      const list=contents[key];
      if(!list.length||(tab!=="overview"&&tab!==key)||(source&&tab==="overview"&&["notes","data"].includes(key)))continue;
      count+=list.length;
      const section=el("section","projectSection "+key),heading=el("div","blockTitle");
      const caption=el("h2","",T(title));heading.append(icon(glyph),caption,el("small","",list.length));
      const grid=el("div","sectionGrid");
      const n=tab==="overview"?({papers:4,figures:8,tables:5,notes:4,data:4})[key]:limit;
      if(tab==="overview"&&n<list.length){
        const more=el("a","seeAll",T("查看全部"));more.append(icon("right"));more.href=href(key);
        heading.append(more);
      }
      for(const f of list.slice(0,n))grid.append(key==="papers"?paper(f,g.pdfs>1):entry(f,byId));
      section.append(heading,grid);
      if(tab!=="overview"&&list.length>limit)section.append(button(T("显示更多"),()=>{limit+=48;ui.render()},"showMore plain","down"));
      host.append(section);
    }
    if(!count&&!g.scanning){
      const panel=el("div","noContent");
      const searching=!!(q||subtree||source);
      panel.append(icon(searching?"search":"folder"),el("h2","",searching?T("此分类中没有匹配的内容"):T("项目里暂时没有可预览的内容")));
      if(searching)panel.append(button(T("清除筛选"),()=>{subtree="";$("filter").value="";if(source)location.hash=ui.projectURL(g,tab);else ui.render()},"plain"));
      else if(tab!=="overview")panel.append(button(T("查看概览"),()=>location.hash=ui.projectURL(g),"plain"));
      else panel.append(el("p","",g.directory?T("保存 PDF、PNG、JPEG、WebP、Markdown 或 CSV 后，这里会自动更新。"):T("请让写作 Agent 登记项目中的文稿。")),
                        button(T("查看添加方式"),ui.addPaper,"plain","plus"));
      host.append(panel);
    }
    if(!g.directory){
      const tip=el("div","scopeHint");
      tip.append(icon("shield"),el("span","",T("当前仅展示已登记的文稿和图表。需要自动发现这个目录里的其他资料时，请让 Agent 加入整个项目。")),
                 button(T("添加方式"),ui.addPaper));host.append(tip);
    }
    return candidates;
  }
  return {clear,render,search,compare};
}
