import {T,english,toggleLanguage} from "./language.js";
import {$, el, store, label, button, clamp, icon, api, qs} from "./common.js";
import {matchesTerms,paperOptions,paperPath} from "./shelf-state.js";
import {copyText} from "./feedback.js";

// Workstation layout and actions. The PDF reader owns zoom and scroll state.
export function desktop(app,current){
  const narrow=matchMedia("(max-width:760px)");
  const shell=$("shell"), grip=$("resize");
  const root=document.documentElement;
  const width=value=>{
    const n=clamp(value,232,410);
    root.style.setProperty("--nav",n+"px");
    grip.setAttribute("aria-valuenow",n);
    return n;
  };
  grip.setAttribute("aria-valuemin",232);grip.setAttribute("aria-valuemax",410);
  width(Number(store("sidebar"))||274);
  const side=x=>store("sidebar",width(x));
  grip.onpointerdown=e=>{if(e.button===0)grip.setPointerCapture(e.pointerId)};
  grip.onpointermove=e=>{if(grip.hasPointerCapture(e.pointerId))width(e.clientX)};
  grip.onpointerup=e=>{if(grip.hasPointerCapture(e.pointerId))side(e.clientX)};
  grip.ondblclick=()=>side(274);
  grip.onkeydown=e=>{
    if(["ArrowLeft","ArrowRight"].includes(e.key)){
      e.preventDefault();side($("sidebar").offsetWidth+(e.key==="ArrowLeft"?-12:12));
    }
  };
  const sync=()=>$("toggle").setAttribute("aria-expanded",String(narrow.matches?
    shell.classList.contains("drawer"):!shell.classList.contains("collapsed")));
  shell.classList.toggle("collapsed",!!store("collapsed"));
  new MutationObserver(sync).observe(shell,{attributes:true,attributeFilter:["class"]});
  narrow.addEventListener("change",sync);sync();
  $("toggle").onclick=()=>{
    shell.classList.toggle(narrow.matches?"drawer":"collapsed");
    if(!narrow.matches)store("collapsed",shell.classList.contains("collapsed"));
  };
  function concentrate(on){
    if(on&&!["pdf","history","compare"].includes(app.mode))return;
    if(on){app.closeDrawer();app.clearSearch();app.tools?.closePanel?.()}
    document.body.classList.toggle("concentrate",on);
  }
  const focused=()=>document.body.classList.contains("concentrate");
  $("focus").onclick=()=>concentrate(true);
  $("exitFocus").onclick=()=>concentrate(false);
  app.unfocus=()=>concentrate(false);
  root.dataset.tint=store("tint")||"normal";
  function copyPage(){
    if(!app.caps.library||app.mode!=="pdf"||!app.reader.file)return;
    const anchor=app.reader.current();
    copyText(app,location.origin+paperPath(app.project,anchor),T("已复制第 ")+anchor.page+T(" 页链接，打开时仍需访问权限"));
  }
  $("pageLink").onclick=copyPage;
  function commands(onlyPapers=false){
    const field=el("input"),list=el("div","command-list");
    field.type="search";field.placeholder=onlyPapers?T("筛选本项目的文稿…"):T("搜索文稿、项目或操作…");
    field.setAttribute("aria-label",field.placeholder);
    field.autocomplete="off";
    const actions=[];
    const add=(name,action,glyph,key="",paper=false)=>{
      if(!onlyPapers||paper)actions.push({name,action,glyph,key});
    };
    function pane(name){app.openDrawer();app.showTab(name)}
    if(current().file&&!current().node.hidden){
      if(!$("pageLink").hidden)add(T("复制本页链接"),copyPage,"link");
      add(T("全文搜索"),()=>$("find").click(),"search","Ctrl F");
      add(focused()?T("退出专注"):T("专注阅读"),()=>concentrate(!focused()),"expand","F");
      add(T("章节、缩略图与书签"),()=>pane("thumbs"),"book");
      add(T("切换本页书签"),app.navigation.bookmark,"bookmark","B");
      add(T("下一处变化"),()=>app.review.step(1),"down","J");
      add(T("上一处变化"),()=>app.review.step(-1),"up","K");
      if(!$("download").hidden)add(T("下载当前 PDF"),()=>$("download").click(),"download");
      if(app.mode==="pdf"){
        add(T("写意见"),()=>$("quickNote").click(),"note","N");
        add(T("框选页面区域"),()=>$("regionNote").click(),"region","R");
        add(T("查看所有意见"),()=>{
          pane("history");
          document.querySelector(".reading-notes")?.scrollIntoView({block:"start"});
        },"list");
        add(root.dataset.tint==="warm"?T("恢复 PDF 原色"):T("暖色阅读"),()=>{
          root.dataset.tint=root.dataset.tint==="warm"?"normal":"warm";
          store("tint",root.dataset.tint);
        },"sun");
      }
    }
    if(!$("galleryButton").hidden)add(T("查看论文图表"),app.figures.start,"picture");
    if(!$("pair").hidden)add(T("手机扫码阅读"),()=>$("pair").click(),"qr");
    add(T("变化页与历史版本"),()=>pane("history"),"review");
    if(app.caps.source)add(T("构建与诊断"),()=>{$("diagnostics").click();app.closeDrawer()},"terminal");
    if(app.caps.source&&app.main)add(T("查看主稿源码"),()=>$("source").click(),"code");
    add(english?"切换为中文":"Switch to English",toggleLanguage,"globe");
    add(T("切换亮暗主题"),()=>$("theme").click(),"moon");
    add(T("会话与权限"),()=>$("account").click(),"user");
    if(app.caps.manage)add(T("管理项目"),()=>$("manage").click(),"folder");
    if(app.caps.library&&app.data.groupId){
      add(T("返回所属项目"),()=>$("libraryHome").click(),"folder","",true);
      if(!onlyPapers)add(T("切换项目内的文稿"),()=>commands(true),"book");
    }else for(const name of app.projects)if(name!==app.project)
      add(T("项目 · ")+name,()=>app.selectProject(name),"folder");
    if(!app.caps.library)for(const m of app.data.mains||[])add(m.path,()=>app.open(m,m.pdf),"code");
    if(!app.caps.library)for(const f of app.data.pdfs||[])add(f.path,()=>app.open(null,f.path),"pdf");
    for(const f of [...app.data.sources||[],...app.data.docs||[]])add(T("源码 · ")+f.path,()=>app.tools.source(f.path),"text");
    let results=[],index=0;
    function execute(a){
      if(!a)return;
      $("modal").close();app.closeDrawer();app.unfocus();a.action();
    }
    function show(i){
      if(!results.length)return;
      index=(i+results.length)%results.length;
      [...list.children].forEach((b,j)=>b.classList.toggle("selected",index===j));
      list.children[index]?.scrollIntoView({block:"nearest"});
    }
    const redraw=(keep=false)=>{
      const selected=keep?results[index]:null;
      results=actions.filter(a=>matchesTerms(field.value.trim(),a.name)).slice(0,80);
      list.replaceChildren();
      for(const a of results){
        const b=button(a.name,()=>execute(a),"command-item",a.glyph);
        if(a.key)b.append(el("kbd","",a.key));
        list.append(b);
      }
      if(!results.length)list.append(el("p","hint",T("未找到匹配的文稿或操作。")));
      show(Math.max(0,results.indexOf(selected)));
    };
    field.oninput=()=>redraw();
    field.onkeydown=e=>{
      if(e.isComposing)return;
      if(e.key==="Enter"){e.preventDefault();execute(results[index])}
      if(["ArrowUp","ArrowDown"].includes(e.key)){e.preventDefault();show(index+(e.key==="ArrowDown"?1:-1))}
    };
    app.modal(onlyPapers?T("项目文稿"):T("快速操作"),field,list);redraw();field.focus();
    const group=app.data.groupId,id=app.project;
    if(!app.caps.library||!group)return;
    api("/api/project?"+qs({id:group})).then(data=>{
      if(!field.isConnected||!$("modal").open||app.project!==id)return;
      for(const item of paperOptions(data.items.filter(d=>d.pdf))){
        if(item.id===id)continue;
        add(T("打开 · ")+item.title,()=>location.assign(paperPath(item.id)),"book","",true);
        if(app.reader.file)add(T("对照 · ")+item.title,()=>{
          location.assign("/#"+qs({project:group,compare:id+","+item.id}));
        },"columns","",true);
      }
      if(onlyPapers){
        $("modalTitle").textContent=data.project.name;
        if(!data.items.some(d=>d.id!==id&&d.pdf))
          list.after(el("p","hint",T("当前项目只有这一份可阅读的 PDF。")));
      }
      redraw(true);
    }).catch(()=>{
      if(field.isConnected)list.after(el("p","hint",T("项目文稿暂时无法读取，请稍后重试。")));
    });
  }
  app.commands=commands;$("more").onclick=()=>commands();
  $("siblingList").onclick=()=>commands(true);
  document.addEventListener("keydown",e=>{
    if($("modal").open || e.isComposing)return;
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();commands();return}
    if(e.key==="Escape")concentrate(false);
    if(/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)||e.ctrlKey||e.altKey||e.metaKey)return;
    if(e.key.toLowerCase()==="b"&&current().file&&!current().node.hidden)app.navigation.bookmark();
    if(e.key.toLowerCase()==="f"&&current().file)concentrate(!focused());
  });
  $("warnings").onclick=()=>$("diagnostics").click();
  // Only intercept deliberate two-finger gestures on paper. Preserve native
  // single-finger scrolling, text selection and zoom anywhere else.
  for(const node of document.querySelectorAll(".reader")){
    let pinch, tap, lastTap=0, lastX=0, lastY=0, start;
    const gap=t=>Math.hypot(t[0].clientX-t[1].clientX,t[0].clientY-t[1].clientY);
    node.addEventListener("touchstart",e=>{
      if(node.classList.contains("marking")){clearTimeout(tap);start=null;return}
      const touches=e.touches;
      start=touches.length===1?{x:touches[0].clientX,y:touches[0].clientY,t:Date.now()}:null;
      if(touches.length===2){
        clearTimeout(tap);
        pinch={gap:gap(touches),zoom:current().scale*.75};
      }
    },{passive:true});
    node.addEventListener("touchmove",e=>{
      if(!pinch||e.touches.length!==2)return;
      e.preventDefault();
      pinch.target=clamp(gap(e.touches)/Math.max(pinch.gap,1)*pinch.zoom,.25,4);
      const ratio=pinch.target/pinch.zoom;
      node.style.setProperty("--pinch",ratio);
      node.classList.add("pinching");
    },{passive:false});
    const cancel=()=>{node.classList.remove("pinching");node.style.removeProperty("--pinch");pinch=start=null};
    node.addEventListener("touchcancel",cancel);
    node.addEventListener("touchend",e=>{
      if(pinch){
        if(pinch.target)current().setZoom(Math.round(pinch.target*100)/100);
        cancel();return;
      }
      const t=e.changedTouches[0],now=Date.now();
      if(!start||now-start.t>320||Math.hypot(start.x-t.clientX,start.y-t.clientY)>8||
         !getSelection().isCollapsed||e.target.closest("button,a,mark"))return;
      if(now-lastTap<320&&Math.hypot(lastX-t.clientX,lastY-t.clientY)<36){
        clearTimeout(tap);lastTap=0;
        const r=current();r.setZoom(r.zoom==="width"||r.zoom==="page"?"1.25":"width");
      }else{
        lastTap=now;lastX=t.clientX;lastY=t.clientY;
        if(narrow.matches&&(e.target===node||e.target.classList.contains("textLayer"))){
          clearTimeout(tap);tap=setTimeout(()=>concentrate(!focused()),325);
        }
      }
    },{passive:true});
  }
}
