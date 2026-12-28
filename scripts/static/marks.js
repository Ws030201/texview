import {T,english} from "./language.js";
import {button,clamp,el,label} from "./common.js";

// All coordinates are fractions of the actual media box, never of the viewport.
// A point has zero width and height. No image data is stored or exported.
const unit=n=>Math.round(clamp(n,0,1)*10000)/10000;
export function region(x,y,u=x,v=y){
  if(![x,y,u,v].every(Number.isFinite))return null;
  const l=unit(Math.min(x,u)),t=unit(Math.min(y,v));
  const w=unit(unit(Math.max(x,u))-l),h=unit(unit(Math.max(y,v))-t);
  return {x:l,y:t,w,h};
}
export function describeRegion(box){
  if(!box)return "";
  const pct=n=>Math.round(n*1000)/10+"%";
  const axis=(a,b)=>pct(a)+(b?"–"+pct(a+b):"");
  const i=Math.min(2,Math.floor(3*(box.x+box.w/2))),j=Math.min(2,Math.floor(3*(box.y+box.h/2)));
  const name=(english?
    ["top left","top center","top right","middle left","center","middle right","bottom left","bottom center","bottom right"]:
    ["左上","上方","右上","左侧","中央","右侧","左下","下方","右下"])[j*3+i];
  return name+" · x "+axis(box.x,box.w)+", y "+axis(box.y,box.h);
}
export function displayRegion(node,box){
  node.hidden=!box;
  if(!box)return;
  node.classList.toggle("pin",!box.w&&!box.h);
  for(const [k,v] of Object.entries({left:box.x,top:box.y,width:box.w,height:box.h}))
    node.style[k]=100*v+"%";
}

// Pointer capture keeps a drag on its starting page, even over an adjacent page.
// Ignore pinch, pen barrel buttons and cancelled gestures.
export function drawing(root,surface,paint,finish){
  let drag=null;
  function coords(e){
    const r=drag.frame.getBoundingClientRect();
    return [unit((e.clientX-r.left)/r.width),unit((e.clientY-r.top)/r.height)];
  }
  function start(e){
    if(drag||e.button!==0||e.isPrimary===false)return;
    const frame=surface(e);
    if(!frame||!frame.clientWidth||!frame.clientHeight)return;
    e.preventDefault();
    drag={frame,id:e.pointerId,x:e.clientX,y:e.clientY};
    drag.start=coords(e);
    try{root.setPointerCapture(e.pointerId)}catch{}
    paint(frame,region(...drag.start));
  }
  function move(e){
    if(!drag||e.pointerId!==drag.id)return;
    const b=Math.abs(e.clientX-drag.x)<5||Math.abs(e.clientY-drag.y)<5?
      region(...drag.start):region(...drag.start,...coords(e));
    paint(drag.frame,b);
    if(e.type==="pointerup"){
      const {frame}=drag;drag=null;
      finish(frame,b);
    }
  }
  function cancel(e){
    if(!drag||drag.id!==e.pointerId)return;
    const {frame}=drag;drag=null;
    paint(frame,null);
  }
  const handlers={pointerdown:start,pointermove:move,pointerup:move,pointercancel:cancel,lostpointercapture:cancel};
  for(const [key,fn] of Object.entries(handlers))root.addEventListener(key,fn,true);
  return ()=>{
    if(drag&&root.hasPointerCapture(drag.id))root.releasePointerCapture(drag.id);
    drag=null;
    for(const [key,fn] of Object.entries(handlers))root.removeEventListener(key,fn,true);
  };
}

// Excerpts are cropped previews. Report their coordinates on the full manuscript page.
export function pageRegion(box,crop){
  if(!box||!crop)return box;
  const {x,y,w,h}=crop;
  return region(x+w*box.x,y+h*box.y,x+w*(box.x+box.w),y+h*(box.y+box.h));
}

// Explicit, local PNG download. Limit a pin to its neighborhood and a box to
// its surrounding context. This function is never called by Save or Copy list.
export function cropBounds(box){
  const margin=(n,size)=>Math.max(n/size,.04);
  const dx=box.w?margin(box.w,5):.18,dy=box.h?margin(box.h,5):.14;
  return region(box.x-dx,box.y-dy,box.x+box.w+dx,box.y+box.h+dy);
}
async function downloadMark(media,w,h,box,name){
  const crop=cropBounds(box),left=Math.floor(w*crop.x),top=Math.floor(h*crop.y);
  const cw=Math.min(w-left,Math.ceil(w*crop.w)),ch=Math.min(h-top,Math.ceil(h*crop.h));
  const scale=Math.min(1,2400/Math.max(cw,ch),Math.sqrt(4200000/(cw*ch)));
  const canvas=el("canvas");
  canvas.width=Math.max(1,Math.round(cw*scale));canvas.height=Math.max(1,Math.round(ch*scale));
  const ctx=canvas.getContext("2d");
  ctx.fillStyle="#fff";ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.drawImage(media,left,top,cw,ch,0,0,canvas.width,canvas.height);
  const x=(box.x*w-left)*scale,y=(box.y*h-top)*scale;
  const stroke=Math.max(2,Math.min(7,canvas.width/240));
  for(const [color,lineWidth] of [["#fff",stroke*2.2],["#00755e",stroke]]){
    ctx.strokeStyle=color;ctx.lineWidth=lineWidth;
    if(box.w||box.h){
      ctx.strokeRect(x,y,box.w*w*scale,box.h*h*scale);
    }else{
      ctx.beginPath();ctx.arc(x,y,stroke*3,0,Math.PI*2);ctx.stroke();
    }
  }
  const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));
  if(!blob)throw new Error("PNG");
  const link=el("a");
  const file=String(name||"texview").replace(/[^\p{L}\p{N}._-]+/gu,"-").slice(0,64);
  link.download=file+"-mark-"+Math.round(box.x*100)+"-"+Math.round(box.y*100)+".png";
  link.href=URL.createObjectURL(blob);link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
export function markPreview(container,media,initial,update,name){
  const tools=el("div","mark-tools"),viewport=el("div","mark-viewport");
  const frame=el("div","mark-frame"),marker=el("span","region-marker");
  frame.tabIndex=0;
  frame.setAttribute("aria-label",T("拖动框选或点按标记。方向键移动，按住 Shift 调整大小。"));
  const w=media.naturalWidth||media.width,h=media.naturalHeight||media.height;
  let zoom=1,selected=initial,pan=false;
  frame.append(media,marker);viewport.append(frame);
  const smaller=label(button("",()=>scale(zoom/1.5),"square","minus"),T("缩小"));
  const larger=label(button("",()=>scale(zoom*1.5),"square","plus"),T("放大"));
  const reset=button("",()=>scale(1),"mark-zoom");
  label(reset,T("适合窗口"));
  const download=label(button(T("标记图"),async()=>{
    if(!selected)return;
    try{await downloadMark(media,w,h,selected,name)}
    catch{hint.textContent=T("无法生成标记图，请重新打开后再试。")}
  },"mark-download","download"),T("下载标记附近的画面为 PNG（含周边内容）"));
  download.id="exportMark";
  const clear=button(T("清除标记"),()=>select(null),"clear-mark");
  const hand=label(button("",()=>mode(!pan),"square","hand"),T("移动画面"));
  function mode(value){
    pan=value;
    hand.setAttribute("aria-pressed",String(pan));
    frame.classList.toggle("pan",pan);
    hint.textContent=pan?T("拖动画面，再点手掌可继续标记"):T("拖动框选，点按标记");
  }
  const hint=el("span","grow");
  tools.append(hint,download,clear,hand,smaller,reset,larger);
  container.replaceChildren(viewport,tools);
  mode(false);
  function fit(){
    const available=viewport.clientWidth,high=viewport.clientHeight;
    if(!available||!high)return;
    const s=Math.min(available/w,high/h)*zoom;
    frame.style.width=w*s+"px";frame.style.height=h*s+"px";
    reset.textContent=Math.round(zoom*100)+"%";
    smaller.disabled=zoom<=1;larger.disabled=zoom>=5;hand.disabled=zoom<=1;
    if(zoom<=1)mode(false);
  }
  function scale(factor){
    const center=(offset,size,whole)=>clamp((offset+size/2)/whole,0,1);
    const x=selected?selected.x+selected.w/2:center(viewport.scrollLeft,viewport.clientWidth,viewport.scrollWidth);
    const y=selected?selected.y+selected.h/2:center(viewport.scrollTop,viewport.clientHeight,viewport.scrollHeight);
    zoom=clamp(factor,1,5);fit();
    viewport.scrollLeft=x*viewport.scrollWidth-viewport.clientWidth/2;
    viewport.scrollTop=y*viewport.scrollHeight-viewport.clientHeight/2;
  }
  function select(box){
    selected=box;clear.disabled=download.disabled=!box;displayRegion(marker,box);
    update(box);
  }
  clear.disabled=download.disabled=!initial;displayRegion(marker,initial);
  const stop=drawing(frame,()=>pan?null:frame,(_,box)=>displayRegion(marker,box||selected),(_,box)=>select(box));
  let origin;
  frame.onpointerdown=e=>{
    if(!pan||e.button!==0||!e.isPrimary)return;
    e.preventDefault();frame.setPointerCapture(e.pointerId);
    origin=[e.clientX+viewport.scrollLeft,e.clientY+viewport.scrollTop,e.pointerId];
  };
  frame.onpointermove=e=>{
    if(origin?.[2]!==e.pointerId)return;
    viewport.scrollLeft=origin[0]-e.clientX;
    viewport.scrollTop=origin[1]-e.clientY;
  };
  frame.onpointerup=frame.onpointercancel=frame.onlostpointercapture=()=>{origin=null};
  frame.onkeydown=e=>{
    if(e.key==="Delete"||e.key==="Backspace"){e.preventDefault();select(null);return}
    const delta={ArrowLeft:[-.01,0],ArrowRight:[.01,0],ArrowUp:[0,-.01],ArrowDown:[0,.01]}[e.key];
    if(!delta)return;
    e.preventDefault();
    const [dx,dy]=delta;
    const {x,y,w,h}=selected||region(.4,.4,.6,.6);
    const l=clamp(x+dx,0,1-w),t=clamp(y+dy,0,1-h);
    select(e.shiftKey?region(x,y,x+Math.max(.01,w+dx),y+Math.max(.01,h+dy)):region(l,t,l+w,t+h));
  };
  const observer=new ResizeObserver(fit);
  observer.observe(viewport);fit();
  return {
    next(){
      if(selected){
        const prior=el("span","region-marker prior-mark");
        displayRegion(prior,selected);frame.insertBefore(prior,marker);
      }
      mode(false);select(null);
    },
    dispose(){observer.disconnect();stop()}
  };
}

// Briefly show the saved location when following a comment, across zoom and rerenders.
export function highlight(parent,box,media=null){
  parent.querySelector(".region-recall")?.remove();
  if(!box)return;
  const holder=el("div","region-recall"),mark=el("span","region-marker");
  displayRegion(mark,box);
  holder.append(mark);parent.append(holder);
  let resize;
  if(media){
    const place=()=>{
      // A constrained image can have letterboxing inside its object-fit box.
      const w=media.naturalWidth||media.width,h=media.naturalHeight||media.height;
      const k=Math.min(media.offsetWidth/w,media.offsetHeight/h);
      holder.style.left=media.offsetLeft+(media.offsetWidth-w*k)/2+"px";
      holder.style.top=media.offsetTop+(media.offsetHeight-h*k)/2+"px";
      holder.style.width=w*k+"px";holder.style.height=h*k+"px";
    };
    place();resize=new ResizeObserver(place);resize.observe(media);resize.observe(parent);
  }
  setTimeout(()=>{resize?.disconnect();holder.remove()},6500);
}
