import {T,labels} from "./language.js";
import {$,el,button,icon} from "./common.js";
import {markPreview,describeRegion} from "./marks.js";
import {revision,savePair} from "./records.js";

export const topics=labels({wording:"文字",layout:"排版",data:"数据",labels:"标注",color:"配色",logic:"论证"});
const redact=s=>s
  .replace(/(?:https?:\/\/|www\.)\S+/gi,T("[链接已省略]"))
  .replace(/((?:--|[?&])?(?:token|ticket|csrf|password|passwd|authorization|cookie|secret|api[_-]?key|口令|密码)\s*(?:[:=：]\s*|\s+))(?:bearer\s+)?[^\s,;]+/gi,T("$1[已隐藏]"))
  .replace(/\b(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{12,}/g,T("[已隐藏]"));
export const clean=s=>redact(String(s??"").replace(/[\r\n\t]+/g," ").trim());
const cleanNote=s=>redact(s.trim().replace(/\r\n?/g,"\n").replace(/[\t ]+/g," ")).replace(/\n{3,}/g,"\n\n");
export const annotationPlace=note=>note.figure||(T("第 ")+note.page+(note.endPage>note.page?"–"+note.endPage:"")+T(" 页"));
export const regionSource=note=>note.excerpt?T("正文节选"):note.figure?T("原图区域"):T("页面区域");
export const selected=note=>!note.done&&note.checked!==false;
const drafts=new Map();
export function forgetDrafts(id){
  for(const [key,value] of drafts)if(value.id===id)drafts.delete(key);
}
export function figureContext(f){
  // Never use a page number within an illustration PDF as the manuscript page.
  const path=f.path||"";
  const relative=path&&!/^(?:\/|[a-z]:|\\\\)|(?:^|[\\/])\.\.(?:[\\/]|$)/i.test(path)?path:"";
  return {figure:f.label||path.split("/").pop()||f.caption?.slice(0,64)||T("文中图表"),
    target:f.id,assetVersion:f.v||"",path:relative,assetPage:f.kind==="pdf"?f.page||1:0,
    excerpt:f.kind==="table"||f.kind==="inline"};
}

export function editComment({app,id,record,context,existing,preview,onChange}){
  const dialog=$("modal"),title=annotationPlace(context);
  const key=JSON.stringify([id,revision(record.right),existing?.uid,context.target,context.assetVersion,
    context.figure?0:context.page,context.endPage||0,context.quote?context.ratio:null]);
  const draft=drafts.get(key);
  const editor=el("div","remark-body"),form=el("div","remark-form");
  const area=el("textarea","opinion");area.id="commentText";area.maxLength=800;
  area.setAttribute("aria-label",T("给 Agent 的修改意见"));
  area.placeholder=context.figure?T("例如，放大纵轴单位，把图例移到绘图区外。"):T("希望 Agent 怎么改？");
  area.value=draft?.text??existing?.note??"";
  let topic=draft?.topic??existing?.topic??"",box=draft?draft.box:context.region||null;
  let page=context.page||0,crop=context.crop,previewTools,closed=false,added=0;
  const options=el("div","remark-topics");
  options.role="group";options.setAttribute("aria-label",T("意见类型（可选）"));
  const updateTopic=()=>{
    for(const node of options.children)node.setAttribute("aria-pressed",String(topic===node.dataset.topic));
  };
  for(const k of (context.figure?["labels","data","color","layout","wording"]:["wording","logic","data","layout","labels"])){
    const chip=button(topics[k],()=>{topic=topic===k?"":k;updateTopic();area.focus({preventScroll:true})});
    chip.dataset.topic=k;options.append(chip);
  }
  updateTopic();
  const include=el("input");include.type="checkbox";include.checked=draft?.include??!!existing?.quote;
  const quote=clean(context.quote||"").slice(0,300);
  const location=el("div","remark-location");
  function drawPlace(){
    location.replaceChildren(icon(box?"region":context.figure?"picture":"book"));
    const source=box?regionSource(context)+" · "+describeRegion(box):
      context.figure?T("整张图表"):T("本页");
    const text=el("span","",source);text.title=source;location.append(text);
  }
  drawPlace();
  if(context.path&&context.path!==title){
    const file=el("div","remark-path",context.path);file.title=context.path;form.append(file);
  }
  if(quote){
    const option=el("label","quote-option");
    option.append(include,el("span","",T("将这段原文附在意见里")));
    form.append(el("blockquote","",quote),option);
  }
  const controller=new AbortController(),{signal}=controller;
  const panel=el("div","mark-panel");
  if(preview){
    editor.classList.add("with-media");
    panel.append(el("p","",T("正在读取…")));editor.append(panel);
    form.append(location);
  }else if(box){
    form.append(location,el("p","remark-stale",T("原版本不可预览，已保留之前的标记位置。")));
  }
  const actions=el("div","note-controls"),status=el("div","remark-status");
  const count=el("small","grow");
  const urgent=el("input");urgent.type="checkbox";urgent.checked=draft?.urgent??!!existing?.urgent;
  const priority=el("label","priority-option");priority.append(urgent,el("span","",T("优先处理")));
  status.append(priority,count);
  const state=()=>({text:area.value,topic,urgent:urgent.checked,include:include.checked,box});
  const newer=el("p","");newer.id="remarkUpdates";newer.hidden=true;
  newer.textContent=T("项目有更新。此条意见将保留在打开时的版本。");
  const progress=el("p","remark-progress");progress.hidden=true;progress.role="status";
  function finish(saved,continueWriting=false){
    if(closed)return;
    drafts.delete(key);
    record.annotations??=[];
    if(existing)record.annotations=record.annotations.filter(n=>n!==existing);
    if(saved)record.annotations.push(saved);
    savePair(id,record);
    if(continueWriting){
      onChange(saved,true);
      previewTools?.next();
      box=null;drawPlace();area.value="";topic="";updateTopic();
      urgent.checked=false;area.oninput();initial=JSON.stringify(state());
      form.querySelector(".draft-notice")?.remove();
      progress.textContent=T("本次已保存 ")+(++added)+T(" 条，可继续标记。");
      progress.hidden=false;
      area.blur();dialog.scrollTop=0;
      if(innerWidth>760)area.focus({preventScroll:true});
      return;
    }
    closed=true;dialog.close();onChange(saved);
  }
  function save(more){
    const text=cleanNote(area.value);
    if(!text)return;
    const uid=existing?.uid||Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(16)).join("-");
    const saved={uid,page,endPage:context.endPage||0,figure:clean(context.figure).slice(0,180),target:context.target||"",
      ratio:context.ratio||0,column:context.column||0,note:text,checked:existing?.checked!==false,
      done:!!existing?.done,urgent:urgent.checked,topic,edited:Date.now()};
    if(context.figure)Object.assign(saved,{path:clean(context.path).slice(0,320),assetVersion:context.assetVersion||"",
      assetPage:context.assetPage||0,excerpt:!!context.excerpt});
    if(box)saved.region=box;
    if(box&&crop)saved.crop=crop;
    if(include.checked&&quote)saved.quote=quote;
    finish(saved,more);
  }
  const submit=button(T("保存意见"),()=>save(false),"primary","check");
  const again=!existing&&preview&&!quote?button(T("保存并继续"),()=>save(true),"add-another","plus"):null;
  if(again){
    again.id="saveAnother";again.title=T("保存并继续")+" · Ctrl / ⌘ + Shift + Enter";
  }
  submit.id="saveComment";submit.title=T("保存意见")+" · Ctrl / ⌘ + Enter";
  if(existing){
    const remove=button(T("移除意见"),()=>{
      const confirm=button(T("确认删除"),()=>finish(null),"bad");
      remove.replaceWith(confirm);confirm.focus();
    },"bad");
    actions.append(remove);
  }
  area.oninput=()=>{
    submit.disabled=!area.value.trim();count.textContent=area.value.length+" / 800";
    if(again)again.disabled=submit.disabled;
    progress.hidden=true;
  };
  area.oninput();
  area.onkeydown=e=>{if(!e.isComposing&&e.key==="Enter"&&(e.ctrlKey||e.metaKey)){e.preventDefault();(e.shiftKey&&again?again:submit).click()}};
  const cancel=button(T("取消"),()=>dialog.close(),"remark-cancel");
  actions.append(el("span","grow"),again||cancel,submit);
  if(draft){
    const banner=el("div","draft-notice");
    banner.append(el("span","grow",T("已恢复本次阅读的草稿")),button(T("丢弃草稿"),()=>{
      drafts.delete(key);closed=true;dialog.close();
    }));
    form.prepend(banner);
  }
  const heading=el("label","remark-label",T("给 Agent 的修改意见"));heading.htmlFor=area.id;
  form.append(heading,options,area,status,progress,el("p","remark-private",T("意见只保存在当前浏览器。复制清单后可交给 Agent。")),newer,actions);
  editor.append(form);
  app.modal(title+" · "+(existing?T("编辑意见"):T("写意见")),editor);
  dialog.dataset.view="remark";
  let initial=JSON.stringify(state());
  dialog.addEventListener("close",()=>{
    controller.abort();previewTools?.dispose();
    // Keep incomplete work only in this tab, with no pixels or unredacted source in storage.
    if(!closed&&JSON.stringify(state())!==initial){
      drafts.delete(key);
      if(area.value.trim()||box){
        drafts.set(key,{...state(),id});
        if(drafts.size>20)drafts.delete(drafts.keys().next().value);
      }
    }
    if(!dialog.open)editor.remove();
  },{once:true});
  if(preview)Promise.resolve().then(()=>preview(signal)).then(result=>{
    if(signal.aborted||!panel.isConnected)return;
    if(!result?.node)throw new Error();
    if(result.page)page=result.page;
    if(result.crop)crop=result.crop;
    const {node}=result;
    if((node.naturalWidth||node.width)>(node.naturalHeight||node.height)*1.4){
      editor.classList.add("wide-media");
    }
    previewTools=markPreview(panel,node,box,value=>{box=value;drawPlace()},context.figure||"page-"+page);
  }).catch(()=>{
    if(signal.aborted)return;
    panel.replaceChildren(el("p","",T("当前无法显示原图。仍可填写意见。")));
  });
  if(innerWidth>760||quote)area.focus({preventScroll:true});
}
