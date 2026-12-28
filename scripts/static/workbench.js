import {T,pageCount} from "./language.js";
import {$,el,button,label,base,fail,fileUrl,icon,api,qs,size,date,toast} from "./common.js";
import {comparison} from "./compare.js";
import {diagnostics} from "./diagnostics.js";
import {sourceComparator} from "./diff.js";
import {loadPDF} from "./reader.js";
import {copyText} from "./feedback.js";

export function highlight(line){
  const n=el("span","tokens");
  const parts=line.split(/(\\(?:[a-zA-Z@]+\*?|.)|%.*$|\$+|[{}&]|[0-9]+)/g);
  parts.forEach((s,i)=>{
    if(!s)return;
    n.append(i%2?el("span",s.startsWith("\\")?"command":s.startsWith("%")?"comment":/^\d/.test(s)?"number":"symbol",s):document.createTextNode(s));
  });
  return n;
}
export function codeBlock(lines,focus,offset=0){
  const frag=document.createDocumentFragment();
  lines.forEach((line,index)=>{
    const i=offset+index;
    const row=el("div","line"+(focus===i+1?" focus":""));
    row.dataset.line=i+1;
    const number=el("span","line-no",i+1);number.title=T("定位到第 ")+(i+1)+T(" 行");
    row.append(number,highlight(line));
    frag.append(row);
  });
  return frag;
}
export function workbench(app){
  const compare=comparison(app,back);
  const panel=diagnostics(app,source);
  const diff=sourceComparator(app,back,highlight,panel);
  let touched=false,shown=60,stamps=new Map();
  const pendingCounts=new WeakMap();
  const visible=new IntersectionObserver(entries=>{
    for(const e of entries)if(e.isIntersecting){
      visible.unobserve(e.target);
      const v=pendingCounts.get(e.target);
      if(v)loadPageCount(v,e.target);
    }
  },{root:$("history"),rootMargin:"200px"});
  let lastMain,seq=0,versions=[],selected=[],commits=[],more=0,loadedURL=false;
  function back(){
    leave();app.showReader();app.review?.back();app.refresh();
  }
  function leave(){
    compare.close();hidePreview();
  }
  function hidePreview(){
    diff.cancel();
    $("preview").replaceChildren();lines=[];
    app.source="";
  }
  const preview=$("preview"),sourceLine=$("sourceLine");
  let lines=[],selectedLine=1;
  $("returnPDF").onclick=back;
  if(innerWidth<=620){preview.classList.add("wrap");$("wrapLines").classList.add("selected");$("wrapLines").setAttribute("aria-pressed","true")}
  $("wrapLines").onclick=()=>{
    const wrapped=preview.classList.toggle("wrap");
    $("wrapLines").setAttribute("aria-pressed",String(wrapped));
    $("wrapLines").classList.toggle("selected",wrapped);
    preview.querySelector(".line.focus")?.scrollIntoView({block:"center"});
  };
  $("copyLocation").onclick=()=>copyText(app,app.source+":"+selectedLine,T("已复制源码位置"));
  function locate(line,force=false,scroll=true){
    if(!lines.length||app.mode!=="source")return;
    const target=selectedLine=Math.max(1,Math.min(lines.length,Math.round(Number(line))||1));
    sourceLine.value=target;sourceLine.title=T("共 ")+lines.length+T(" 行");
    if(force||!preview.querySelector('[data-line="'+target+'"]')){
      // A bounded window avoids populating hundreds of thousands of DOM nodes.
      const from=lines.length<=1500?0:Math.max(0,target-501);
      const to=lines.length<=1500?lines.length:Math.min(lines.length,from+1000);
      preview.replaceChildren();
      if(from)preview.append(button(T("查看前文"),()=>locate(from,true),"load-commits","up"));
      preview.append(codeBlock(lines.slice(from,to),target,from));
      if(to<lines.length)preview.append(button(T("查看下文"),()=>locate(to+1,true),"load-commits","down"));
    }
    preview.querySelector(".line.focus")?.classList.remove("focus");
    const row=preview.querySelector('[data-line="'+target+'"]');
    row?.classList.add("focus");
    if(scroll)row?.scrollIntoView({block:"center"});
  }
  sourceLine.onfocus=()=>sourceLine.select();
  sourceLine.onblur=()=>locate(sourceLine.value);
  sourceLine.onkeydown=e=>{if(e.key==="Enter")sourceLine.blur()};
  preview.onclick=e=>{
    const line=e.target.closest(".line-no")?.parentElement?.dataset.line;
    if(line)locate(line,false,false);
  };
  document.addEventListener("keydown",e=>{
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="g"&&!$("modal").open&&app.mode==="source"){
      e.preventDefault();sourceLine.focus();sourceLine.select();
    }
  });
  async function source(path,line){
    if(!path||!app.caps.source)return;
    try{
      const p=app.project;
      const response=await fetch(fileUrl(p,path,"",true));
      if(!response.ok)throw new Error(T("源码不可用"));
      if(+response.headers.get("Content-Length")>2097152)throw new Error(T("文本超过 2 MiB 预览上限"));
      const text=await response.text();
      if(p!==app.project)return;
      app.freeze();leave();
      app.mode="source";app.source=path;
      app.clearSearch();app.setReading(false);
      $("book").hidden=$("sidebook").hidden=$("empty").hidden=true;
      $("preview").hidden=$("modebar").hidden=false;
      $("modebar").replaceChildren(icon("code"),el("b","",path),el("small","",T("只读")),
        label(button("",back,"square","close"),T("返回阅读")));
      lines=text.split(/\r?\n/);
      preview.scrollTop=preview.scrollLeft=0;
      locate(line||1,true);
      app.tree();app.closeDrawer();app.review.index();
    }catch(e){fail(e)}
  }
  function stampOf(v){
    const same=stamps.get(Math.floor(v.t))>1;
    return date(v.t)+(same?"."+String(Math.floor(v.t*1000)%1000).padStart(3,"0"):"");
  }
  function version(v){
    return {id:v.id,v:v.pdf_v||"",kind:v.kind,t:v.t,pages:v.pages,get title(){return stampOf(v)},url:"/api/version?"+qs({p:app.project,m:app.subject(),id:v.id,v:v.v})};
  }
  function redraw(){
    const pane=$("versions"),offset=$("history").scrollTop;
    visible.disconnect();
    pane.replaceChildren();
    if(app.caps.preview&&!app.caps.track){
      pane.append(el("p","hint",T("此预览不在服务器保存历史。要持续对比多版，可让 Agent 为这篇论文开启版本跟踪。")));
      return;
    }
    const title=el("div","group-title",T("版本时间线"));
    title.append(el("span","badge",versions.length+T(" 版 · ")+size(versions.reduce((n,v)=>n+v.size,0))));
    pane.append(title);
    if(app.data.partialHistory)pane.append(el("p","hint",T("历史目录较大，仅列出扫描范围内的快照和用量。")));
    const actions=el("div","version-actions");
    const show=button(T("对比所选"),()=>{
      const both=selected.map(id=>versions.find(v=>v.id===id)).sort((a,b)=>a.t-b.t);
      if(both.length===2)app.review.custom(version(both[0]),version(both[1]));
    },"","compare");
    show.disabled=selected.length!==2;
    actions.append(show);
    if(app.caps.source){
      const choose=button(T("源码对比"),()=>{
        const pairs=versions.filter(v=>v.source&&selected.includes(v.id)).sort((a,b)=>a.t-b.t);
        diff.choose(versions.map(v=>({...v,label:stampOf(v)})),commits,pairs.map(v=>"snap:"+v.id));
      },"","code");
      actions.append(choose);
    }
    pane.append(actions);
    if(!versions.length){
      pane.append(el("p","hint",app.subject()?T("暂无历史快照。使用 --build 或 --track-pdf 后可保留版本。"):T("请选择文稿查看历史。")));
    }else{
      pane.append(el("p","hint",T("点时间预览单版，勾选两版并排对比。")));
      const line=el("div","timeline");
      for(const v of versions.slice(0,shown)){
        const row=el("div","revision"),check=el("input"),open=button("",async()=>{await compare.open(version(v));app.review.index()},"revision-info");
        check.type="checkbox";
        check.checked=selected.includes(v.id);
        check.setAttribute("aria-label",T("选择 ")+date(v.t));
        check.onchange=()=>{
          touched=true;
          selected=selected.filter(k=>k!==v.id);
          if(check.checked)selected=[...selected.slice(-1),v.id];
          redraw();
        };
        const stamp=el("b","",stampOf(v));
        const info=el("small","",(v.pages?pageCount(v.pages):T("页数读取中"))+" · "+size(v.size));
        open.append(stamp,info);
        const labels=el("span","revision-tags");
        if(v.kind==="revision")labels.append(el("small","badge busy",T("修订稿")));
        if(v.kind==="external")labels.append(el("small","badge",T("外部 PDF")));
        if(v.kind==="legacy")labels.append(el("small","badge",T("旧版")));
        if(v.source&&app.caps.source)labels.append(el("small","badge ok",T("含源码")));
        if(labels.childNodes.length)open.append(labels);
        row.append(check,open);line.append(row);
        if(!v.pages){pendingCounts.set(info,v);visible.observe(info)}
      }
      pane.append(line);
      if(versions.length>shown)pane.append(button(T("显示更早的版本"),()=>{shown+=60;redraw()},"load-commits","down"));
    }
    if(app.caps.source){
      if(!app.caps.hasLatexdiff)pane.append(el("small","disabled-note",T("未安装 latexdiff · 修订 PDF 暂不可用")));
      if(app.caps.git&&app.data.git){
        const area=el("div","commits");
        area.append(el("div","group-title",T("Git 提交")));
        for(const c of commits){
          const item=button("",()=>diff.choose(versions,commits,["git:"+c.id,"work"]),"row","git");
          const name=el("span");name.append(el("b","",c.title||c.id),el("small","",c.id.slice(0,8)+" · "+date(c.t)));
          item.title=c.title;item.append(name);area.append(item);
        }
        if(more!==null)area.append(button(commits.length?T("更多提交"):T("读取最近提交"),getCommits,"load-commits","git"));
        pane.append(area);
      }
    }
    $("history").scrollTop=offset;
  }
  const counts=new Map();
  let chain=Promise.resolve();
  function loadPageCount(v,node){
    const item=version(v);
    chain=chain.then(async()=>{
      if(!node.isConnected || app.tab!=="history")return;
      try{
        if(!counts.has(item.url)){
          const file=await loadPDF(item.url,undefined,()=>{});
          counts.set(item.url,file.doc.numPages);file.close();
        }
        v.pages=counts.get(item.url);node.textContent=pageCount(v.pages)+" · "+size(v.size);
      }catch{node.textContent=T("页数未知 · ")+size(v.size)}
    });
  }
  async function getCommits(){
    const p=app.project;
    try{
      const result=await api("/api/commits?"+qs({p,offset:more||0}));
      if(app.project!==p)return;
      commits.push(...result.commits);
      more=result.next;
      redraw();
    }catch(e){fail(e)}
  }
  async function history(){
    const id=++seq;
    const result=app.subject()?await api("/api/history?"+qs({p:app.project,m:app.subject()})):[];
    if(seq!==id)return;
    versions=result;stamps.clear();
    for(const v of versions){const t=Math.floor(v.t);stamps.set(t,(stamps.get(t)||0)+1)}
    app.review.history(result);
    selected=selected.filter(key=>versions.some(v=>v.id===key));
    if(!touched)selected=versions.slice(0,2).map(v=>v.id);
    redraw();
  }
  function status(){
    if(lastMain!==app.subject()){
      ++seq;shown=60;touched=false;lastMain=app.subject();selected=[];versions=[];
      panel.reset();
      if(app.tab==="history")history().catch(fail);
    }
    panel.update();
  }
  function fromURL(){
    if(location.pathname!=="/diff"||loadedURL)return false;
    loadedURL=true;
    const q=new URLSearchParams(location.search);
    app.main=q.get("m")||app.data.mains?.[0]?.path||"";
    status();
    diff.show({p:app.project,m:app.main,left:q.get("left")||"work",right:q.get("right")||"work",
               a:q.get("a"),b:q.get("b")});
    return true;
  }
  function changeProject(){
    ++seq;
    visible.disconnect();shown=60;touched=false;
    selected=[];versions=[];commits=[];more=0;
    panel.reset();
  }
  function relabel(){
    panel.relabel();
    if(app.tab==="history")redraw();
    if(app.mode==="source"){
      const bar=$("modebar"),top=preview.scrollTop,x=preview.scrollLeft;
      const hint=bar.querySelector("small");
      if(hint)hint.textContent=T("只读");
      const close=bar.querySelector("button");
      if(close)label(close,T("返回阅读"));
      locate(selectedLine,true,false);
      preview.scrollTop=top;preview.scrollLeft=x;
    }
    if(app.mode==="diff")diff.relabel();
    if(app.mode==="compare"||app.mode==="history")compare.relabel();
  }
  return {relabel,compare,back,leave,hidePreview,version,source,history,status,closePanel:panel.close,active:compare.active,fromURL,
          changeProject,refresh:()=>panel.refresh()};
}
