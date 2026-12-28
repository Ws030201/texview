import {T} from "./language.js";
import {$,el,button,label,toast,clamp} from "./common.js";
import {drawing,displayRegion,region} from "./marks.js";
import {locationFromHash} from "./paper-layout.js";

export function reading(app,current){
  const book=app.reader,bar=$("changeRail"),track=$("readingTrack"),scrub=$("scrub"),tip=$("scrubTip");
  let updates=[],dismissed="",revision="",titleFile=null,title="",dragging=false;
  function position(anchor,count){
    if(!anchor||!count)return;
    const right=anchor.column===1,columns=anchor.zoom==="column";
    $("prev").disabled=anchor.page<=1&&!(columns&&right);
    $("next").disabled=anchor.page>=count&&!(columns&&!right);
    label($("prev"),columns?T("上一栏"):T("上一页"));label($("next"),columns?T("下一栏"):T("下一页"));
    $("flipColumn").hidden=!columns;
    $("flipColumn").lastElementChild.textContent=right?T("右栏"):T("左栏");
    $("flipColumn").setAttribute("aria-pressed",String(right));
    const prior=book.backstack.at(-1);
    $("jumpBack").hidden=!prior||app.mode!=="pdf";
    if(prior)$("jumpBack").lastElementChild.textContent=T("返回第 ")+prior.page+T(" 页");
    track.hidden=!app.caps.preview||app.mode!=="pdf"||count<2;
    if(!track.hidden){
      scrub.max=count;
      if(!dragging)scrub.value=anchor.page;
      scrub.setAttribute("aria-valuetext",T("第 ")+anchor.page+T(" 页，共 ")+count+T(" 页"));
      $("readingFill").style.width=100*(anchor.page-1)/Math.max(1,count-1)+"%";
    }
    for(const node of bar.querySelectorAll("[data-page]"))
      node.setAttribute("aria-current",String(+node.dataset.page===anchor.page));
  }
  function status(main){
    const preview=!!app.caps.preview,reading=preview&&app.mode==="pdf"&&!!book.file;
    $("paperTitle").hidden=!preview;
    if(titleFile!==book.file){
      titleFile=book.file;title="";
      if(titleFile&&preview){
        const file=titleFile;
        file.doc.getMetadata().then(meta=>{
          if(file!==book.file||file!==titleFile)return;
          const value=String(meta.info?.Title||"").replace(/[\s\x00-\x1f]+/g," ").trim().slice(0,200);
          if(value&&!/^(untitled|document)$/i.test(value)){
            title=value;$("paperTitle").textContent=title;$("paperTitle").title=title;
          }
        }).catch(()=>{});
      }
    }
    const display=title||app.data.name||(app.caps.library?"":app.project);
    $("paperTitle").textContent=display;
    $("paperTitle").title=display;
    const writable=app.mode==="pdf"&&!!book.file;
    $("regionNote").hidden=$("quickNote").hidden=!writable;
    if(stopDrawing&&(!writable||drawingFile!==book.file))endDrawing();
    if(!reading)track.hidden=true;
    if(app.mode!=="pdf"||!book.file)$("jumpBack").hidden=true;
    if(!current().file||!["pdf","compare","history"].includes(app.mode))$("flipColumn").hidden=true;
    bar.hidden=!reading||!updates.length||dismissed===revision||!!app.data.pendingPdf;
    if(reading)position(book.anchor,book.sheets.length);
    if(preview&&app.mode==="pdf")target(main);
  }
  function target(main){
    if(!location.hash)return;
    const aim=locationFromHash(location.hash);
    const gallery=aim.gallery||aim.figure;
    if(!(book.file||(gallery&&main&&!main.pdf)))return;
    history.replaceState(null,"",location.pathname+location.search);
    if(aim.page&&book.file){
      if(aim.column!=null){book.column=aim.column;book.setZoom("column")}
      book.go(aim.page,aim.ratio);
      if(aim.page>book.sheets.length)toast(T("指定页码超出当前版本，已打开最后一页。"));
    }
    if(gallery)app.figures.target(aim.figure);
    else if(aim.find&&book.file){
      $("searchbar").hidden=false;$("query").value=aim.find;
      app.search(false,true);
    }
  }
  window.addEventListener("hashchange",()=>{
    if(app.caps.preview&&app.mode==="pdf")target(app.data.mains?.find(m=>m.path===app.main));
  });
  $("jumpBack").onclick=()=>{book.returnToAnchor();book.node.focus({preventScroll:true})};
  $("flipColumn").onclick=()=>current().flipColumn();
  function rows(list,key,baseline){
    const visible=app.caps.preview&&!!list?.length;
    updates=visible?list:[];
    revision=key||"";
    bar.replaceChildren();$("readingTicks").replaceChildren();
    bar.hidden=!visible||app.mode!=="pdf"||dismissed===revision||!!app.data.pendingPdf;
    if(!visible)return;
    const text=el("strong","",T("变化 ")+list.length+T(" 页"));
    text.prepend(el("span","rail-update",T("已更新 · ")));
    text.title=baseline==="confirmed"?T("相对于上次确认版"):T("相对于上一版");
    const chips=el("div","jump-chips");
    for(const row of list.slice(0,40)){
      const chip=button(row.b?T("第 ")+row.b+T(" 页"):T("删除 ")+row.a,()=>app.review.jump(row),"jump-chip");
      chip.dataset.page=row.b||0;
      if(!row.b)chip.classList.add("removed");
      chips.append(chip);
    }
    if(list.length>40)chips.append(button(T("还有 ")+(list.length-40)+T(" 页"),()=>$("compare").click()));
    const compare=button(T("对比"),()=>app.review.openPair(list.find(r=>r.b===book.anchor.page)||list[0]),"open-comparison","compare");
    compare.append(el("span","rail-baseline",baseline==="confirmed"?T("确认版"):T("上一版")));
    const dismiss=label(button("",()=>{dismissed=revision;bar.hidden=true},"square","close"),T("收起变化提示"));
    bar.append(text,chips,compare,dismiss);
    for(const row of list.slice(0,300)){
      if(!row.b)continue;
      const marker=el("i");
      marker.style.left="clamp(5px,"+100*(row.b-1)/Math.max(1,book.sheets.length-1)+"%,calc(100% - 5px))";
      $("readingTicks").append(marker);
    }
    if(book.file)position(book.anchor,book.sheets.length);
  }
  function hint(value){
    const page=clamp(+value,1,+scrub.max),changed=updates.some(row=>row.b===page);
    tip.hidden=false;tip.textContent=T("第 ")+page+T(" 页")+(changed?T(" · 有变化"):"");
    const dx=track.clientWidth*(page-1)/Math.max(1,+scrub.max-1);
    tip.style.left=clamp(dx,tip.offsetWidth/2+6,track.clientWidth-tip.offsetWidth/2-6)+"px";
  }
  scrub.onpointerdown=()=>{dragging=true};
  scrub.onpointermove=e=>{
    if(e.pointerType!=="mouse"||dragging)return;
    const rect=scrub.getBoundingClientRect();
    hint(Math.round((e.clientX-rect.left)/rect.width*(+scrub.max-1))+1);
  };
  scrub.oninput=()=>hint(scrub.value);
  scrub.onchange=()=>{
    dragging=false;tip.hidden=true;
    if(book.file&&app.mode==="pdf"&&+scrub.value!==book.anchor.page)book.jump(+scrub.value);
  };
  scrub.onpointercancel=scrub.onpointerup=scrub.onblur=()=>{dragging=false;tip.hidden=true};
  scrub.onpointerleave=()=>{if(!dragging)tip.hidden=true};
  const selectionButton=$("selectionNote");
  let selectionFrame,chosen;
  function selected(){
    const selection=getSelection();
    if(stopDrawing||app.mode!=="pdf"||!book.file||$("modal").open||
        !selection?.rangeCount||selection.isCollapsed)return null;
    const range=selection.getRangeAt(0);
    const pageOf=node=>(node.nodeType===1?node:node.parentElement)?.closest("#book .sheet");
    const first=pageOf(range.startContainer),last=pageOf(range.endContainer);
    if(!first||!last)return null;
    const rect=range.getBoundingClientRect(),start=first.getBoundingClientRect();
    if(rect.bottom<0||rect.top>innerHeight||!rect.width||!rect.height)return null;
    const quote=selection.toString().trim().slice(0,300);
    if(!quote)return null;
    const box=first===last?region((rect.left-start.left)/start.width,(rect.top-start.top)/start.height,
      (rect.right-start.left)/start.width,(rect.bottom-start.top)/start.height):null;
    return {rect,info:{quote,page:+first.dataset.page,endPage:+last.dataset.page,region:box,
      ratio:clamp((rect.top-start.top)/start.height-.17,0,.94),column:book.column}};
  }
  function updateSelection(){
    cancelAnimationFrame(selectionFrame);
    selectionFrame=requestAnimationFrame(()=>{
      chosen=selected();
      selectionButton.hidden=!chosen;
      if(!chosen)return;
      const rect=chosen.rect;
      const x=rect.left+(rect.width-selectionButton.offsetWidth)/2;
      const y=rect.bottom+12+selectionButton.offsetHeight<innerHeight-65?rect.bottom+10:rect.top-selectionButton.offsetHeight-10;
      selectionButton.style.left=clamp(x,8,innerWidth-selectionButton.offsetWidth-8)+"px";
      selectionButton.style.top=clamp(y,8,innerHeight-selectionButton.offsetHeight-12)+"px";
    });
  }
  document.addEventListener("selectionchange",updateSelection);
  book.node.addEventListener("scroll",()=>{if(chosen)updateSelection()},{passive:true});
  window.addEventListener("resize",()=>{if(chosen)updateSelection()});
  selectionButton.onpointerdown=e=>e.preventDefault();
  selectionButton.onclick=()=>{
    if(!chosen)return;
    const context=chosen.info;
    selectionButton.hidden=true;getSelection()?.removeAllRanges();
    app.review.annotate(context);
  };
  let stopDrawing,drawingFile;
  const startMark=$("regionNote"),marker=el("span","region-marker");
  function endDrawing(){
    stopDrawing?.();stopDrawing=null;drawingFile=null;
    book.node.classList.remove("marking");marker.remove();
    startMark.setAttribute("aria-pressed","false");$("markNotice").hidden=true;
  }
  function beginDrawing(){
    if(stopDrawing){endDrawing();return}
    if(!book.file)return;
    drawingFile=book.file;
    getSelection()?.removeAllRanges();
    book.node.classList.add("marking");
    startMark.setAttribute("aria-pressed","true");$("markNotice").hidden=false;
    stopDrawing=drawing(book.node,e=>e.target.closest(".sheet:not(.loading)"),(sheet,box)=>{
      if(marker.parentElement!==sheet)sheet.append(marker);
      displayRegion(marker,box);
    },(sheet,region)=>{
      endDrawing();
      app.review.annotate({page:+sheet.dataset.page,region,
        ratio:Math.max(0,region.y-.15),column:+(region.x+region.w/2>=.5)});
    });
  }
  startMark.onclick=beginDrawing;
  $("cancelMark").onclick=endDrawing;
  document.addEventListener("keydown",e=>{
    if(stopDrawing&&e.key==="Enter"){
      e.preventDefault();e.stopImmediatePropagation();endDrawing();app.review.annotate();return;
    }
    if(stopDrawing&&e.key==="Escape"){e.preventDefault();e.stopImmediatePropagation();endDrawing()}
  },true);
  document.addEventListener("pointerdown",e=>{
    if(stopDrawing&&!book.node.contains(e.target)&&!startMark.contains(e.target))endDrawing();
  },true);
  $("writeNote").onpointerdown=e=>{if(chosen)e.preventDefault()};
  $("quickNote").onclick=()=>{endDrawing();app.review.annotate(selected()?.info)};
  document.addEventListener("keydown",e=>{
    if(e.isComposing||e.ctrlKey||e.altKey||e.metaKey||$("modal").open||
       /INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return;
    if(e.key.toLowerCase()==="r"&&!startMark.hidden){e.preventDefault();if(!e.repeat)beginDrawing()}
    if(e.key.toLowerCase()==="n"&&!$("quickNote").hidden){e.preventDefault();$("quickNote").click()}
  });

  return {position,status,rows};
}
