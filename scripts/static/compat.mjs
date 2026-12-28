// Narrow compatibility helpers for PDF.js in desktop and mobile browsers.
const add = (o,k,fn) => {
  if (!(k in o)) Object.defineProperty(o,k,{value:fn,configurable:true,writable:true});
};
for(const T of [Map,WeakMap]){
  add(T.prototype,"getOrInsertComputed",function(k,f){
    if (!this.has(k)) this.set(k,f(k));
    return this.get(k);
  });
  add(T.prototype,"getOrInsert",function(k,v){ return this.getOrInsertComputed(k,()=>v); });
}
add(Promise,"try",function(f,...args){ return new this(resolve=>resolve(f(...args))); });
add(Promise,"withResolvers",function(){
  let resolve,reject;
  const promise=new this((a,b)=>{resolve=a; reject=b});
  return {resolve,reject,promise};
});
add(Uint8Array.prototype,"toHex",function(){return Array.from(this,b=>b.toString(16).padStart(2,"0")).join("")});
add(Uint8Array.prototype,"toBase64",function(){
  let value="";
  for(let i=0;i<this.length;i+=16384) value+=String.fromCharCode(...this.subarray(i,i+16384));
  return btoa(value);
});
add(Uint8Array,"fromBase64",s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)));
add(ArrayBuffer.prototype,"transferToFixedLength",function(n=this.byteLength){
  const next=new ArrayBuffer(n);
  new Uint8Array(next).set(new Uint8Array(this,0,Math.min(this.byteLength,n)));
  return next;
});
add(Array.prototype,"toReversed",function(){return this.slice().reverse()});
add(Array.prototype,"toSorted",function(cmp){return this.slice().sort(cmp)});
add(Set.prototype,"intersection",function(other){return new Set([...this].filter(k=>other.has(k)))});
if(globalThis.Response) add(Response.prototype,"bytes",async function(){ return new Uint8Array(await this.arrayBuffer()); });
add(URL,"parse",function(url,base){try{return new URL(url,base)}catch{return null}});
add(Array.prototype,"toSpliced",function(...args){const copy=this.slice();copy.splice(...args);return copy;});
