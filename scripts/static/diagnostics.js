import {T,labels} from "./language.js";
import {copyText,diagnosticKey} from "./feedback.js";
import {$,el,api,qs,button,label,fail,base,date} from "./common.js";

const names=labels({external:"外部日志",queued:"排队中",running:"构建中",ok:"构建成功",failed:"构建失败",timeout:"已超时",cancelled:"已取消"});
const tones={queued:"busy",running:"busy",ok:"ok",failed:"error",timeout:"error"};
const categories=["Error","Overfull","Underfull","undefined reference","missing citation","missing font","Warning"];
const titles=labels({"undefined reference":"引用未定义","missing citation":"缺少引文","missing font":"缺少字体",Warning:"其他警告"});
export function diagnostics(app,source){
  let panel=$("panel"),view="issues",timer,generation=0,lastID="",offset=0,log="",state={},filter="";
  const tabs=el("div","panel-tabs"),issues=button(T("问题"),()=>select("issues")),stream=button(T("实时日志"),()=>select("log"));
  const status=el("span","badge"),auto=el("span","muted");
  const pause=button(T("暂停跟随"),()=>{paused=!paused;pause.textContent=paused?T("恢复跟随"):T("暂停跟随");if(!paused)pre.scrollTop=pre.scrollHeight});
  const copy=button(T("复制"),()=>copyText(app,log,T("日志已复制")));
  const category=el("select");category.setAttribute("aria-label",T("按问题类型筛选"));
  category.append(new Option(T("全部分类"),""),...categories.map(k=>new Option(titles[k]||k,k)));
  category.onchange=()=>{filter=category.value;showIssues()};
  const area=el("div","issues"),pre=el("pre","log");
  let paused=false;
  function close(){
    panel.hidden=true;clearTimeout(timer);generation++;
  }
  function select(next){
    view=next;
    issues.classList.toggle("selected",view==="issues");
    stream.classList.toggle("selected",view==="log");
    area.hidden=category.hidden=view==="log";
    pre.hidden=pause.hidden=copy.hidden=view!=="log";
    if(view==="log"&&!paused)pre.scrollTop=pre.scrollHeight;
  }
  function showIssues(){
    const data=[...new Map((state.diagnostics||[]).map(d=>[diagnosticKey(d),d])).values()];
    data.sort((a,b)=>categories.indexOf(a.kind)-categories.indexOf(b.kind));
    const items=data.filter(x=>!filter||x.kind===filter);
    issues.textContent=T("问题 ")+data.length;
    const running=["running","queued"].includes(state.status);
    area.replaceChildren();
    if(state.external){
      const when=state.stale?T("早于源码，诊断可能已过期"):T("最近写入");
      area.append(el("p","log-origin"+(state.stale?" old":""),state.external+" · "+date(state.t)+" · "+when+
        (state.truncated?T(" · 已截取日志末尾"):"")));
    }
    if(!items.length){
      let note=T(state.error)||(!state.status?T("暂无本次服务的构建记录。"):running?T("日志正在更新，完成后将显示诊断。"):T("没有匹配的问题。"));
      if(!app.caps.auto&&!app.caps.build&&!state.status)note+=T(" 可用 --build 开启自动构建。");
      area.append(el("p","hint",note));
    }
    for(const d of items){
      const b=button("",()=>source(d.file||app.main,d.line),"issue");
      b.append(el("span","badge "+(d.kind==="Error"?"error":"warn"),titles[d.kind]||d.kind),
        el("span","message",d.message),el("code","",base(d.file||app.main)+(d.line?":"+d.line:"")));
      b.title=d.kind+" · "+(d.file||app.main);
      const row=el("div","issue-line");
      const add=label(button("",()=>app.review.diagnostic(d,state.t),"square","plus"),T("加入审阅清单"));
      const text=[d.kind,(d.file||app.main)+(d.line?":"+d.line:""),d.message].join(" · ");
      const clone=label(button("",()=>copyText(app,text,T("已复制此条诊断")),"square","copy"),T("复制此条诊断"));
      row.append(b,clone,add);area.append(row);
    }
  }
  async function refresh(){
    if(panel.hidden)return;
    const seq=++generation;
    clearTimeout(timer);
    try{
      const d=await api("/api/log?"+qs({p:app.project,m:app.main,offset,id:lastID}));
      if(seq!==generation)return;
      if(lastID!==d.id||d.reset)log="";
      log=(log+(d.log||"")).slice(-524288);
      lastID=d.id||"";offset=d.offset||0;
      const changed=state.status!==d.status||state.id!==d.id;
      state=d;
      status.className="badge "+(tones[d.status]||"");
      status.textContent=names[d.status]||T("未构建");
      auto.textContent=app.caps.auto?T("自动"):app.caps.track?T("跟踪 PDF"):"";
      if(d.status==="external")update();
      if(pre.textContent!==log){
        pre.textContent=log;
        if(!paused)pre.scrollTop=pre.scrollHeight;
      }
      showIssues();
      if(changed&&d.status==="failed")select("issues");
      if(["running","queued"].includes(d.status))timer=setTimeout(refresh,500);
    }catch(e){fail(e)}
  }
  function open(mode){
    if(panel.hidden){
      panel.hidden=false;
      tabs.replaceChildren(issues,stream,status,auto,el("div","grow"),category,pause,copy,
        label(button("",close,"square","close"),T("关闭面板")));
      panel.replaceChildren(tabs,area,pre);
    }
    select(mode);
    refresh();
  }
  function reset(){
    log="";offset=0;state={};lastID="";filter=category.value="";pre.textContent="";
    showIssues();close();
  }
  async function run(path="/api/build",extra={}){
    try{
      await app.post(path,{p:app.project,m:app.main,...extra});
      app.closeDrawer();
      open("log");app.refresh();
    }catch(e){fail(e)}
  }
  function update(){
    const external=app.data.mains?.find(x=>x.path===app.main)?.externalLog;
    const b=app.data.builds?.[app.main]||(state.external&&external&&state.t===external.t?state:{});
    const t=names[b.status]||"";
    const duration=Number.isFinite(b.duration)?" · "+b.duration.toFixed(1)+" s":"";
    const mode=app.caps.auto?T("自动构建"):app.caps.track?T("外部跟踪"):app.caps.build?T("手动构建"):T("只读");
    $("lastBuild").textContent=(b.status==="external"||(!t&&external)?mode+T(" · 外部日志"):t||mode)+duration;
    $("lastBuild").title=external&&!app.data.builds?.[app.main]?external.path+" · "+date(external.t)+(external.stale?T(" · 可能已过期"):""):mode;
    $("lastBuild").className=tones[b.status]||"";
    $("warnings").hidden=!Number.isFinite(b.warnings);
    $("warnings").textContent=(b.warnings||0)+T(" 警告");
    $("warnings").className=b.warnings?"badge warn":"";
    $("diagnostics").classList.toggle("bad",["failed","timeout"].includes(b.status)||!!b.diagnostics?.some(x=>x.kind==="Error"));
    $("build").disabled=!app.main || ["running","queued"].includes(b.status);
    if(!app.caps.source)close();
  }
  $("diagnostics").onclick=()=>panel.hidden?open(view):close();
  $("build").onclick=()=>run();
  function relabel(){
    stream.textContent=T("实时日志");
    pause.textContent=paused?T("恢复跟随"):T("暂停跟随");
    copy.textContent=T("复制");
    category.setAttribute("aria-label",T("按问题类型筛选"));
    for(const option of category.options)option.textContent=option.value?(titles[option.value]||option.value):T("全部分类");
    if(tabs.lastElementChild)label(tabs.lastElementChild,T("关闭面板"));
    status.textContent=names[state.status]||T("未构建");
    auto.textContent=app.caps.auto?T("自动"):app.caps.track?T("跟踪 PDF"):"";
    const top=area.scrollTop;
    showIssues();area.scrollTop=top;
  }
  return {reset,run,refresh,update,close,relabel};
}
