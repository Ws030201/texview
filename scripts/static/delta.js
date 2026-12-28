import {T} from "./language.js";
/* A monotonically increasing set of unique anchors keeps insertions local.
   Store only compact comparison keys in memory, never canvases or page text. */
export function align(a,b){
  const positions=items=>{
    const at=new Map();
    items.forEach((item,i)=>at.set(item.key,at.has(item.key)?-1:i));
    return at;
  };
  const left=positions(a),right=positions(b),ends=[],trail=[];
  for(let i=0;i<a.length;i++){
    const key=a[i].key,j=right.get(key);
    if(!key||left.get(key)!==i||j==null||j<0)continue;
    let lo=0,hi=ends.length;
    while(lo<hi){
      const m=(lo+hi)>>1;
      if(trail[ends[m]].j<j)lo=m+1;else hi=m;
    }
    ends[lo]=trail.push({i,j,prev:ends[lo-1]})-1;
  }
  const anchors=[{i:a.length,j:b.length}];
  for(let k=ends.at(-1);k!=null;k=trail[k].prev)anchors.push(trail[k]);
  const rows=[];
  let x=0,y=0;
  const paired=(uncertain=false)=>{
    const first=a[x++],second=b[y++];
    rows.push({a:x,b:y,kind:first.key===second.key?"same":"changed",
      uncertain:uncertain&&first.key!==second.key&&similarity(first,second)<.35});
  };
  for(const {i,j} of anchors.reverse()){
    // Keep repeated identical headers or blank pages on either edge of a gap.
    while(x<i&&y<j&&a[x].key===b[y].key)paired();
    let end=0;
    while(x<i-end&&y<j-end&&a[i-1-end].key===b[j-1-end].key)end++;
    const ambiguous=i-end>x&&j-end>y&&(i-x!==j-y||i-x>1);
    if(ambiguous&&i-x!==j-y&&(i-end-x)*(j-end-y)<=2500){
      for(const point of nearby(a.slice(x,i-end),b.slice(y,j-end),x,y)){
        while(x<point.x&&y<point.y)paired(true);
        while(x<point.x)rows.push({a:++x,b:null,kind:"removed",uncertain:false});
        while(y<point.y)rows.push({a:null,b:++y,kind:"added",uncertain:false});
        paired(false);
      }
    }
    while(x<i-end&&y<j-end)paired(ambiguous);
    while(x<i-end)rows.push({a:++x,b:null,kind:"removed",uncertain:ambiguous});
    while(y<j-end)rows.push({a:null,b:++y,kind:"added",uncertain:ambiguous});
    while(end-->0)paired();
    if(i<a.length)paired();
  }
  return rows;
}

// Minima in 48 buckets provide a bounded approximation of matching text
// fragments. Use it only inside a gap, never as proof of identical pages.
export function signature(text){
  const bins=new Uint32Array(48);
  for(let i=0;i+5<=text.length;i++){
    let h=2166136261;
    for(let j=i;j<i+5;j++)h=Math.imul(h^text.charCodeAt(j),16777619);
    h>>>=0;
    const bin=h%bins.length;
    if(!bins[bin]||h<bins[bin])bins[bin]=h;
  }
  return bins;
}
function similarity(a,b){
  if(a.key===b.key)return 1;
  if(!a.signature||!b.signature)return 0;
  let same=0,union=0;
  for(let i=0;i<a.signature.length;i++){
    const x=a.signature[i],y=b.signature[i];
    if(x||y){union++;if(x===y)same++}
  }
  return union?same/union:0;
}
function nearby(a,b,x,y){
  const scores=Array.from({length:a.length+1},()=>new Float32Array(b.length+1));
  const picks=Array.from({length:a.length+1},()=>new Uint8Array(b.length+1));
  for(let i=1;i<=a.length;i++)for(let j=1;j<=b.length;j++){
    const score=similarity(a[i-1],b[j-1]);
    const value=score>.36?scores[i-1][j-1]+score:0;
    const best=Math.max(scores[i-1][j],scores[i][j-1]);
    scores[i][j]=Math.max(value,best);
    picks[i][j]=value>best?3:best===scores[i-1][j]?1:2;
  }
  const points=[];
  for(let i=a.length,j=b.length;i&&j;){
    const step=picks[i][j];
    if(step===3)points.push({x:x+i-1,y:y+j-1});
    if(step&1)i--;
    if(step&2)j--;
  }
  return points.reverse();
}

function fingerprint(source){
  let a=2166136261,b=5381;
  const text=typeof source==="string";
  for(let i=0;i<source.length;i++){
    const c=text?source.charCodeAt(i):source[i];
    a=Math.imul(a^c,16777619);
    b=Math.imul(b,33)^c;
  }
  return [source.length,a,b].join("/");
}
function check(signal){
  if(signal.aborted)throw new DOMException("Cancelled","AbortError");
}
const idle=()=>new Promise(resolve=>globalThis.requestIdleCallback?
  requestIdleCallback(()=>resolve(),{timeout:90}):setTimeout(resolve,8));

async function pixels(doc,num,info,mask,raster,signal){
  check(signal);
  const page=await doc.getPage(num);
  check(signal);
  let task;
  const cancel=()=>task?.cancel();
  signal.addEventListener("abort",cancel,{once:true});
  try{
    const canvas=await raster(page,.56,180000,value=>{task=value});
    check(signal);
    const {width:w,height:h}=canvas,ctx=canvas.getContext("2d");
    if(mask&&info?.folios?.length){
      const vp=page.getViewport({scale:1});
      ctx.fillStyle="#fff";
      for(const [x,y,width,height] of info.folios){
        const [a,b]=vp.convertToViewportPoint(x-2,y-3);
        const [c,d]=vp.convertToViewportPoint(x+width+2,y+height+2);
        ctx.fillRect(Math.floor(Math.min(a,c)*w/vp.width),Math.floor(Math.min(b,d)*h/vp.height),
          Math.ceil(Math.abs(c-a)*w/vp.width)+1,Math.ceil(Math.abs(d-b)*h/vp.height)+1);
      }
    }
    const result=ctx.getImageData(0,0,w,h);
    canvas.width=canvas.height=0;
    return result;
  }finally{
    signal.removeEventListener("abort",cancel);
    page.cleanup();
  }
}

async function profile(doc,n,signal,raster){
  check(signal);
  const page=await doc.getPage(n);
  const {items}=await page.getTextContent();
  check(signal);
  const h=page.view[3]-page.view[1],folios=[],parts=[];
  for(const item of items){
    if(!item.str)continue;
    const s=item.str.normalize("NFKC").replace(/\s+/gu,"");
    const [x,y]=item.transform.slice(4);
    if(/^\d{1,6}$/.test(s)&&(y-page.view[1]<.13*h||y-page.view[1]>.89*h)){
      folios.push([x,y,item.width,item.height]);
    }else parts.push(s);
  }
  const text=parts.join("");
  const entry={key:text?"t"+fingerprint(text):"",folios,signature:signature(text)};
  if(!text){
    const pix=await pixels(doc,n,entry,true,raster,signal);
    entry.key="i"+pix.width+"x"+pix.height+"/"+fingerprint(pix.data);
  }
  return entry;
}
function different(x,y){
  if(x.width!==y.width||x.height!==y.height)return true;
  let count=0;
  for(let i=0;i<x.data.length;i+=4){
    if(Math.max(Math.abs(x.data[i]-y.data[i]),Math.abs(x.data[i+1]-y.data[i+1]),Math.abs(x.data[i+2]-y.data[i+2]))>20&&++count>=3)return true;
  }
  return false;
}

export async function changes(first,second,raster,signal,progress=()=>{}){
  const a=[],b=[],total=first.numPages+second.numPages;
  for(let n=1;n<=Math.max(first.numPages,second.numPages);n++){
    check(signal);
    await Promise.all([[first,a],[second,b]].map(async ([doc,items])=>{
      if(n<=doc.numPages)items.push(await profile(doc,n,signal,raster));
    }));
    progress(T("匹配页面"),a.length+b.length,total);
    if(n%3===0)await idle();
  }
  const rows=align(a,b);
  const visual=rows.filter(row=>row.kind==="same");
  let complete=0;
  for(const row of visual){
    check(signal);
    const [x,y]=await Promise.all([[first,row.a,a],[second,row.b,b]].map(([doc,n,items])=>
      pixels(doc,n,items[n-1],row.a!==row.b,raster,signal)));
    if(different(x,y)){row.kind="changed";row.visual=true}
    progress(T("检查图文"),++complete,visual.length);
    if(complete%2===0)await idle();
  }
  check(signal);
  return rows;
}
