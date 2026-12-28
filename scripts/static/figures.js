import {T} from "./language.js";
import {$,base,button,date,el,icon,label,qs,size,toast} from "./common.js";
import {loadPDF,raster} from "./reader.js";
import {figureContext} from "./annotations.js";
import {highlight} from "./marks.js";
import {normalize} from "./text-search.js";

const renderable=f=>f.kind==="pdf"||f.kind==="image";
const hint=f=>({table:T("文中表格"),inline:T("文中插图"),missing:T("未找到图文件"),unsupported:T("请在论文中查看")})[f.kind];
const format=f=>f.path?f.path.split(".").pop().toUpperCase():hint(f);
const heading=f=>f.caption||base(f.path)||hint(f);
const ordinal=i=>String(i+1).padStart(2,"0");

// Build previews only for visible cards. A gallery never opens every PDF at once.
export async function illustration(item,url,signal,large){
  if(item.kind==="pdf"){
    const controller=new AbortController();
    const abort=()=>controller.abort();
    signal.addEventListener("abort",abort,{once:true});
    let file;
    try{
      file=await loadPDF(url,controller,()=>controller.abort());
      const page=await file.doc.getPage(item.page||1);
      const vp=page.getViewport({scale:1});
      const scale=(large?2800:620)/Math.max(vp.width,vp.height);
      const canvas=await raster(page,scale,large?6200000:270000);
      return [canvas,"PDF"+(file.doc.numPages>1?T(" · 第 ")+item.page+T(" 页"):"")];
    }finally{
      signal.removeEventListener("abort",abort);file?.close();
    }
  }
  const img=el("img");
  img.alt=heading(item);img.decoding="async";
  const abort=()=>img.removeAttribute("src");
  signal.addEventListener("abort",abort,{once:true});
  try{
    img.src=url;
    await img.decode();
    const dimensions=img.naturalWidth+" × "+img.naturalHeight+" px";
    if(large)return [img,dimensions];
    const canvas=el("canvas");
    const scale=Math.min(1,620/Math.max(img.naturalWidth,img.naturalHeight));
    canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));
    canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
    canvas.getContext("2d").drawImage(img,0,0,canvas.width,canvas.height);
    return [canvas,dimensions];
  }finally{
    signal.removeEventListener("abort",abort);
  }
}

// Tables and TikZ figures may have no separate file. Locate the caption in
// PDF.js text, never expose the source to construct a preview of the layout.
const pageText=new WeakMap();
const words=s=>normalize(s).replace(/[^\p{L}\p{N}]+/gu,"");
async function captionPosition(file,item,signal,progress=()=>{}){
  const doc=file.doc,query=words(item.caption||"").slice(0,36);
  if(!query)return null;
  if(!pageText.has(doc))pageText.set(doc,new Map());
  const cache=pageText.get(doc);
  for(let n=1;n<=doc.numPages&&!signal.aborted;n++){
    progress(n,doc.numPages);
    if(!cache.has(n)){
      cache.set(n,(async()=>{
        const page=await doc.getPage(n),vp=page.getViewport({scale:1});
        const content=await page.getTextContent();
        let text="";
        const runs=[];
        for(const entry of content.items){
          if(!entry.str||!entry.transform)continue;
          const [x,y]=vp.convertToViewportPoint(entry.transform[4],entry.transform[5]);
          text+=words(entry.str);
          runs.push({end:text.length,ratio:y/vp.height,column:x>vp.width*.48?1:0});
        }
        return {text,runs};
      })());
      if(cache.size>48)cache.delete(cache.keys().next().value);
    }
    const {text,runs}=await cache.get(n);
    const at=text.indexOf(query);
    if(at>=0&&!signal.aborted)return {page:n,...runs.find(r=>r.end>at)};
  }
  return null;
}

async function excerpt(file,item,signal,large){
  const hit=await captionPosition(file,item,signal);
  if(!hit||signal.aborted)return null;
  const page=await file.doc.getPage(hit.page),vp=page.getViewport({scale:1});
  const canvas=await raster(page,(large?2000:900)/vp.width,large?6200000:1400000,task=>{
    signal.addEventListener("abort",()=>task.cancel(),{once:true});
  });
  if(signal.aborted)return null;
  const result=el("canvas");
  const height=Math.round(canvas.height*(large ? .48 : item.kind==="table" ? .19 : .34));
  const top=Math.max(0,Math.min(canvas.height-height,Math.round(hit.ratio*canvas.height-height*.68)));
  const margin=large?0:Math.round(canvas.width*.1);
  result.width=canvas.width-2*margin;result.height=height;
  result.getContext("2d").drawImage(canvas,margin,top,result.width,height,0,0,result.width,height);
  const crop={x:margin/canvas.width,y:top/canvas.height,w:result.width/canvas.width,h:height/canvas.height};
  canvas.width=canvas.height=0;
  return {node:result,page:hit.page,crop};
}

export function illustrations(app){
  const modal=$("modal"),open=$("galleryButton");
  let items=[],index=-1,signature="",view,observer,filter="",recent=false,scroll=0;
  let pairTimer,sequence=[];
  const url=f=>"/api/figure?"+qs({p:app.project,m:app.main,id:f.id,v:f.v});
  const active=()=>modal.open&&modal.dataset.view==="figures";
  const inPaper=f=>(f.kind==="table"||f.kind==="inline")&&f.caption&&app.reader.file&&app.mode==="pdf";
  const canPreview=f=>inPaper(f)&&app.reader.file.doc.numPages<=(innerWidth>760?36:18);
  const reset=()=>{
    observer?.disconnect();observer=null;
    view?.abort();view=null;
    clearInterval(pairTimer);
  };
  modal.addEventListener("close",()=>{if(!modal.open)reset()});
  function show(title,...nodes){
    reset();
    app.modal(title,...nodes);
    modal.dataset.view="figures";
    view=new AbortController();
    return view.signal;
  }
  function update(main,pdf){
    const figures=main?.figures||[],hasTables=figures.some(f=>f.kind==="table");
    open.hidden=!figures.length;
    open.querySelector("span").textContent=hasTables?T("图表"):T("插图");
    open.querySelector("em").textContent=figures.length;
    label(open,T("查看论文")+(hasTables?T("图表"):T("插图"))+" · "+figures.length+T(" 项"));
    $("pair").hidden=!app.caps.pair||app.mode!=="pdf";
    $("published").hidden=!app.caps.preview||!pdf||app.mode!=="pdf";
    $("published").textContent=pdf?T("PDF 更新于 ")+date(pdf.mtime):"";
    $("published").title=pdf?pdf.path+" · "+size(pdf.size):"";
    const stamp=JSON.stringify([app.main,figures,pdf?.v,app.version,app.mode,main?.partialFigures]);
    if(stamp===signature)return;
    const focused=items[index]?.id;
    const old=items;
    signature=stamp;
    items=figures.map((f,i)=>({...f,i,newer:f.ns>pdf?.ns}));
    if(old.length&&app.mode==="pdf"&&$("review").querySelector(".reading-notes"))app.review.draw();
    if(active()){
      const next=items.findIndex(f=>f.id===focused);
      if(next>=0)detail(next);
      else{
        scroll=$("figureGrid")?.scrollTop||0;
        gallery();
      }
    }else if(old.length&&items.some(f=>f.v&&old.some(x=>x.id===f.id&&x.v!==f.v))){
      toast(T("论文插图已更新"),T("查看插图"),start);
    }
  }
  function start(){
    filter="";recent=false;scroll=0;
    app.closeDrawer();gallery();
  }
  function matches(note){
    return items.some(f=>f.id===note.target&&(!note.assetVersion||f.v===note.assetVersion));
  }
  function previewFor(note){
    const f=items.find(f=>f.id===note.target);
    if(!f||(note.assetVersion&&note.assetVersion!==f.v))return null;
    if(renderable(f))return async signal=>({node:(await illustration(f,url(f),signal,true))[0]});
    if(canPreview(f))return signal=>excerpt(app.reader.file,f,signal,true);
    return null;
  }
  function target(value,comment=null){
    if(!value){start();return}
    filter="";recent=false;scroll=0;
    app.closeDrawer();
    const exact=items.filter(f=>f.id===value||f.label===value||f.path===value);
    const matched=exact.length?exact:items.filter(f=>base(f.path)===value);
    const item=matched.length===1?matched[0]:!matched.length&&/^[1-9]\d{0,2}$/.test(value)?items[+value-1]:null;
    if(item){sequence=items.map(f=>f.i);detail(item.i,comment);return}
    if(matched.length>1)filter=value;
    gallery();
    const message=matched.length>1?T("有多项同名图表，请从下方选择。"):T("当前版本未找到指定图表，已显示全部图表。");
    $("modalBody").prepend(el("p","gallery-note",message));
  }
  function gallery(){
    index=-1;
    const grid=el("div","figure-grid");grid.id="figureGrid";
    const top=el("div","figure-filter"),search=el("input"),order=el("select");
    search.placeholder=T("筛选图注、标签或文件名");search.type="search";search.value=filter;
    search.setAttribute("aria-label",search.placeholder);
    order.append(new Option(T("文中顺序"),"paper"),new Option(T("最近更新"),"recent"));
    order.value=recent?"recent":"paper";order.setAttribute("aria-label",T("排列图表"));
    const name=el("small","",base(app.pdf||app.main));
    top.append(name,search,order);
    const limited=app.data.mains?.find(m=>m.path===app.main)?.partialFigures;
    const note=el("p","gallery-note",T("部分图表使用宏或超出扫描范围，请以论文正文为准。"));note.hidden=!limited;
    const signal=show(T("论文图表 · ")+items.length,top,grid,note);
    const waiting=new Set(),visible=new Set(),busy=new WeakSet();
    let jobs=0;
    async function work(){
      if(signal.aborted||jobs>=2||!waiting.size)return;
      const card=waiting.values().next().value;
      waiting.delete(card);
      const item=card.item;
      if(!grid.contains(card)||busy.has(card))return work();
      ++jobs;busy.add(card);
      try{
        if(renderable(item)){
          const [node]=await illustration(item,url(item),signal,false);
          if(!signal.aborted&&visible.has(card)&&card.isConnected)card.replaceChildren(node);
        }else if(canPreview(item)){
          const media=await excerpt(app.reader.file,item,signal,false);
          if(media&&!signal.aborted&&visible.has(card)&&card.isConnected){
            card.replaceChildren(media.node,el("small","page-tag",T("第 ")+media.page+T(" 页节选")));
          }
        }
      }catch{
        if(!signal.aborted)card.replaceChildren(icon("picture"),el("small","",T("暂时无法显示")));
      }finally{
        --jobs;busy.delete(card);work();
      }
    }
    observer=new IntersectionObserver(entries=>{
      if(signal.aborted)return;
      for(const {target,isIntersecting} of entries){
        if(!isIntersecting){
          waiting.delete(target);visible.delete(target);
          const canvas=target.querySelector("canvas");
          if(canvas){
            canvas.width=canvas.height=0;
            target.replaceChildren(el("small","",hint(target.item)||T("加载中…")));
          }
        }else{
          visible.add(target);
          if(!target.querySelector("canvas")&&!busy.has(target))waiting.add(target);
        }
      }
      work();work();
    },{root:grid,rootMargin:"80px"});
    function redraw(){
      waiting.clear();visible.clear();observer.disconnect();grid.replaceChildren();
      const term=filter.toLowerCase().trim();
      const matches=items.filter(f=>[f.caption,f.path,f.label].some(s=>(s||"").toLowerCase().includes(term)));
      if(recent)matches.sort((a,b)=>(b.ns||0)-(a.ns||0));
      sequence=matches.map(f=>f.i);
      for(const f of matches){
        const card=button("",()=>{scroll=grid.scrollTop;detail(f.i)},"figure-card");
        card.title=heading(f);
        const preview=el("span","figure-thumb");
        preview.item=f;
        if(renderable(f)){
          preview.append(el("small","",T("加载中…")));observer.observe(preview);
        }else{
          preview.append(icon(f.kind==="table"?"table":"picture"),el("small","",hint(f)));
          if(canPreview(f))observer.observe(preview);
        }
        const meta=el("span","figure-caption"),line=el("span","figure-info");
        line.append(el("b","",ordinal(f.i)),el("small","",f.label||base(f.path)||hint(f)));
        if(f.newer)line.append(el("span","badge warn",T("比 PDF 新")));
        else if(renderable(f))line.append(el("small","figure-format",format(f)));
        else if(inPaper(f))line.append(el("small","figure-format",hint(f)));
        meta.append(line,el("span","figure-title",heading(f)));
        card.append(preview,meta);grid.append(card);
      }
      if(!matches.length)grid.append(el("p","empty-gallery",items.length?T("没有匹配的图表"):T("当前主稿没有可单独查看的图表。")));
    }
    search.oninput=()=>{filter=search.value;redraw()};
    order.onchange=()=>{recent=order.value==="recent";redraw()};
    redraw();grid.scrollTop=scroll;
  }
  async function locate(f,btn,signal,note){
    const reader=app.reader,file=reader.file;
    btn.disabled=true;
    try{
      const hit=await captionPosition(file,f,signal,(n,total)=>{
        btn.lastElementChild.textContent=T("查找中 ")+n+" / "+total;
      });
      if(signal.aborted||reader.file!==file)return;
      if(hit){
        modal.close();
        const height=reader.sheets[hit.page-1]?.offsetHeight||reader.node.clientHeight;
        const visible=reader.node.clientHeight/height;
        const ratio=Math.max(0,Math.min(1-visible,hit.ratio-visible*.65));
        reader.jump(hit.page,ratio,hit.column);
        toast(T("已定位图表 · 第 ")+hit.page+T(" 页"));
        return;
      }
      note.textContent=T("当前 PDF 中未匹配到图注。可用全文搜索查找关键词。");
    }catch{
      note.textContent=T("暂时无法定位图表，请在 PDF 内搜索。");
    }finally{
      btn.disabled=false;btn.lastElementChild.textContent=T("在文中定位");
    }
  }
  function detail(i,comment=null){
    index=i;
    const f=items[i],stage=el("div","figure-stage"),nav=el("div","figure-nav"),foot=el("div","figure-foot");
    if(!sequence.includes(i)||sequence.some(n=>n>=items.length))sequence=items.map(f=>f.i);
    const at=sequence.indexOf(i);
    const previous=label(button("",()=>detail(sequence[at-1]),"square","left"),T("上一张"));
    const next=label(button("",()=>detail(sequence[at+1]),"square","right"),T("下一张"));
    previous.disabled=!at;next.disabled=at===sequence.length-1;
    const back=button(T("所有图表"),gallery,"","grid");
    nav.append(back,el("span","grow"),previous,el("span","counter",(at+1)+" / "+sequence.length),next);
    if(app.caps.pair)nav.insertBefore(label(button("",()=>pair(f),"square figure-qr","qr"),T("扫码查看此图表")),previous);
    const meta=el("div","figure-meta"),note=el("p","figure-message");
    const caption=el("h3","",heading(f)),info=el("p"),dimensions=el("span");
    meta.append(caption,info,note);
    const actions=el("div","figure-actions");
    if(f.label)info.append(el("code","",f.label));
    if(f.path)info.append(el("span","",f.path));
    if(renderable(f)){
      info.append(dimensions,el("span","",size(f.size)),el("span","",date(f.mtime)));
      const original=el("a","figure-download");
      original.title=T("下载原图");original.download=base(f.path);original.href=url(f);
      original.append(icon("download"),el("span","",T("原图")));actions.append(original);
    }
    const related=app.review.figureNotes(f.id);
    const strip=el("div","figure-notes");
    for(const {note:saved,edit} of related){
      const chip=button(saved.note,()=>{
        const media=stage.querySelector("img,canvas");
        if(media)highlight(stage,saved.region,media);
        for(const b of strip.querySelectorAll(".figure-note"))b.setAttribute("aria-pressed",String(b===chip));
        editSelected.onclick=edit;
        editSelected.hidden=false;
      },"figure-note",saved.done?"check":saved.region?"region":"note");
      chip.title=saved.note;
      chip.setAttribute("aria-pressed",String(saved.uid===comment?.uid));
      strip.append(chip);
    }
    const editSelected=label(button("",null,"square","note"),T("编辑此条意见"));
    const entry=related.find(x=>x.note.uid===comment?.uid);
    editSelected.hidden=!entry;editSelected.onclick=entry?.edit||null;
    if(related.length)strip.append(editSelected);
    const stale=comment?.assetVersion&&comment.assetVersion!==f.v;
    function display(media){
      media.onclick=toggle;
      stage.replaceChildren(media);
      if(comment?.region&&!stale)highlight(stage,comment.region,media);
    }
    if(stale)note.textContent=T("图文件已更新，为避免错位，旧标记已隐藏。");
    else if(f.newer)note.textContent=T("图文件比当前 PDF 新，重新编译后正文会同步。");
    if(app.mode==="pdf"&&app.reader.file){
      const add=button(T("写意见"),()=>{
        const context=figureContext(f),media=stage.querySelector("img,canvas");
        if(media)context.preview=()=>({node:media,page:+media.dataset.paperPage||0,crop:media.paperCrop});
        app.review.annotate(context);
      },"figure-comment","note");
      actions.append(add);
    }
    if(app.caps.source&&f.source)actions.append(button(T("源码"),()=>{
      modal.close();app.tools.source(f.source,f.line);
    },"","code"));
    const jump=button(T("在文中定位"),()=>locate(f,jump,signal,note),"primary","search");
    if(f.caption&&app.mode==="pdf"&&app.reader.file)actions.append(jump);
    foot.append(meta,actions);
    const signal=show(f.kind==="table"?T("表格"):T("插图"),nav,stage,strip,foot);
    back.focus({preventScroll:true});
    const zoom=button(T("放大"),toggle,"","expand");
    if(!renderable(f)){
      stage.append(icon(f.kind==="table"?"table":"picture"),el("b","",hint(f)),
        el("p","",f.kind==="missing"?T("项目中暂时找不到引用的图文件。"):T("请在论文 PDF 中查看此图表。")));
      if(canPreview(f)){
        excerpt(app.reader.file,f,signal,true).then(media=>{
          if(signal.aborted||!media)return;
          media.node.dataset.paperPage=media.page;media.node.paperCrop=media.crop;
          display(media.node);
          info.append(el("span","",T("第 ")+media.page+T(" 页 · 图注附近的正文节选")));
          nav.insertBefore(zoom,previous);
        }).catch(()=>{});
      }
      return;
    }
    nav.insertBefore(zoom,previous);
    function toggle(){
      const big=stage.classList.toggle("magnified");
      zoom.replaceChildren(icon(big?"shrink":"expand"),el("span","",big?T("适应"):T("放大")));
      stage.scrollTo(0,0);
    }
    stage.append(el("small","",T("正在打开原图…")));
    illustration(f,url(f),signal,true).then(([media,description])=>{
      if(signal.aborted)return;
      display(media);
      dimensions.textContent=description;
    }).catch(()=>{
      if(!signal.aborted)stage.replaceChildren(icon("picture"),el("p","",T("当前图文件暂时无法渲染。")));
    });
  }
  modal.addEventListener("keydown",e=>{
    if(!active()||index<0)return;
    const at=sequence.indexOf(index);
    if(e.key==="ArrowLeft"&&at>0){e.preventDefault();detail(sequence[at-1])}
    if(e.key==="ArrowRight"&&at<sequence.length-1){e.preventDefault();detail(sequence[at+1])}
    if(e.key==="Escape"){e.preventDefault();gallery()}
  });
  open.onclick=start;

  async function pair(figure=null){
    reset();
    const page=app.reader.file?.doc?app.reader.anchor.page:1;
    const area=el("div","pair-area"),note=el("p","",T("正在生成一次性二维码…"));
    const again=button(T("刷新二维码"),()=>pair(figure),"","refresh");
    again.disabled=true;
    area.append(note,again);
    if(figure)area.append(button(T("返回图表"),()=>target(figure.id),"","left"));
    app.modal(figure?T("手机扫码查看图表"):T("手机扫码阅读"),area);
    modal.dataset.view="pair";
    view=new AbortController();
    const {signal}=view;
    try{
      const anchor=app.reader.anchor;
      const transfer={page,offset:Math.round(1000*Math.min(.97,Math.max(0,anchor.ratio||0)))};
      if(anchor.zoom==="column")transfer.column=anchor.column?"right":"left";
      if(figure)transfer.figure=figure.id;
      const {matrix,expires}=await app.post("/api/pair",transfer);
      if(signal.aborted||!modal.open)return;
      const canvas=el("canvas"),ctx=canvas.getContext("2d");
      canvas.width=canvas.height=(matrix.length+8)*8;
      canvas.setAttribute("aria-label",T("仅一次有效的手机阅读二维码"));
      ctx.fillStyle="white";ctx.fillRect(0,0,canvas.width,canvas.height);
      ctx.fillStyle="black";
      matrix.forEach((row,y)=>row.forEach((dark,x)=>{if(dark)ctx.fillRect((x+4)*8,(y+4)*8,8,8)}));
      area.prepend(canvas);
      const end=Date.now()+expires*1000;
      function tick(){
        const left=Math.ceil((end-Date.now())/1000);
        const where=figure?T("此图表"):T("第 ")+page+T(" 页")+(transfer.column==="right"?T("右栏"):transfer.column?T("左栏"):"");
        note.textContent=left>0?T("连接同一局域网，扫码打开")+where+T("。仅一次有效，剩余 ")+left+T(" 秒。"):T("二维码已过期，请刷新。");
        if(left<=0){canvas.hidden=true;clearInterval(pairTimer)}
      }
      tick();pairTimer=setInterval(tick,1000);
    }catch(e){note.textContent=e.message}
    finally{again.disabled=false}
  }
  $("pair").onclick=()=>pair();
  return {update,start,target,previewFor,matches};
}
