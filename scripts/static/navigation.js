import {T} from "./language.js";
import {$,el,button,label,toast,fail,store} from "./common.js";
import {save} from "./records.js";
import {thumbnails} from "./reader.js";
import {resolveDestination} from "./paper-layout.js";

export function navigation(app,current){
  const modes=[["outline","目录"],["thumbPages","缩略图"],["bookmarks","书签"]];
  const tabs=$("navTabs"),links=[],outlineCache=new WeakMap();
  let mode=store("nav-tab")||"outline",seq=0,stop=()=>{},last=null;
  if(!modes.some(([k])=>k===mode))mode="outline";
  const select=key=>{
    mode=key;store("nav-tab",mode);
    $("thumbs").scrollTop=0;
    update();
  };
  for(const [key,text] of modes){
    const link=button(T(text),()=>select(key));
    link.setAttribute("aria-controls",key);
    links.push(link);tabs.append(link);
  }
  tabs.hidden=false;
  async function destination(doc,dest){
    const resolved=typeof dest==="string"?await doc.getDestination(dest):dest;
    if(!Array.isArray(resolved))return null;
    const first=resolved[0];
    const index=Number.isInteger(first)?first:first&&await doc.getPageIndex(first);
    return Number.isInteger(index)&&index>=0&&index<doc.numPages?index+1:null;
  }
  function go(reader,page,ratio=0,column=0){
    if(!page||reader!==current())return;
    if(reader===app.reader)reader.jump(page,ratio,column);
    else reader.go(page,ratio);
    app.closeDrawer();
  }
  async function outline(reader,serial){
    const host=$("outline"),doc=reader.file.doc;
    host.replaceChildren(el("p","hint",T("正在读取目录…")));
    if(!outlineCache.has(doc))outlineCache.set(doc,doc.getOutline().catch(()=>null));
    const tree=await outlineCache.get(doc);
    if(serial!==seq)return;
    host.replaceChildren();
    if(!tree?.length){
      host.append(el("p","hint",T("这份 PDF 没有内置章节目录。可通过缩略图或本机书签定位。")),
        button(T("查看缩略图"),()=>select("thumbPages"),"load-commits","grid"));
      return;
    }
    let count=0;
    const nodes=[];
    function append(parent,items,depth){
      for(const item of items){
        if(count++>=1500||depth>10)break;
        const group=el("div","chapter"),line=el("div","chapter-line");
        const text=String(item.title||T("未命名章节")).slice(0,256);
        const target=button(text,null,"chapter-link");target.title=text;
        const number=el("small");target.append(number);
        if(item.items?.length){
          const children=el("div","subchapter");
          children.hidden=depth>0;
          const toggle=label(button("",()=>{
            children.hidden=!children.hidden;
            toggle.setAttribute("aria-expanded",String(!children.hidden));
          },"square","down"),T("展开或收起章节"));
          toggle.setAttribute("aria-expanded",String(!children.hidden));
          line.append(toggle);group.append(line,children);
          append(children,item.items,depth+1);
        }else group.append(line);
        line.append(target);parent.append(group);
        const locate=()=>destination(doc,item.dest).catch(()=>null);
        target.disabled=item.dest==null;
        target.onclick=async()=>{
          const dest=await resolveDestination(doc,item.dest).catch(()=>null);
          if(seq!==serial)return;
          if(dest)go(reader,dest.page,dest.ratio,dest.column);else toast(T("这条目录没有可用的 PDF 页码。"));
        };
        if(item.dest!=null)nodes.push({target,number,locate});
      }
    }
    append(host,tree,0);
    if(count>=1500)host.append(el("small","hint",T("长目录已截取前 1500 条。")));
    for(let i=0;i<nodes.length&&seq===serial;i+=12){
      await Promise.all(nodes.slice(i,i+12).map(async obj=>{
        const page=await obj.locate();
        if(page&&seq===serial){obj.target.dataset.no=page;obj.number.textContent=page}
      }));
    }
    if(seq===serial)position(reader.anchor);
  }
  function bookmark(){
    const reader=current(),{id,data}=app.review.document();
    if(!data||!reader.file)return toast(T("请先打开一份 PDF。"));
    const page=reader.anchor.page;
    const at=data.marks.indexOf(page);
    if(at<0)data.marks.push(page);else data.marks.splice(at,1);
    data.marks.sort((a,b)=>a-b);
    save(id);update();
    toast((at<0?T("已添加书签 · "):T("已移除书签 · "))+T("第 ")+page+T(" 页"));
  }
  function bookmarks(reader){
    const area=$("bookmarks"),{id,data}=app.review.document();
    area.replaceChildren();
    if(!data)return;
    const toggle=button(T("添加书签"),bookmark,"bookmark-toggle","bookmark");
    area.append(toggle);
    if(!data.marks.length)area.append(el("p","hint",T("书签按文稿页码保存在当前浏览器，适合标记需要反复查看的图表、推导和附录。")));
    for(const page of data.marks){
      const row=el("div","bookmark-row");
      const link=button(T("第 ")+page+T(" 页"),()=>go(reader,page),"grow","bookmark");link.dataset.no=page;
      if(page>reader.sheets.length){link.disabled=true;link.append(el("small","",T("此版无该页")))}
      const remove=label(button("",()=>{
        data.marks=data.marks.filter(x=>x!==page);save(id);update();
      },"square","close"),T("删除第 ")+page+T(" 页书签"));
      row.append(link,remove);area.append(row);
    }
    position(reader.anchor);
  }
  function position(anchor){
    if(app.tab!=="thumbs"||!anchor)return;
    const currentNode=$(mode);
    currentNode.querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
    let target=currentNode.querySelector('button[data-no="'+anchor.page+'"]');
    if(!target&&mode==="outline"){
      for(const item of currentNode.querySelectorAll("[data-no]")){
        if(Number(item.dataset.no)<=anchor.page)target=item;
      }
    }
    target?.setAttribute("aria-current","true");
    if(mode==="bookmarks"){
      const selected=app.review.document().data?.marks.includes(anchor.page);
      const toggle=currentNode.querySelector(".bookmark-toggle");
      if(toggle){
        toggle.lastElementChild.textContent=(selected?T("移除"):T("收藏"))+T("第 ")+anchor.page+T(" 页");
        toggle.classList.toggle("selected",!!selected);
      }
    }
  }
  function clear(){
    seq++;stop();stop=()=>{};last=null;
    for(const [key] of modes)$(key).replaceChildren();
  }
  function update(){
    links.forEach((link,i)=>link.textContent=T(modes[i][1]));
    clear();
    if(app.tab!=="thumbs")return;
    const reader=current();last=reader;
    modes.forEach(([key],i)=>{
      $(key).hidden=key!==mode;
      links[i].classList.toggle("selected",key===mode);
      links[i].setAttribute("aria-pressed",String(key===mode));
    });
    if(!reader.file){$(mode).append(el("p","hint",T("打开 PDF 后即可查看导航。")));return}
    if(mode==="thumbPages")stop=thumbnails($("thumbPages"),reader,n=>go(reader,n));
    else if(mode==="bookmarks")bookmarks(reader);
    else outline(reader,seq).catch(fail);
    position(reader.anchor);
  }
  return {update,clear,bookmark,position:anchor=>{
    if(app.tab==="thumbs"&&last!==current())update();else position(anchor);
  }};
}

// Keep a bounded window of results around the selected match. Only plain text
// nodes and <mark> are inserted for document-supplied strings.
export function searchResults(reader){
  const list=$("hits"),items=reader.matches;
  list.replaceChildren();list.hidden=!items.length;
  if(!items.length)return;
  const from=Math.max(0,Math.min(items.length-36,reader.selected-12));
  for(const item of items.slice(from,from+36)){
    const row=button("",()=>{
      reader.move(item.id-reader.selected);searchResults(reader);
      $("matches").textContent=(reader.selected+1)+"/"+items.length;
      if(innerWidth<=760)list.hidden=true;
    },"hit");
    const snippet=el("span");
    snippet.append(item.before,el("mark","",item.term),item.after);
    row.append(el("small","",T("第 ")+item.page+T(" 页")),snippet);
    row.setAttribute("aria-current",String(reader.selected===item.id));list.append(row);
  }
  const current=list.querySelector('[aria-current="true"]');
  if(current)list.scrollTop=Math.max(0,current.offsetTop-list.offsetTop-list.clientHeight/3);
}
