// Distances are normalized to the unscaled page. Never clip the PDF itself.
const bounded=(x,a,b)=>Math.max(a,Math.min(b,x));
export const defaultBounds={left:.085,right:.915};

export function inkBounds(data,w,h){
  if(w<20||h<20||data.length<4*w*h)return null;
  const ink=new Uint32Array(w);
  const start=Math.floor(h*.025),stop=h-start;
  for(let y=start;y<stop;y++){
    for(let x=0,j=y*w*4;x<w;x++,j+=4){
      if(data[j+3]>128&&Math.min(data[j],data[j+1],data[j+2])<215)ink[x]++;
    }
  }
  // Ignore an occasional isolated scan pixel, but keep thin rules and footnotes.
  const minimum=Math.max(2,Math.floor(h/260));
  let first=w,last=-1,used=0;
  for(let x=0;x<w;x++){
    if(ink[x]<minimum)continue;
    first=Math.min(first,x);last=x;used++;
  }
  if(used<w*.06||last-first<w*.25)return null;
  return {left:bounded(first/w-.019,0,.20),right:bounded((last+1)/w+.019,.80,1)};
}

export function combineBounds(results){
  const valid=results.filter(Boolean);
  if(!valid.length)return defaultBounds;
  return {left:Math.min(...valid.map(b=>b.left)),right:Math.max(...valid.map(b=>b.right))};
}

export function readingFrame(bounds,zoom,column=0){
  const {left,right}=bounds||defaultBounds;
  if(zoom==="body")return {left,right};
  if(zoom==="column"){
    const mid=bounded((left+right)/2,.485,.515);
    return column?{left:mid,right}:{left,right:mid};
  }
  return {left:0,right:1};
}

export function turnTarget(page,total,column,direction,split){
  const scale=split?2:1;
  const next=bounded((page-1)*scale+(split?column:0)+direction,0,total*scale-1);
  return {page:1+Math.floor(next/scale),column:next%scale};
}

// Only GoTo destinations are accepted. Remote documents, URLs, launch actions
// and PDF scripts are deliberately outside the local reader's navigation.
export async function resolveDestination(doc,dest){
  const value=typeof dest==="string"?await doc.getDestination(dest):dest;
  if(!Array.isArray(value)||value.length<2)return null;
  const ref=value[0];
  const index=Number.isInteger(ref)?ref:ref&&await doc.getPageIndex(ref);
  if(!Number.isInteger(index)||index<0||index>=doc.numPages)return null;
  const page=index+1,kind=value[1]?.name;
  const top=kind==="XYZ"?value[3]:kind==="FitH"||kind==="FitBH"?value[2]:kind==="FitR"?value[5]:null;
  if(!Number.isFinite(top))return {page,ratio:0,column:0};
  const vp=(await doc.getPage(page)).getViewport({scale:1});
  const [x,y]=vp.convertToViewportPoint(kind==="XYZ"&&Number.isFinite(value[2])?value[2]:0,top);
  return {page,ratio:bounded(y/vp.height-.075,0,.95),column:x>vp.width*.46?1:0};
}

export function internalRect(link,vp){
  if(link.subtype!=="Link"||(!Array.isArray(link.dest)&&typeof link.dest!=="string")||
     link.url||link.unsafeUrl||link.action||link.attachment||link.actions||link.noHTML||
     (link.annotationFlags&35)||!Array.isArray(link.rect)||
     link.rect.length!==4||!link.rect.every(Number.isFinite))return null;
  const [a,b,c,d]=link.rect;
  const [x1,y1]=vp.convertToViewportPoint(a,b),[x2,y2]=vp.convertToViewportPoint(c,d);
  const left=Math.max(0,Math.min(x1,x2)),top=Math.max(0,Math.min(y1,y2));
  const width=Math.min(vp.width,Math.max(x1,x2))-left,height=Math.min(vp.height,Math.max(y1,y2))-top;
  if(!(width>0&&height>0)||width*height>vp.width*vp.height*.3)return null;
  return {left:left/vp.width,top:top/vp.height,width:width/vp.width,height:height/vp.height};
}

export function locationFromHash(hash){
  const fields=new URLSearchParams(hash.replace(/^#/,""));
  const clean=key=>{
    const value=(fields.get(key)||"").trim();
    return Array.from(value).length<=180&&!/[\x00-\x1f\x7f]/.test(value)?value:"";
  };
  const page=Number(fields.get("page")),offset=Number(fields.get("offset"));
  const column=fields.get("column");
  return {gallery:fields.has("figures"),figure:clean("figure"),find:clean("find"),
          page:Number.isInteger(page)&&page>0&&page<=20000?page:null,
          ratio:Number.isInteger(offset)&&offset>=0&&offset<=1000?offset/1000:0,
          column:column==="left"?0:column==="right"?1:null};
}
