import {T} from "./language.js";
import {$,el,icon,clamp,fail,button,label,toast} from "./common.js";
import {Reader,loadPDF} from "./reader.js";

// Compare on a bounded canvas. Both versions are normalized to the same display
// rectangle so the overlay remains useful on mobile and fractional zoom levels.
function overlay(a,b){
  const first=a.querySelector("canvas:not(.overlay)"),second=b.querySelector("canvas:not(.overlay)");
  if(!first||!second)return;
  const w=Math.max(1,Math.min(1200,first.width,second.width));
  const h=Math.min(1900,Math.max(1,Math.round(w*first.height/first.width)));
  const context=(sheet,canvas)=>{
    sheet.querySelector(".overlay")?.remove();
    const mask=el("canvas","overlay");
    mask.width=w;mask.height=h;
    sheet.append(mask);
    const ctx=mask.getContext("2d",{willReadFrequently:true});
    ctx.drawImage(canvas,0,0,w,h);
    return ctx;
  };
  const ctxA=context(a,first),ctxB=context(b,second);
  const left=ctxA.getImageData(0,0,w,h),right=ctxB.getImageData(0,0,w,h);
  const x=left.data,y=right.data;
  for(let i=0;i<x.length;i+=4){
    const diff=Math.max(Math.abs(x[i]-y[i]),Math.abs(x[i+1]-y[i+1]),Math.abs(x[i+2]-y[i+2]));
    // A changed white pixel should not grow a ghost copy of the opposite page.
    x[i+3]=diff>34&&Math.min(x[i],x[i+1],x[i+2])<235?clamp(diff,80,168):0;
    y[i+3]=diff>34&&Math.min(y[i],y[i+1],y[i+2])<235?clamp(diff,80,168):0;
    x[i]=236;x[i+1]=65;x[i+2]=90;
    y[i]=15;y[i+1]=190;y[i+2]=145;
  }
  ctxA.putImageData(left,0,0);ctxB.putImageData(right,0,0);
}

export function comparison(app,back){
  let primary=null,sync=true,busy=false,showDiff=false,session=0,compare=false;
  const owned=[],controllers=[],maps=[new Map(),new Map()];
  const stage=$("stage"),narrow=matchMedia("(max-width:640px)");
  let selected=1,flip=null,relabel=()=>{},missingPage=null;
  const pair=["leftbook","sidebook"].map((id,i)=>new Reader($(id),(anchor,count)=>{
    if(busy||!primary||pair[i].node.hidden)return;
    const current=pair[i],other=pair[1-i];
    if(current.ignore&&Math.abs(current.node.scrollTop-current.ignore.top)<1&&
        Math.abs(current.node.scrollLeft-current.ignore.left)<1){
      current.ignore=null;return;
    }
    current.ignore=null;
    if(compare&&narrow.matches&&selected!==i)return;
    primary=current;
    busy=true;
    try{
      app.position(anchor,count);
      if(compare&&other.file){
        const row=maps[i].get(anchor.page);
        const dest=row?row[i?"a":"b"]:anchor.page;
        other.column=current.column;
        if(other.zoom!==current.zoom)other.setZoom(current.zoom);
        if((sync||narrow.matches)&&dest)other.go(dest,anchor.ratio,anchor.x);
        if(sync||narrow.matches)ignore(other);
        missing(sync||narrow.matches?row:null);
        app.review?.position(row);
      }
    }finally{busy=false}
  }));
  const gap=el("div","missing-side");
  gap.hidden=true;stage.append(gap);
  function missing(row){
    missingPage=row;
    gap.hidden=!row||!!(row.a&&row.b)||narrow.matches;
    gap.className="missing-side "+(row?.a?"right":"left");
    gap.textContent=row?.a?T("此页已删除"):T("此页为新增");
    if(flip){
      flip.disabled=!!row&&(!row.a||!row.b);
      flip.querySelector("span").textContent=flip.disabled?(row.a?T("本页已删除"):T("本页为新增")):(selected?T("看旧版"):T("看新版"));
    }
  }
  function ignore(reader){
    reader.ignore={top:reader.node.scrollTop,left:reader.node.scrollLeft};
  }
  function showSide(i){
    if(!compare)return;
    selected=i;
    stage.dataset.side=i?"right":"left";
    if(flip){
      flip.querySelector("span").textContent=i?T("看旧版"):T("看新版");
      flip.title=i?T("正在显示新版，切换到旧版"):T("正在显示旧版，切换到新版");
    }
    pair.forEach((r,k)=>r.node.inert=narrow.matches&&k!==i);
    primary=pair[i];primary.ignore=null;
    primary.report();
    app.navigation?.update();
  }
  narrow.addEventListener("change",()=>{if(compare)showSide(pair.indexOf(primary)===0?0:1)});
  function paint(i,n){
    if(!showDiff||!compare)return;
    const row=maps[i].get(n);
    const a=pair[0].sheets[(row?row.a:n)-1],b=pair[1].sheets[(row?row.b:n)-1];
    if(a&&b)overlay(a,b);
  }
  function highlight(on){
    showDiff=on;
    stage.querySelectorAll(".overlay").forEach(c=>c.remove());
    if(on)for(const s of pair[0].visible)paint(0,+s.dataset.page);
  }
  function align(rows){
    maps.forEach(m=>m.clear());
    for(const row of rows){
      if(row.a)maps[0].set(row.a,row);
      if(row.b)maps[1].set(row.b,row);
    }
    if(compare){
      highlight(showDiff);
      primary.ignore=null;primary.report();
    }
  }
  function jump(row){
    if(!compare||!primary)return;
    busy=true;
    try{
      if(row.a)pair[0].go(row.a);
      if(row.b)pair[1].go(row.b);
      pair.forEach(ignore);
    }finally{busy=false}
    showSide(row.b?1:0);
    missing(row);
  }
  function close(){
    session++;
    primary=null;missingPage=null;relabel=()=>{};
    for(const c of controllers.splice(0))c.abort();
    for(const file of owned.splice(0))file.close();
    for(const reader of pair){reader.reset();reader.node.hidden=true;reader.ignore=null;reader.node.inert=false}
    stage.classList.remove("dual");
    delete stage.dataset.side;
    gap.hidden=true;flip=null;selected=1;
    compare=showDiff=false;sync=true;
    maps.forEach(m=>m.clear());
  }
  async function open(left,right){
    app.freeze();close();
    const id=session;
    app.clearSearch();app.closeDrawer();
    const incoming=right?[left,right]:[left];
    app.mode=right?"compare":"history";
    const title=()=>right?left.title+"  →  "+right.title:left.title;
    const bar=$("modebar");
    bar.hidden=false;
    const heading=el("b","",title());heading.title=title();
    const exit=label(button("",back,"square","close"),T("返回当前版本"));
    bar.replaceChildren(icon(right?"compare":"history"),heading,el("small","loading",T("加载中…")),exit);
    relabel=()=>{
      heading.textContent=heading.title=title();
      label(exit,T("返回当前版本"));
      const loading=bar.querySelector(".loading");
      if(loading)loading.textContent=T("加载中…");
      for(const book of pair)book.relabel();
    };
    const position={...app.reader.anchor,zoom:right?"width":app.reader.zoom||"width"};
    try{
      const files=await Promise.all(incoming.map(async item=>{
        if(item.file)return item.file;
        const controller=new AbortController();
        controllers.push(controller);
        const file=await loadPDF(item.url,controller);
        if(session!==id){file.close();throw new DOMException("Cancelled","AbortError")}
        owned.push(file);
        return file;
      }));
      if(session!==id)return;
      $("book").hidden=$("empty").hidden=$("preview").hidden=true;
      stage.classList.toggle("dual",!!right);
      compare=!!right;
      await Promise.all(files.map((file,i)=>pair[i].open(file,null,position)));
      if(session!==id)return;
      primary=pair[right?1:0];
      app.setReading(true);app.status();
      bar.replaceChildren(icon(right?"compare":"history"),heading);
      if(right){
        const link=button(T("同步"),()=>{
          sync=!sync;link.classList.toggle("selected",sync);
          link.setAttribute("aria-pressed",String(sync));
          if(sync){primary.ignore=null;primary.report()}else missing(null);
        },"selected","link");
        const diff=button(T("像素差异"),()=>{
          highlight(!showDiff);diff.classList.toggle("selected",showDiff);
          diff.setAttribute("aria-pressed",String(showDiff));
        });
        link.title=T("同步滚动开关");link.setAttribute("aria-pressed","true");
        diff.title=T("按像素标出变化区域，左红右绿");diff.id="pixels";diff.setAttribute("aria-pressed","false");
        flip=button(T("看旧版"),()=>{app.clearSearch();showSide(1-selected)});
        flip.id="flip";
        pair.forEach((reader,i)=>reader.onRender=(_,n)=>paint(i,n));
        const step=el("div","change-step");
        const prev=label(button("",()=>app.review.step(-1),"square","up"),T("上一处变化 (K)"));
        const next=label(button("",()=>app.review.step(1),"square","down"),T("下一处变化 (J)"));
        step.append(prev,next);step.hidden=true;step.id="changeStep";
        const baseLabels=relabel;
        relabel=()=>{
          baseLabels();
          label(prev,T("上一处变化 (K)"));label(next,T("下一处变化 (J)"));
          link.lastElementChild.textContent=T("同步");link.title=T("同步滚动开关");
          diff.textContent=T("像素差异");diff.title=T("按像素标出变化区域，左红右绿");
          flip.title=selected?T("正在显示新版，切换到旧版"):T("正在显示旧版，切换到新版");
          missing(missingPage);
        };
        bar.append(step,flip,link,diff);
        showSide(1);
      }
      bar.append(exit);
      $("download").hidden=!!right;
      if(!right)$("download").href=left.url;
      $("fresh").textContent=right?T("对比中"):T("历史版本");
      $("fresh").className="badge busy";
      $("fresh").hidden=false;
      app.navigation?.update();
      return files;
    }catch(err){
      if(session===id){back();fail(err)}
    }
  }
  return {open,close,align,jump,relabel:()=>relabel(),active:()=>primary};
}
