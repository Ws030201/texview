import {T,english,localizePage} from "./language.js";
export const $ = id=>document.getElementById(id);
export function el(tag,cls="",content){
  const n=document.createElement(tag);
  if(cls) n.className=cls;
  if(content!=null) n.textContent=content;
  return n;
}
export function store(key,value){
  try{
    if(value===undefined) return JSON.parse(localStorage.getItem("texview.2."+key));
    localStorage.setItem("texview.2."+key,JSON.stringify(value));
  }catch{ return null; }
}
export const sleep = ms=>new Promise(r=>setTimeout(r,ms));
export const clamp = (x,a,b)=>Math.max(a,Math.min(x,b));
export const qs = obj=>new URLSearchParams(obj).toString();
export const enc = x=>encodeURIComponent(x);
export const fileUrl=(p,path,v="",src=false)=>"/"+(src?"src":"f")+"/"+enc(p)+"/"+path.split("/").map(enc).join("/")+(v?"?v="+enc(v):"");
export const base = path=>path.split("/").pop();
export const size = n=>n<1024?n+" B":n<1048576?(n/1024).toFixed(1)+" KB":(n/1048576).toFixed(1)+" MB";
export const date = t=>new Date(t*1000).toLocaleString(english?"en":"zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false});
export function bind(n,ev,f){ n.addEventListener(ev,f); return n; }
export function button(text,run,cls="",glyph=""){
  const b=el("button",cls);
  b.type="button";
  if(glyph) b.append(icon(glyph));
  if(text) b.append(el("span","",text));
  if(run) b.addEventListener("click",run);
  return b;
}
export function label(b,t){
  b.title=t;
  b.setAttribute("aria-label",t);
  return b;
}
export const icons={
  region:"M4 9V5a1 1 0 0 1 1-1h4m6 0h4a1 1 0 0 1 1 1v4m0 6v4a1 1 0 0 1-1 1h-4m-6 0H5a1 1 0 0 1-1-1v-4M8 8h8v8H8z",
  hand:"M6.5 12V5a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v8a6.5 6.5 0 0 1-6.5 6.5c-3.5 0-5.2-2.5-7.2-5.3L2 12a1.5 1.5 0 0 1 2.4-1.8L6.5 12Z",
  globe:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M3 12h18M12 3c5 4.5 5 13.5 0 18-5-4.5-5-13.5 0-18Z",
  command:"M9 9h6v6H9z M9 9V6a3 3 0 1 0-3 3h3 M15 9h3a3 3 0 1 0-3-3v3 M9 15H6a3 3 0 1 0 3 3v-3 M15 15v3a3 3 0 1 0 3-3h-3",
  library:"M4 4v16M8 4v16m4-16v16m3-15 4-1 3 15-4 1z",
  star:"m12 2.8 2.8 5.8 6.4.9-4.6 4.5 1.1 6.4L12 17.3l-5.7 3.1 1.1-6.4-4.6-4.5 6.4-.9z",
  archive:"M3 4h18v4H3z M5 8v12h14V8 M10 12h4",
  restore:"M5 11v9h14v-9M3 4h18v4H3zM9 15l3-3 3 3m-3-3v5",
  external:"M14 4h6v6M20 4l-9 9M10 5H4v15h15v-6",
  package:"M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5M12 12v10M7.5 4.5l9 5",
  arrows:"M3 7h14m-4-4 4 4-4 4m8 6H7m4 4-4-4 4-4",
  shield:"M12 3l8 3v5c0 5-3 8-8 10-5-2-8-5-8-10V6zM8.5 11.5l2.5 2.5 4.5-5",
  columns:"M3 4h18v16H3z M12 4v16 M6 8h3 M6 11h3 M6 14h3 M15 8h3 M15 11h3 M15 14h3",
  return:"M9 5L3 11l6 6M3 11h12a6 6 0 0 1 6 6v2",
  picture:"M3 4h18v16H3z M3 16l5-5 4 4 3-3 6 6 M16 8a1.5 1.5 0 1 0 .1 0z",
  qr:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h3v3h-3z M21 14v3 M17 21h4v-1 M14 20v1",
  table:"M3 4h18v16H3z M3 9h18 M3 14h18 M10 9v11 M16 9v11",
  wrap:"M3 6h18M3 12h14a3 3 0 0 1 0 6h-5m3-3-3 3 3 3M3 18h4",
  note:"M4 4h10M4 4v16h16V10M9 15l1-4 9-9 3 3-9 9-4 1z",
  review:"M5 3h11l3 3v15H5z M9 8h6 M9 12h4 M9 16l2 2 5-5",
  more:"M4 12a1 1 0 1 0 2 0 1 1 0 0 0-2 0m7 0a1 1 0 1 0 2 0 1 1 0 0 0-2 0m7 0a1 1 0 1 0 2 0 1 1 0 0 0-2 0",
  shrink:"M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5",
  bookmark:"M6 3h12v18l-6-4-6 4z",layers:"M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5",
  copy:"M9 8h11v13H9z M5 16H4V3h11v1",
  list:"M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1",
  menu:"M3 5h18v14H3z M9 5v14",
  book:"M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  files:"M3 7h7l2-3h4l2 3h3v13H3z M3 10h18",
  folder:"M3 5h7l2 3h9v12H3z",
  history:"M3 12a9 9 0 1 1 3 6.7M3 5v7h6 M12 7v5l3 2",
  grid:"M4 3h6v8H4z M14 3h6v8h-6z M4 15h6v6H4z M14 15h6v6h-6z",
  pdf:"M5 2h10l4 4v16H5z M14 2v5h5 M8 12h8 M8 16h6",
  code:"M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16",
  text:"M4 5h16M4 10h16M4 15h16M4 20h10",
  down:"M6 9l6 6 6-6", right:"M9 6l6 6-6 6",left:"M15 6l-6 6 6 6",up:"M6 15l6-6 6 6",
  minus:"M5 12h14", plus:"M12 5v14M5 12h14",close:"M6 6l12 12M6 18L18 6",
  search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  download:"M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  compare:"M10 4H3v16h7zM14 4h7v16h-7z",
  sun:"M17 12a5 5 0 1 0-10 0 5 5 0 1 0 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
  moon:"M20.5 14A9 9 0 0 1 10 3.5a9 9 0 1 0 10.5 10.5Z",
  user:"M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21q0-7 8-7t8 7",
  check:"M4 12l5 5L20 6",
  warning:"M12 3L2 21h20L12 3z M12 9v5m0 3v.1",
  build:"M4 3l16 9-16 9Z",
  terminal:"M3 5h18v14H3zM6 9l3 3-3 3m6 0h4",
  refresh:"M4 12a8 8 0 0 1 14-5l2 3m0-6v6h-6 M20 13a8 8 0 0 1-14 4l-2-3m0 6v-6h6",
  git:"M6 3v12m3 3a3 3 0 1 1-6 0 3 3 0 1 1 6 0M21 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0M18 9q0 8-9 9",
  link:"M10 13l4-4M7 10l-2 2a5 5 0 0 0 7 7l2-2M10 7l2-2a5 5 0 0 1 7 7l-2 2",
  fit:"M3 4v16M21 4v16M6 12h12m-3 3 3-3-3-3M9 9l-3 3 3 3",
  expand:"M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5"
};
export function icon(name){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("aria-hidden","true");
  svg.classList.add("icon");
  const path=document.createElementNS(svg.namespaceURI,"path");
  path.setAttribute("d",icons[name]||icons.text);
  svg.append(path);
  return svg;
}
export function initIcons(){
  document.querySelectorAll("[data-icon]").forEach(n=>{
    n.prepend(icon(n.dataset.icon));
    if(n.title)n.setAttribute("aria-label",n.title);
  });
  localizePage();
}
let toastTimer;
export function toast(text,action,run,ms=5500){
  const box=$("toast");
  box.replaceChildren(el("span","",text));
  if(action) box.append(button(action,()=>{box.hidden=true;run()},"toast-action"));
  box.append(label(button("",()=>box.hidden=true,"square","close"),T("关闭提示")));
  box.hidden=false;
  clearTimeout(toastTimer);
  if(ms) toastTimer=setTimeout(()=>box.hidden=true,ms);
}
export function fail(err){
  if(err?.name==="AbortError")return;
  toast(err?.message||String(err));
}
export async function request(url, options={}){
  const res=await fetch(url,{cache:"no-store",...options});
  if(!res.ok){
    if(res.status===401 && url!=="/api/login") location.pathname==="/"?location.reload():location.replace("/");
    const result=await res.json().catch(()=>({}));
    const missing=english&&/^未安装 ([\w.-]+)，请检查 PATH$/.exec(result.error);
    throw new Error(missing?missing[1]+" is not installed. Check PATH.":T(result.error)||"HTTP "+res.status);
  }
  return res;
}
export async function api(url,body,csrf){
  const res=await request(url,body===undefined?{}:{
    method:"POST",headers:{"Content-Type":"application/json","X-Texview-CSRF":csrf||""},
    body:JSON.stringify(body)
  });
  return res.json();
}
