/* Map normalized matches back to PDF.js text-layer character offsets.
   PDF layout often splits a word across text runs or an English phrase
   across two lines. Keep those boundaries for the human-readable snippet. */
export const normalize=value=>value.normalize("NFKC").toLowerCase().replace(/[\s\u00ad]+/gu,"");

export function searchPage(items,page,q,matches){
  let normalized="",display="",raw=0;
  const ranges=[];
  for(const item of items){
    const s=item.str||"";
    const start=display.length;
    display+=s;
    if(item.hasEOL)display+=" ";
    let text=normalize(s);
    if(!text){raw+=s.length;continue}
    let positions=null;
    if(text.length!==s.length||/[^\x00-\x7f]/.test(s)){
      positions=[];
      let off=0;
      text="";
      for(const ch of s){
        const unit=normalize(ch);
        text+=unit;
        for(let i=0;i<unit.length;i++)positions.push([off,off+ch.length]);
        off+=ch.length;
      }
    }
    ranges.push({raw,start,positions,index:normalized.length,length:text.length});
    normalized+=text;raw+=s.length;
  }
  let current=0;
  function at(i,end){
    while(current+1<ranges.length&&ranges[current+1].index<=i)current++;
    const r=ranges[current],j=i-r.index;
    const k=r.positions?r.positions[j][end]:j+end;
    return [r.raw+k,r.start+k];
  }
  let idx=0;
  while(q&&matches.length<5000&&(idx=normalized.indexOf(q,idx))>=0){
    const [start,a]=at(idx,0),[end,b]=at(idx+q.length-1,1);
    matches.push({page,start,end,id:matches.length,
      before:display.slice(Math.max(0,a-24),a),term:display.slice(a,Math.min(a+80,b)),after:display.slice(b,b+32)});
    idx+=q.length;
  }
}
