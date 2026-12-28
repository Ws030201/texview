import {T} from "./language.js";
import "./compat.mjs";
import {normalize,searchPage} from "./text-search.js";
import {getDocument,GlobalWorkerOptions,PDFDataRangeTransport,TextLayer} from "./vendor/pdfjs/pdf.mjs";
import {el,clamp,store,sleep,fail,toast} from "./common.js";
import {inkBounds,combineBounds,readingFrame,turnTarget,resolveDestination,internalRect} from "./paper-layout.js";

const resources=new URL("./vendor/pdfjs/",import.meta.url);
GlobalWorkerOptions.workerSrc=new URL("./worker.mjs",import.meta.url).href;
const STOP=()=>new DOMException("Cancelled","AbortError");
const idle=()=>new Promise(r=>("requestIdleCallback" in window)?
  requestIdleCallback(()=>r(),{timeout:100}):setTimeout(r,12));

/** The Mozilla Firefox distribution deliberately delegates HTTP to its host.
 * Pin requests to an ETag so chunks from two builds cannot be mixed. */
class Transport extends PDFDataRangeTransport{
  constructor(length,bytes,url,etag,controller,onError){
    super(length,bytes,true);
    Object.assign(this,{url,etag,controller,onError});
  }
  async requestDataRange(begin,end){
    const signal=this.controller.signal;
    try{
      const response=await fetch(this.url,{signal,headers:{
        "Range":"bytes="+begin+"-"+(end-1),"If-Match":this.etag
      }});
      if(response.status!==206 || response.headers.get("ETag")!==this.etag)
        throw new Error(T("PDF 已更新，正在重新加载"));
      const data=new Uint8Array(await response.arrayBuffer());
      if(data.length!==end-begin)throw new Error(T("PDF 数据不完整"));
      if(!signal.aborted)this.onDataRange(begin,data);
    }catch(error){ if(!signal.aborted)this.onError(error); }
  }
  abort(){ this.controller.abort(); }
}

export async function loadPDF(url,controller=new AbortController(),onError=fail){
  const signal=controller.signal;
  const r=await fetch(url,{headers:{Range:"bytes=0-262143"},signal,cache:"no-store"});
  if(!r.ok)throw new Error(r.status===412?T("PDF 正在更新，请稍候"):T("打开 PDF 失败 (")+r.status+")");
  const content=r.headers.get("Content-Range")||"";
  const length=Number(content.split("/")[1]);
  const data=new Uint8Array(await r.arrayBuffer());
  let task;
  const params={cMapUrl:resources+"cmaps/",cMapPacked:true,standardFontDataUrl:resources+"standard_fonts/",
    wasmUrl:resources+"wasm/",iccUrl:resources+"iccs/",disableWorkerRendering:true,
    enableWebGPU:false,isEvalSupported:false,enableXfa:false,disableAutoFetch:true,disableStream:true};
  if(r.status===206 && length>data.length){
    params.range=new Transport(length,data,url,r.headers.get("ETag"),controller,error=>{
      onError(error);
      task?.destroy().catch(()=>{});
    });
  }else params.data=data;
  if(signal.aborted)throw STOP();
  task=getDocument(params);
  const destroy=()=>{task.destroy().catch(()=>{});};
  signal.addEventListener("abort",destroy,{once:true});
  task.onPassword=()=>{onError(new Error(T("PDF 已加密，请提供可直接阅读的版本")));destroy()};
  let doc;
  try{doc=await task.promise;}
  catch(e){destroy();throw signal.aborted?STOP():e;}
  if(!doc.numPages || doc.numPages>20000){
    destroy();
    throw new Error(T("PDF 页数超出可预览范围"));
  }
  return {doc,url,controller,close(){controller.abort();}};
}

export async function raster(page,scale,maxPixels=8000000,register=()=>{}){
  const view=page.getViewport({scale});
  const k=Math.min(1,Math.sqrt(maxPixels/(view.width*view.height)),8192/Math.max(view.width,view.height));
  const vp=page.getViewport({scale:scale*k});
  const canvas=el("canvas");
  canvas.width=Math.max(1,Math.floor(vp.width));
  canvas.height=Math.max(1,Math.floor(vp.height));
  const ctx=canvas.getContext("2d",{alpha:false});
  const task=page.render({canvasContext:ctx,canvas,viewport:vp,background:"#fff"});
  register(task);
  await task.promise;
  return canvas;
}

// One lightweight placeholder per page. Retain canvases only near the viewport.
export class Reader{
  constructor(node,onPosition=()=>{}){
    this.node=node;
    this.onPosition=onPosition;
    this.reset();
    this.observer=new IntersectionObserver(entries=>{
      for(const entry of entries){
        const sheet=entry.target;
        if(!this.node.contains(sheet))continue;
        if(entry.isIntersecting){
          this.visible.add(sheet);
          this.render(sheet);
        }else{
          this.visible.delete(sheet);
          this.release(sheet);
        }
      }
    },{root:node,rootMargin:"55% 0px"});
    this.resize=new ResizeObserver(()=>{
      if(!this.file || node.hidden || !node.clientWidth)return;
      if(this.lastWidth!==node.clientWidth || this.lastHeight!==node.clientHeight){
        if(this.autoZoom)this.zoom=this.defaultZoom();
        this.layout(this.anchor);
      }
    });
    this.resize.observe(node);
    node.addEventListener("scroll",()=>{
      if(this.frame)return;
      this.frame=requestAnimationFrame(()=>{
        this.frame=0;
        if(this.file&&!node.hidden)this.report();
      });
    },{passive:true});
    node.addEventListener("wheel",e=>{
      if(!this.file || !(e.ctrlKey||e.metaKey))return;
      e.preventDefault();
      const step=e.deltaY<0?1:-1;
      if(this.onWheelZoom)this.onWheelZoom(step);else this.zoomBy(step);
    },{passive:false});
  }
  reset(){
    this.openId=Symbol();
    this.observer?.disconnect();
    this.sheets?.forEach(s=>this.release(s));
    this.sheets=[];this.visible=new Set();this.file=null;
    this.node.replaceChildren();
    this.anchor={page:1,ratio:0,x:0};
    this.column=0;this.bounds=null;this.measurement=null;this.backstack=[];this.linkID=0;
    this.matches=[];this.selected=-1;this.searchGeneration=(this.searchGeneration||0)+1;
    this.onRender=null;
  }
  defaultZoom(){
    const paperPhone=this.node.id==="book"&&innerWidth<=760&&document.body.classList.contains("paper-preview");
    return paperPhone?"body":innerWidth>1000?"1":"width";
  }
  async open(file,key,state){
    const id=this.openId=Symbol();
    const first=await file.doc.getPage(1);
    if(this.openId!==id||file.controller.signal.aborted)throw STOP();
    this.reset();
    this.file=file;
    this.key=key;
    this.node.hidden=false;
    const saved=state || (key&&store(key)) || {};
    this.autoZoom=this.node.id==="book"&&(!saved.zoom||saved.autoZoom===true);
    this.zoom=this.autoZoom?this.defaultZoom():saved.zoom||this.defaultZoom();
    this.column=this.zoom==="column"&&saved.column===1?1:0;
    const vp=first.getViewport({scale:1});
    this.width=vp.width;this.height=vp.height;
    const frag=document.createDocumentFragment();
    for(let i=1;i<=file.doc.numPages;i++){
      const s=el("div","sheet loading");
      s.dataset.page=i;s.setAttribute("aria-label",T("第 ")+i+T(" 页"));
      s.dims=[vp.width,vp.height];
      frag.append(s);
      this.sheets.push(s);
    }
    this.node.append(frag);
    this.layout(saved);
    this.sheets.forEach(s=>this.observer.observe(s));
  }
  release(s){
    s.pending?.cancel();
    s.layer?.cancel();
    s.pending=s.layer=null;
    if(s.renderID){
      s.renderID=null;
      for(const c of s.querySelectorAll("canvas")) c.width=c.height=0;
      s.replaceChildren();
      s.classList.add("loading");
      s.pdfPage?.cleanup();
      s.pdfPage=null;
    }
  }
  fitted(){return this.zoom==="body"||this.zoom==="column"}
  measure(currentPage){
    if(this.bounds||this.measurement||!this.file)return;
    const file=this.file;
    const samples=[...new Set([currentPage||1,1,2])].filter(n=>n>=1&&n<=file.doc.numPages);
    this.measurement=(async()=>{
      const result=[];
      for(const n of samples){
        if(this.file!==file||file.controller.signal.aborted)return;
        try{
          const page=await file.doc.getPage(n);
          const width=page.getViewport({scale:1}).width;
          const canvas=await raster(page,360/width,220000);
          const w=canvas.width,h=canvas.height;
          result.push(inkBounds(canvas.getContext("2d").getImageData(0,0,w,h).data,w,h));
          canvas.width=canvas.height=0;
        }catch{ /* Fall back to a conservative inset on an unreadable sample. */ }
      }
      if(this.file!==file||file.controller.signal.aborted)return;
      this.bounds=combineBounds(result);
      if(this.fitted()&&!this.node.hidden)this.layout(this.current());
    })();
  }
  turn(direction){
    if(!this.file)return;
    const target=turnTarget(this.anchor.page,this.sheets.length,this.column,direction,this.zoom==="column");
    this.column=target.column;
    this.go(target.page);
  }
  flipColumn(){
    if(this.zoom!=="column")return;
    this.column=1-this.column;
    this.go(this.anchor.page,this.anchor.ratio);
  }
  remember(){
    const before=this.current();
    const last=this.backstack.at(-1);
    if(!last||last.page!==before.page||last.column!==before.column||Math.abs(last.ratio-before.ratio)>.02)
      this.backstack.push(before);
    if(this.backstack.length>18)this.backstack.shift();
  }
  jump(page,ratio=0,column=0){
    if(!this.file||this.node.hidden)return;
    this.remember();
    if(this.zoom==="column")this.column=column;
    this.go(page,ratio,0);
  }
  returnToAnchor(){
    const prior=this.backstack.pop();
    if(!prior||!this.file)return;
    this.column=prior.column||0;
    this.autoZoom=!!prior.autoZoom;
    if(prior.zoom!==this.zoom){this.zoom=prior.zoom;this.layout(prior)}
    else this.go(prior.page,prior.ratio,prior.x);
  }
  async internalLinks(sheet,renderID,page,vp){
    const file=this.file;
    const links=await page.getAnnotations({intent:"display"});
    if(sheet.renderID!==renderID||this.file!==file)return;
    const layer=el("div","pdf-links");
    for(const link of links.slice(0,1500)){
      const box=internalRect(link,vp);
      if(!box)continue;
      const button=el("button","pdf-link");
      button.type="button";
      button.title=T("跳转到文内引用");
      button.setAttribute("aria-label",button.title);
      for(const [key,value] of Object.entries(box))button.style[key]=(value*100)+"%";
      button.onclick=async()=>{
        const id=++this.linkID;
        let target;
        try{target=await resolveDestination(file.doc,link.dest)}catch{}
        if(id!==this.linkID||this.file!==file||this.node.hidden)return;
        if(target)this.jump(target.page,target.ratio,target.column);
        else toast(T("此引用在 PDF 中没有可用的目标。"));
      };
      layer.append(button);
    }
    if(layer.childElementCount)sheet.append(layer);
  }

  layout(position=this.anchor){
    if(!this.file||this.node.hidden||!this.node.clientWidth)return;
    const style=getComputedStyle(this.node);
    this.lastWidth=this.node.clientWidth;
    this.lastHeight=this.node.clientHeight;
    this.pad=parseFloat(style.paddingTop);
    const w=(this.lastWidth-2*this.pad-1)/this.width;
    const h=(this.lastHeight-2*this.pad-1)/this.height;
    if(this.fitted()){
      this.measure(position.page);
      const frame=readingFrame(this.bounds,this.zoom,this.column);
      this.scale=w/(frame.right-frame.left);
    }else this.scale=this.zoom==="width"?w:this.zoom==="page"?Math.min(w,h):Number(this.zoom)*4/3;
    this.scale=clamp(this.scale,.08,6);
    for(const s of this.sheets){
      this.release(s);
      this.setDims(s);
    }
    this.go(position.page||1,position.ratio||0,position.x||0);
    for(const s of this.visible)this.render(s);
  }
  setDims(s){
    s.style.width=s.dims[0]*this.scale+"px";
    s.style.height=s.dims[1]*this.scale+"px";
    if(s===this.sheets[this.sheets.length-1]){
      s.style.marginBottom=Math.max(0,this.lastHeight-2*this.pad-s.dims[1]*this.scale)+"px";
    }
  }
  async render(s){
    if(!this.file || s.renderID || this.node.hidden)return;
    const id=s.renderID=Symbol();
    const pageNo=+s.dataset.page;
    try{
      const page=await this.file.doc.getPage(pageNo);
      if(s.renderID!==id)return;
      s.pdfPage=page;
      const vp=page.getViewport({scale:this.scale});
      const w=vp.width/this.scale,h=vp.height/this.scale;
      if(Math.abs(w-s.dims[0])>0.1||Math.abs(h-s.dims[1])>0.1){
        const prev=s.offsetHeight;
        s.dims=[w,h];this.setDims(s);
        if(pageNo<this.anchor.page)this.node.scrollTop+=s.offsetHeight-prev;
      }
      const pixels=innerWidth<760?3500000:7200000;
      const canvas=await raster(page,this.scale*Math.min(2,window.devicePixelRatio||1),pixels,t=>s.pending=t);
      if(s.renderID!==id)return;
      s.pending=null;
      s.classList.remove("loading");
      canvas.setAttribute("aria-hidden","true");
      s.append(canvas);
      this.onRender?.(s,pageNo);
      if(this.node.id==="book")this.internalLinks(s,id,page,vp).catch(()=>{});
      const layer=el("div","textLayer");
      layer.style.setProperty("--total-scale-factor",vp.scale*(vp.userUnit||1));
      s.append(layer);
      const text=s.layer=new TextLayer({textContentSource:page.streamTextContent(),container:layer,viewport:vp});
      await text.render();
      if(s.renderID===id)this.mark(s);
    }catch(err){
      if(s.renderID!==id||err.name==="RenderingCancelledException")return;
      if(!s.querySelector("canvas")){
        s.classList.remove("loading");
        s.append(el("p","hint",T("本页渲染失败 · ")+err.message));
        fail(err);
      }
    }
  }
  relabel(){
    for(const sheet of this.sheets)sheet.setAttribute("aria-label",T("第 ")+sheet.dataset.page+T(" 页"));
    for(const target of this.node.querySelectorAll(".pdf-link")){
      target.title=T("跳转到文内引用");
      target.setAttribute("aria-label",target.title);
    }
  }
  current(){
    if(!this.sheets.length)return this.anchor;
    const top=this.node.scrollTop+this.pad;
    let lo=0,hi=this.sheets.length;
    const line=top+Math.min(this.node.clientHeight*.46,this.height*this.scale*.46,440);
    while(lo<hi){
      const mid=(lo+hi)>>1;
      if(this.sheets[mid].offsetTop<=line)lo=mid+1;else hi=mid;
    }
    const s=this.sheets[Math.max(0,lo-1)];
    return {page:+s.dataset.page,ratio:(top-s.offsetTop)/Math.max(1,s.offsetHeight),
      x:this.node.scrollLeft/Math.max(1,this.node.scrollWidth),zoom:this.zoom,column:this.column,autoZoom:this.autoZoom};
  }
  report(){
    this.anchor=this.current();
    if(this.key)store(this.key,this.anchor);
    this.onPosition(this.anchor,this.sheets.length);
  }
  go(number,ratio=0,x=this.anchor.x||0){
    if(!this.sheets.length)return;
    const s=this.sheets[clamp(Math.round(number)||1,1,this.sheets.length)-1];
    this.node.scrollTop=s.offsetTop-this.pad+ratio*s.offsetHeight;
    if(this.fitted()){
      const frame=readingFrame(this.bounds,this.zoom,this.column);
      if(this.zoom==="column"){
        // Keep the facing column behind the edge of the viewport.
        const inset=Math.min(this.pad,3);
        this.node.scrollLeft=this.column?s.offsetLeft+frame.left*s.offsetWidth-inset:
          s.offsetLeft+frame.right*s.offsetWidth+inset-this.node.clientWidth;
      }else this.node.scrollLeft=s.offsetLeft+frame.left*s.offsetWidth-this.pad;
    }else this.node.scrollLeft=x*this.node.scrollWidth;
    this.report();
  }
  setZoom(value){
    this.autoZoom=false;
    this.zoom=String(value);
    if(this.zoom!=="column")this.column=0;
    this.layout();
  }
  zoomBy(step){
    const values=[.5,.75,1,1.25,1.5,2,3,4],now=this.scale*.75;
    this.setZoom(step>0?values.find(n=>n>now+.005)||4:values.reverse().find(n=>n<now-.005)||.5);
  }
  async search(query,onResult,preservePage=0){
    const generation=++this.searchGeneration;
    this.matches=[];this.selected=-1;
    const q=normalize(query);
    for(const s of this.visible)this.mark(s);
    if(!q||!this.file){onResult(0,true);return;}
    for(let i=1;i<=this.sheets.length;i++){
      const page=await this.file.doc.getPage(i);
      if(this.searchGeneration!==generation)return;
      const content=await page.getTextContent();
      if(this.searchGeneration!==generation)return;
      searchPage(content.items,i,q,this.matches);
      if(this.matches.length&&this.selected<0&&!preservePage)this.move(1);
      const s=this.sheets[i-1];
      if(this.visible.has(s))this.mark(s);
      if(this.matches.length>=5000)break;
      onResult(this.matches.length,false);
      if(i%4===0)await idle();
    }
    if(this.searchGeneration===generation){
      if(preservePage&&this.matches.length){
        let best=0;
        for(let i=1;i<this.matches.length;i++){
          if(Math.abs(this.matches[i].page-preservePage)<Math.abs(this.matches[best].page-preservePage))best=i;
        }
        this.selected=best;
        for(const node of this.visible)this.mark(node);
      }
      onResult(this.matches.length,true);
    }
  }
  mark(s){
    if(!s.layer)return;
    const hits=this.matches.filter(h=>h.page===+s.dataset.page);
    let offset=0;
    for(const span of s.layer.textDivs){
      const text=span.textContent||"";
      const end=offset+text.length;
      let pos=0;
      if(span.childElementCount)span.textContent=text;
      for(const hit of hits){
        if(hit.end<=offset||hit.start>=end)continue;
        if(!pos)span.replaceChildren();
        const a=Math.max(0,hit.start-offset),b=Math.min(text.length,hit.end-offset);
        span.append(text.slice(pos,a),el("mark",this.selected===hit.id?"current":"",text.slice(a,b)));
        pos=b;
      }
      if(pos)span.append(text.slice(pos));
      offset=end;
    }
  }
  move(step){
    if(!this.matches.length)return;
    this.selected=(this.selected+step+this.matches.length)%this.matches.length;
    const hit=this.matches[this.selected],s=this.sheets[hit.page-1];
    this.go(hit.page);
    for(const node of this.visible)this.mark(node);
    const file=this.file,generation=this.searchGeneration;
    const focus=attempt=>{
      if(this.matches[this.selected]!==hit||this.file!==file||this.node.hidden||
         this.searchGeneration!==generation||this.anchor.page!==hit.page)return;
      const m=s.querySelector("mark.current");
      if(!m){
        if(attempt<40)setTimeout(()=>focus(attempt+1),90);
        return;
      }
      const rect=m.getBoundingClientRect(),sheet=s.getBoundingClientRect();
      if(this.zoom==="column"){
        const center=(rect.left+rect.width/2-sheet.left)/sheet.width;
        this.column=center>=readingFrame(this.bounds,"column",1).left?1:0;
      }
      // Keep text below the search controls without scrolling the whole app.
      let ratio=(rect.top-sheet.top-this.node.clientHeight*.36)/sheet.height;
      const max=1-Math.min(.46,this.node.clientHeight*.46/sheet.height,440/sheet.height);
      this.go(hit.page,clamp(ratio,0,max));
      if(!this.fitted())m.scrollIntoView({block:"nearest",inline:"nearest"});
    };
    if(this.fitted()&&this.measurement&&!this.bounds){
      Promise.race([this.measurement,sleep(800)]).then(()=>focus(0));
    }else focus(0);
  }
}

export function thumbnails(container,reader,select){
  const file=reader.file;
  container.replaceChildren();
  if(!file)return ()=>{};
  let cancelled=false;
  const observer=new IntersectionObserver(async entries=>{
    for(const entry of entries){
      const box=entry.target;
      if(!entry.isIntersecting){box.replaceChildren();box.job=null; continue;}
      if(box.job)continue;
      const job=box.job=Symbol();
      try{
        const page=await file.doc.getPage(+box.dataset.no);
        if(cancelled||job!==box.job)return;
        const vp=page.getViewport({scale:1});
        box.style.aspectRatio=vp.width+"/"+vp.height;
        const canvas=await raster(page,220/vp.width,180000);
        if(!cancelled&&box.job===job)box.replaceChildren(canvas);
      }catch{ /* navigation may close the document during a render */ }
    }
  },{root:container.closest(".pane")||container,rootMargin:"100px"});
  for(let n=1;n<=file.doc.numPages;n++){
    const b=el("button","thumb"),box=el("div");
    box.style.aspectRatio=reader.width+"/"+reader.height;
    box.dataset.no=n;b.dataset.no=n;
    b.setAttribute("aria-current",String(n===reader.anchor.page));
    b.append(box,el("span","",n));
    b.onclick=()=>select(n);
    container.append(b);
    observer.observe(box);
  }
  container.querySelector('[aria-current="true"]')?.scrollIntoView({block:"center"});
  return ()=>{cancelled=true;observer.disconnect();container.replaceChildren()};
}
