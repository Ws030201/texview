import {T} from "./language.js";
import {$,el,button,label,toast,fail} from "./common.js";
import {loadPDF,raster} from "./reader.js";
import {changes} from "./delta.js";
import {records,save,erase,ref,pairRecord,watchRecords} from "./records.js";
import {forgetDrafts} from "./annotations.js";
import {feedback,changeLabel,pageKey,pageLabel,pretty} from "./feedback.js";

const same=(a,b)=>!!(a&&b&&((a.id&&a.id===b.id)||(a.v&&a.v===b.v)));
const changed=row=>row.kind!=="same";
const readable=desc=>desc?.url||desc?.file;
const narrow=matchMedia("(max-width:760px)");
const limit=()=>narrow.matches?18:48;

export function reviewDesk(app){
  const compare=app.tools.compare;
  const form=feedback(app,draw);
  let generation=0,id="",data,latest,versions=[],choice="confirmed",pair,rows,changesOnly=true;
  let scan,notice="",progress="",issue="",cursor="",viewLimit=80,manual=false,loading=false;
  const holder=$("review"),banner=$("changeNotice");
  watchRecords(()=>id,$("modal"),confirmedChanged=>{
    if(loading||!data||!pair)return;
    if(confirmedChanged&&app.mode==="pdf"&&!manual){
      choice=data.confirmed?"confirmed":"prior";
      choose();
    }else{
      pair.record=pairRecord(data,pair.left,pair.right);
      draw();
    }
    if(app.tab==="thumbs")app.navigation?.update();
  });
  function stop(){
    scan?.abort();scan=null;progress="";
  }
  function reset(){
    generation++;stop();id="";data=latest=pair=rows=null;
    versions=[];loading=false;choice="confirmed";manual=false;
    notice=issue=cursor="";
    banner.hidden=$("changeCount").hidden=true;
    holder.replaceChildren();
    $("viewNotes").hidden=true;
    app.reading?.rows(null);
  }
  function resolve(ref){
    if(!ref)return null;
    if(same(ref,latest))return latest;
    const archived=versions.find(item=>same(ref,item));
    if(archived)return archived;
    if(same(ref,app.previous?.rev))return app.previous.rev;
    return ref;
  }
  function earlier(){
    if(app.previous?.rev&&!same(latest,app.previous.rev))return app.previous.rev;
    const chain=versions.filter(v=>v.kind!=="revision");
    const i=chain.findIndex(v=>same(v,latest));
    if(i>=0)return chain[i+1];
    return chain.find(v=>!latest.t||v.t<=latest.t);
  }
  function position(row){
    if(!row||!rows)return;
    const next=pageKey(row);
    if(cursor===next)return;
    cursor=next;
    highlight();
  }
  function highlight(){
    for(const node of holder.querySelectorAll(".change-row")){
      node.classList.toggle("active",node.dataset.key===cursor);
    }
    const target=holder.querySelector(".change-row.active");
    if(target&&app.tab==="history")target.scrollIntoView({block:"nearest"});
  }
  function selectPair(left,right,notify=false){
    stop();rows=null;issue=cursor="";viewLimit=80;
    pair={left,right,record:pairRecord(data,left,right)};
    if(same(left,right))issue="这就是你确认的版本。";
    else if(!left)issue=data.confirmed&&choice==="prior"?"暂无可用的上一版。":"确认此版后，可累计查看后续改动。";
    else if(!readable(left))issue="已保留确认记录。旧 PDF 无快照，无法恢复完整对比。";
    else if(!readable(right))issue="当前版本没有可读的 PDF。";
    if(!issue&&(right.file?.doc.numPages>limit()||left.pages>limit())){
      issue="长文档按需检查，可在检查期间继续阅读。";
      if(notify)toast(T("PDF 已更新"),T("检查变化"),()=>{app.openDrawer();app.showTab("history");inspect(true)});
    }else if(!issue&&choice!=="custom")inspect(notify);
    else if(notify)toast(T("PDF 已更新"),earlier()?T("对比上一版"):T("查看记录"),earlier()?previous:()=>{app.openDrawer();app.showTab("history")});
    draw();
  }
  function choose(notify=false){
    if(!latest||!data)return;
    const left=choice==="confirmed"&&data.confirmed?resolve(data.confirmed):earlier();
    selectPair(left,latest,notify);
  }
  async function opened(item,file,updating=false){
    const serial=++generation;
    stop();
    if(!item?.docId){reset();return}
    const switched=id!==item.docId;
    if(switched){choice="confirmed";versions=[];data=null}
    id=item.docId;pair=rows=null;loading=true;
    latest={id:item.archive||"",v:app.version||"draft-"+item.v,
            t:(app.data.pdfs||[]).find(p=>p.path===app.pdf)?.mtime||item.mtime,
            file,get title(){return T("当前版")}};
    if(file)file.rev={...latest,get title(){return T("上次阅读")}};
    draw();
    const state=await records(id);
    if(serial!==generation)return;
    data=state;
    if(switched||choice==="custom"||!manual)choice=data.confirmed?"confirmed":"prior";
    if(switched)manual=false;
    if(app.tab==="history"||data.confirmed||latest.id){
      try{await app.tools.history()}catch(e){fail(e)}
    }
    if(serial!==generation)return;
    loading=false;
    choose(updating);
    app.navigation?.update();
  }
  function history(items){
    versions=items.map(app.tools.version);
    if(!data||loading||app.mode==="compare")return;
    if(choice==="custom")return;
    if(pair?.left&&!readable(pair.left)&&readable(resolve(pair.left)))choose();
    else if(!pair?.left&&earlier()&&choice!=="custom")choose();
  }
  async function inspect(notify=false,files=null){
    if(!pair?.left||!pair.right||same(pair.left,pair.right))return;
    stop();
    const target=pair,controller=scan=new AbortController(),owned=[];
    const {signal}=controller;
    const load=async item=>{
      if(item.file)return item.file;
      const file=await loadPDF(item.url,controller,()=>{});
      owned.push(file);
      return file;
    };
    progress=()=>T("准备检查…");issue="";draw();
    try{
      const [a,b]=files||await Promise.all([load(target.left),load(target.right)]);
      const result=await changes(a.doc,b.doc,raster,signal,(label,n,total)=>{
        if(signal.aborted)return;
        progress=()=>T(label)+"  "+n+" / "+total;
        if($("reviewProgress"))$("reviewProgress").textContent=progress();
      });
      if(signal.aborted||target!==pair)return;
      rows=result;progress="";
      if(app.mode==="compare"&&compare.active())compare.align(rows);
      const first=rows.find(changed);
      if(notify&&app.mode==="pdf"&&(!app.caps.preview||!first||document.body.classList.contains("concentrate"))){
        const text=first?(first.b?T("已更新 · 第 ")+first.b+T(" 页有变化"):T("已更新 · 原第 ")+first.a+T(" 页已删除")):T("已更新 · 未发现图文变化");
        toast(text,choice==="confirmed"?T("对比确认版"):T("对比上一版"),()=>{if(pair===target)openPair(first)},9500);
      }
    }catch(e){
      if(signal.aborted||target!==pair)return;
      issue="未能完成图文检查，请重试或选择其他快照。";
      if(e?.name!=="AbortError")console.warn(T("texview · 页面比较失败"),e?.name||"Error");
      if(notify)toast(T("PDF 已更新 · 旧版数据不完整"));
    }finally{
      if(scan===controller){
        scan=null;progress="";draw();
      }
      for(const file of owned)file.close();
    }
  }
  async function openPair(row){
    if(!pair||!readable(pair.left)||!readable(pair.right)||same(pair.left,pair.right))return;
    const target=pair;
    stop();
    app.showTab("history");app.openDrawer();
    app.tools.hidePreview();
    const files=await compare.open(target.left,target.right);
    if(!files||target!==pair)return;
    index();draw();
    if(!rows)await inspect(false,files);
    if(app.mode!=="compare"||target!==pair||!compare.active())return;
    if(rows){
      compare.align(rows);
      const focus=row||rows.find(changed);
      if(focus)jump(focus);
    }
  }
  function custom(left,right){
    if(!data||!left||!right)return;
    choice="custom";selectPair(left,right);openPair();
  }
  function previous(){
    if(!data||!earlier()){app.showTab("history");app.openDrawer();return}
    choice="prior";manual=true;
    selectPair(earlier(),latest);
    openPair();
  }
  function back(){
    banner.hidden=true;
    if(choice==="custom"){
      choice=data?.confirmed?"confirmed":"prior";manual=false;choose();
    }else if(scan){stop();if(!rows)choose()}
    draw();
  }
  function jump(row){
    if(!row)return;
    $("toast").hidden=true;
    if(app.mode==="compare"&&compare.active()){
      compare.jump(row);position(row);
    }else if(app.mode==="pdf"&&row.b&&same(pair.right,latest)){
      app.reader.jump(row.b);position(row);
    }else{openPair(row);return}
    if(narrow.matches)app.closeDrawer();
  }
  function step(direction){
    const work=rows?.filter(changed)||[];
    if(!work.length)return;
    const i=work.findIndex(row=>pageKey(row)===cursor);
    const next=i<0?(direction===1?0:work.length-1):(i+direction+work.length)%work.length;
    if(next>=viewLimit){viewLimit=next+40;draw()}
    jump(work[next]);
  }
  function confirm(){
    if(!data||!latest?.file||!["pdf","compare"].includes(app.mode)||choice==="custom"||notice)return;
    data.confirmed=ref(latest);choice="confirmed";manual=false;
    save(id);choose();
    if(app.mode==="compare")app.tools.back();
    toast(latest.id?T("已确认此版 · 后续将累计显示改动"):T("已在本机确认 · 没有快照时，旧 PDF 被覆盖后可能无法恢复"));
  }
  async function clear(){
    const selected=id;
    $("modal").close();
    forgetDrafts(selected);
    const removed=await erase(selected);
    if(id!==selected)return;
    data=await records(id);
    if(id!==selected)return;
    choice="prior";manual=false;
    if(app.mode==="compare")app.tools.back();
    choose();app.navigation?.update();
    toast(removed?T("已清除此文稿的本机记录"):T("已清除内存记录，请同时检查浏览器存储设置"));
  }
  function index(){
    const src=app.main?app.data.mains?.find(m=>m.path===app.main):app.data.pdfs?.find(p=>p.path===app.pdf);
    const v=app.main?src?.pdf_v:src?.v;
    notice=app.mode!=="pdf"&&v&&v!==app.version?T("已收到新版，保留当前视图"):"";
    if(app.mode==="pdf"&&src?.tracking&&src.tracking!=="ready"){
      notice=["waiting","saving"].includes(src.tracking)?T("正在等待外部 PDF 写入完成…"):src.tracking;
    }
    banner.hidden=!notice;
    if(notice){
      banner.replaceChildren(el("span","",notice));
      if(app.mode!=="pdf")banner.append(button(T("打开最新版"),app.tools.back,"","refresh"));
    }
    if($("confirmVersion"))$("confirmVersion").disabled=!!notice||!latest?.file||
      choice==="custom"||!["pdf","compare"].includes(app.mode)||same(data?.confirmed,latest)||
      (app.caps.preview&&(!v||app.data.pendingPdf));
  }
  function draw(){
    const offset=$("history").scrollTop;
    holder.replaceChildren();
    const changes=rows?.filter(changed)||[];
    const changedCount=changes.length;
    app.reading?.rows(pair&&same(pair.right,latest)?changes:[],(pair?.left?.v||"")+"/"+(pair?.right?.v||""),choice);
    $("changeCount").hidden=!changedCount;
    $("changeCount").textContent=changedCount;
    if($("changeStep"))$("changeStep").hidden=!changedCount;
    if(!data||!pair||loading){
      $("viewNotes").hidden=true;
      if(loading)holder.append(el("p","hint",T("正在加载本机审阅记录…")));
      return;
    }
    const {left,right,record}=pair;
    const top=el("div","review-head");
    const title=el("strong","",T("审阅基线"));
    const approve=button(same(data.confirmed,latest)?T("已确认"):T("确认此版"),confirm,"","review");
    approve.id="confirmVersion";
    approve.title=T("只在当前浏览器保存版本标识");
    top.append(title,approve);
    const mode=el("select","baseline");mode.setAttribute("aria-label",T("选择审阅基线"));
    mode.append(new Option(T("上次确认"),"confirmed"),new Option(T("上一版"),"prior"),new Option(T("自选两版"),"custom"));
    mode.options[0].disabled=!data.confirmed;mode.value=choice;
    mode.onchange=()=>{
      if(app.mode==="compare"||app.mode==="history"){app.tools.leave();app.showReader()}
      manual=true;choice=mode.value;
      if(choice==="custom"){
        selectPair(null,latest);issue="请在时间线中勾选两版。";draw();
        $("versions").scrollIntoView({block:"start"});
        $("versions").querySelector("input")?.focus();
      }else choose();
    };
    const start=button(app.mode==="compare"?T("回到阅读"):T("并排审阅"),()=>app.mode==="compare"?app.tools.back():openPair(),"primary","compare");
    start.id="reviewPair";
    start.disabled=!readable(left)||!readable(right)||same(left,right);
    const controls=el("div","review-select");
    controls.append(mode,start);
    holder.append(top,controls);
    if(left&&!same(left,right)){
      const range=el("div","period");
      range.append(el("span","",pretty(left)),el("span","","→"),el("span","",pretty(right)));
      holder.append(range);
    }
    if(issue){
      holder.append(el("p","hint",T(issue)));
      if(readable(left)&&readable(right)&&!same(left,right))holder.append(button(T("检查变化"),()=>inspect(),"scan","search"));
    }
    if(!app.caps.preview&&!latest.id&&latest.file&&!data.confirmed)
      holder.append(el("p","hint",T("只读模式不保存 PDF。开启外部跟踪后可恢复跨次对比。")));
    if(progress){
      const box=el("div","review-head");
      const status=el("small","",progress());status.id="reviewProgress";
      box.append(status,button(T("取消"),()=>{stop();issue="已暂停检查。";draw()}));holder.append(box);
    }
    if(rows){
      const rowHead=el("div","review-head");
      const filter=button(changesOnly?T("只看变化"):T("全部页面"),()=>{changesOnly=!changesOnly;draw()},changesOnly?"selected":"");
      filter.setAttribute("aria-pressed",String(changesOnly));
      rowHead.append(el("b","",changedCount+T(" 页变化")),filter);
      holder.append(rowHead);
      if(!changedCount)holder.append(el("p","hint",T("未检测到正文或版面变化。")));
      const list=el("div","changes");
      const filtered=changesOnly?rows.filter(changed):rows;
      for(const row of filtered.slice(0,viewLimit)){
        const key=pageKey(row),saved=record.pages[key];
        const item=el("div","change-row"+(key===cursor?" active":""));
        item.dataset.key=key;
        const check=el("input");check.type="checkbox";check.checked=!!saved?.checked;
        check.setAttribute("aria-label",T("加入清单 · ")+pageLabel(row));
        check.onchange=()=>{form.toggle(id,record,row,check.checked);draw()};
        const link=button(pageLabel(row),()=>jump(row),"change-link");
        const mark=el("span","badge "+(row.uncertain?"warn":row.kind==="removed"?"error":row.kind==="added"?"ok":""),changeLabel(row));
        link.append(mark);
        if(row.uncertain)link.title=T("这段连续页面的配对把握较低，请核对页码。");
        const note=label(button("",()=>form.note(id,record,row),"square","note"),T("写意见 · ")+pageLabel(row));
        item.append(check,link,note);
        if(saved?.note)item.append(button(saved.note,()=>form.note(id,record,row),"page-note"));
        list.append(item);
      }
      if(filtered.length>viewLimit)list.append(button(T("再显示 80 页"),()=>{viewLimit+=80;draw()}));
      holder.append(list);
      if(changedCount)holder.append(el("small","keys",T("J / K 跳转变化页 · 勾选后可复制")));
    }
    holder.append(form.draw(id,record,data,clear));
    $("history").scrollTop=offset;
    index();
  }
  document.addEventListener("keydown",e=>{
    if(e.isComposing||e.ctrlKey||e.altKey||e.metaKey||$("modal").open||
      /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)||!["pdf","compare"].includes(app.mode))return;
    if(rows&&["j","k"].includes(e.key.toLowerCase())){
      e.preventDefault();step(e.key.toLowerCase()==="j"?1:-1);
    }
  });
  function annotate(context={}){
    if(app.mode!=="pdf"||!latest?.file||latest.file!==app.reader.file||!data||!pair?.record||!same(pair.right,latest)){
      toast(T("请等待当前版本加载后再写意见。"));return;
    }
    const anchor=app.reader.anchor;
    form.annotate(id,pair.record,context.figure?context:{
      page:anchor.page,ratio:anchor.ratio,column:anchor.column,...context
    });
  }

  function figureNotes(target){
    if(!latest||!data||app.mode!=="pdf")return [];
    return form.currentNotes(data,latest).filter(x=>x.note.target===target&&!x.stale)
      .map(({record,note})=>({note,edit:()=>form.annotate(id,record,note,note)}));
  }
  function diagnostic(d,t){
    if(!data||!pair)return toast(T("请先打开主稿，稍候再添加诊断。"));
    if(notice||!same(pair.right,latest))return toast(T("当前对比与诊断属于不同版本，请先返回最新版。"),T("返回阅读"),app.tools.back);
    form.add(id,pair.record,d,t);
  }
  return {opened,history,index,figureNotes,custom,previous,position,step,back,reset,confirm,diagnostic,jump,openPair,annotate,
    document:()=>({id,data}),baseline:()=>data?.confirmed,draw};
}
