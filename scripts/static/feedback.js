import {T,english} from "./language.js";
import {$,el,button,label,date,toast} from "./common.js";
import {savePair,revision} from "./records.js";

export const pageKey=row=>(row.a||0)+"/"+(row.b||0);
const words={added:T("新增"),removed:T("删除"),same:T("未变"),changed:T("修改")};
export function pageLabel(row){
  const pages=row.a&&row.b&&row.a!==row.b?row.a+" → "+row.b:row.b||row.a;
  return T("第 ")+pages+T(" 页");
}
export const changeLabel=row=>row.uncertain?T("需核对"):row.visual?T("图文"):words[row.kind];
const clean=s=>String(s??"").replace(/[\r\n\t]+/g," ").trim()
  .replace(/(?:https?:\/\/|www\.)\S+/gi,T("[链接已省略]"))
  .replace(/((?:--|[?&])?(?:token|ticket|csrf|password|passwd|authorization|cookie|secret|api[_-]?key|口令|密码)\s*(?:[:=：]\s*|\s+))(?:bearer\s+)?[^\s,;]+/gi,T("$1[已隐藏]"))
  .replace(/\b(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{12,}/g,T("[已隐藏]"));
const literal=s=>clean(s).replace(/([\\`*_\[\]<>])/g,"\\$1");
export const pretty=ref=>ref?.t?date(ref.t):T("未归档");
const version=ref=>ref?pretty(ref)+" · "+literal(revision(ref)):T("无基线");
export function annotationsFor(data,right){
  const result=[];
  if(!right)return result;
  for(const record of Object.values(data.pairs)){
    const matches=(record.right?.v&&record.right.v===right.v)||(record.right?.id&&record.right.id===right.id);
    if(matches)for(const note of record.annotations||[])result.push({record,note});
  }
  return result.sort((a,b)=>(a.note.page||Infinity)-(b.note.page||Infinity)||a.note.edited-b.note.edited);
}
const annotationPlace=note=>note.figure||(T("第 ")+note.page+(note.endPage>note.page?"–"+note.endPage:"")+T(" 页"));
export function markdown(doc,pair,source=true,annotations=pair.annotations||[]){
  const out=[T("## 论文审阅 · ")+literal(doc),""];
  if(pair.left)out.push(T("- 对照版 ")+version(pair.left));
  out.push(T("- 审阅版 ")+version(pair.right));
  const pages=Object.values(pair.pages).filter(v=>v.checked).sort((a,b)=>(a.b||a.a)-(b.b||b.a));
  if(pages.length)out.push("",T("### 请检查的页面"));
  for(const row of pages){
    out.push("- [ ] "+pageLabel(row)+"（"+words[row.kind]+(row.uncertain?T("，页码匹配需核对"):"")+"）"+
      (row.note?" "+literal(row.note):""));
  }
  const notes=annotations.filter(note=>note.checked!==false);
  if(notes.length)out.push("",T("### 文中意见"));
  for(const note of notes){
    out.push("- [ ] "+literal(annotationPlace(note))+(note.quote?T(" · 原文「")+literal(note.quote)+(english?"”":"」"):"")+
      " · "+literal(note.note));
  }
  if(source&&pair.diagnostics.length){
    out.push("",T("### 编译诊断"));
    for(const d of pair.diagnostics)out.push("- [ ] "+literal(d.kind)+" · "+literal(d.file)+
      (d.line?":"+d.line:"")+" — "+literal(d.message)+(d.t?"（"+date(d.t)+"）":""));
  }
  return out.join("\n");
}
export async function copyText(app,value,message){
  try{
    if(navigator.clipboard)await navigator.clipboard.writeText(value);
    else{
      const area=el("textarea","copy-buffer");
      area.value=value;
      const parent=$("modal")?.open?$("modalBody"):document.body;
      parent.append(area);area.focus();area.select();
      try{if(!document.execCommand("copy"))throw new Error()}finally{area.remove()}
    }
    toast(message);
  }catch{
    const area=el("textarea","export");
    area.readOnly=true;area.value=value;
    app.modal(T("请手动复制"),el("p","hint",T("浏览器未允许直接写入剪贴板。")),area);
    area.focus();area.select();
  }
}
export const diagnosticKey=d=>JSON.stringify([d.kind,d.file,d.line,clean(d.message)]);
export function feedback(app,refresh){
  const copy=(pair,annotations)=>copyText(app,markdown((app.data.name||app.project)+" / "+(app.main||app.pdf),pair,app.caps.source,annotations),T("已复制 Markdown 审阅清单"));
  function annotate(id,record,context,existing=null){
    const title=annotationPlace(context);
    const area=el("textarea","opinion");area.id="commentText";
    area.setAttribute("aria-label",T("给 Agent 的修改意见"));
    area.maxLength=800;area.placeholder=T("希望 Agent 怎么改？");
    area.value=existing?.note||"";
    const body=el("div","remark-body");
    const include=el("input");include.type="checkbox";include.checked=!!existing?.quote;
    const quote=clean(context.quote||"").slice(0,300);
    if(quote){
      const option=el("label","quote-option");
      option.append(include,el("span","",T("将这段原文附在意见里")));
      body.append(el("blockquote","",quote),option);
    }
    const actions=el("div","note-controls");
    const submit=button(T("保存意见"),()=>{
      const text=clean(area.value);
      if(!text)return;
      const uid=existing?.uid||Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(16)).join("-");
      const saved={uid,page:context.page||0,endPage:context.endPage||0,figure:clean(context.figure||"").slice(0,180),
        target:context.target||"",ratio:context.ratio||0,column:context.column||0,
        note:text,checked:true,edited:Date.now()};
      if(include.checked&&quote)saved.quote=quote;
      record.annotations??=[];
      if(existing)record.annotations[record.annotations.indexOf(existing)]=saved;
      else record.annotations.push(saved);
      savePair(id,record);$("modal").close();refresh();
      const all=annotationsFor(app.review.document().data||{pairs:{}},record.right).map(x=>x.note);
      toast(T("已保存 · ")+title,T("复制清单"),()=>copy(record,all));
    },"primary","check");
    submit.id="saveComment";
    const remove=button(T("移除意见"),()=>{
      record.annotations=record.annotations.filter(x=>x!==existing);
      savePair(id,record);$("modal").close();refresh();
    },"bad");
    const count=el("small","grow");
    area.oninput=()=>{submit.disabled=!area.value.trim();count.textContent=area.value.length+" / 800"};
    area.oninput();
    area.onkeydown=e=>{if(!e.isComposing&&e.key==="Enter"&&(e.ctrlKey||e.metaKey))submit.click()};
    const newer=el("p","");newer.id="remarkUpdates";newer.hidden=true;
    newer.textContent=T("项目有更新。此条意见将保留在打开时的版本。");
    if(existing)actions.append(remove);
    actions.append(count,submit);
    body.append(area,el("p","",T("意见只保存在当前浏览器。复制清单后可交给 Agent。")),newer,actions);
    app.modal(title+" · "+(existing?T("编辑意见"):T("写意见")),body);
    $("modal").dataset.view="remark";area.focus();
  }

  function note(id,pair,row){
    const key=pageKey(row),current=pair.pages[key];
    const field=el("textarea","opinion");
    field.maxLength=800;field.placeholder=T("希望 Agent 如何调整这一页？");
    field.setAttribute("aria-label",T("给 Agent 的意见"));
    field.value=current?.note||"";
    const submit=button(T("保存并勾选"),()=>{
      pair.pages[key]={...row,note:clean(field.value),checked:true};
      savePair(id,pair);$("modal").close();refresh();
    },"primary");
    const drop=button(T("移除意见"),()=>{
      delete pair.pages[key];savePair(id,pair);$("modal").close();refresh();
    });
    const tools=el("div","note-controls");tools.append(drop,submit);drop.hidden=!current;
    field.onkeydown=e=>{if(!e.isComposing&&e.key==="Enter"&&(e.ctrlKey||e.metaKey))submit.click()};
    app.modal(pageLabel(row)+" · "+changeLabel(row),field,el("p","hint",T("意见仅保存在当前浏览器。请勿填写口令。")),tools);
    field.focus();
  }
  function toggle(id,pair,row,checked){
    const key=pageKey(row);
    if(!checked&&!pair.pages[key]?.note)delete pair.pages[key];
    else pair.pages[key]={...row,note:pair.pages[key]?.note||"",checked};
    savePair(id,pair);
  }
  function add(id,pair,d,t){
    const item={kind:d.kind,file:clean(d.file||app.main),line:d.line||0,message:clean(d.message).slice(0,600),t:t||0};
    const k=diagnosticKey(item);
    if(pair.diagnostics.some(x=>diagnosticKey(x)===k))return toast(T("这条诊断已在清单中"));
    pair.diagnostics.push(item);savePair(id,pair);refresh();
    toast(T("已加入审阅清单"),T("查看清单"),()=>{app.openDrawer();app.showTab("history")});
  }
  function entry(id,pair,redraw){
    const box=el("section","past-pair");
    const title=el("div","note-controls");
    const when=pair.left?pretty(pair.left)+" → "+pretty(pair.right):pretty(pair.right);
    const copyOne=label(button("",()=>copy(pair),"square","copy"),T("复制这组清单"));
    const remove=label(button("",()=>{
      const confirm=button(T("确认删除"),()=>{
        pair.pages={};pair.diagnostics=[];pair.annotations=[];savePair(id,pair);redraw();refresh();
      },"bad");remove.replaceWith(confirm);
    },"square","close"),T("删除这组意见"));
    title.append(el("b","grow",when),copyOne,remove);
    box.append(title);
    for(const row of Object.values(pair.pages)){
      const line=el("div","note-controls");
      const edit=button(pageLabel(row)+(row.note?" · "+row.note:""),()=>note(id,pair,row),"past-note");
      line.append(edit,label(button("",()=>{
        delete pair.pages[pageKey(row)];savePair(id,pair);redraw();refresh();
      },"square","close"),T("移除此页")));
      box.append(line);
    }
    for(const comment of pair.annotations||[]){
      const line=el("div","note-controls");
      const edit=button(annotationPlace(comment)+" · "+comment.note,()=>annotate(id,pair,comment,comment),"past-note");
      line.append(edit,label(button("",()=>{
        pair.annotations.splice(pair.annotations.indexOf(comment),1);savePair(id,pair);redraw();refresh();
      },"square","close"),T("移除此条意见")));
      box.append(line);
    }
    if(app.caps.source)for(const d of pair.diagnostics){
      const line=el("div","note-controls");
      line.append(el("small","grow",d.kind+" · "+d.file+(d.line?":"+d.line:"")+"  "+d.message),
        label(button("",()=>{
          pair.diagnostics.splice(pair.diagnostics.indexOf(d),1);savePair(id,pair);redraw();refresh();
        },"square","close"),T("移除此条诊断")));
      box.append(line);
    }
    return box;
  }
  function history(id,data,clear){
    const list=el("div","notes-list");
    const render=()=>{
      const pairs=Object.values(data.pairs).sort((a,b)=>b.edited-a.edited);
      list.replaceChildren(...pairs.map(pair=>entry(id,pair,render)));
      if(!pairs.length)list.append(el("p","hint",T("还没有保存的意见。可勾选变化页或添加编译诊断。")));
    };
    render();
    const wipe=button(T("清除此文稿的本机记录"),()=>{
      app.modal(T("清除审阅记录"),el("p","",T("将删除此浏览器中当前文稿的确认版本、意见与书签。服务器上的快照会保留。")),
        button(T("确认清除"),clear,"bad"));
    },"bad");
    app.modal(T("本机审阅记录"),list,wipe);
  }
  function draw(id,pair,data,clear){
    const actions=el("div","review-actions");
    const notes=annotationsFor(data,pair.right);
    const count=Object.values(pair.pages).filter(v=>v.checked).length+(app.caps.source?pair.diagnostics.length:0)+
      notes.filter(x=>x.note.checked!==false).length;
    const countLabel=$("quickNote").querySelector("em");
    countLabel.textContent=notes.length;countLabel.hidden=!notes.length;
    const copyList=button(T("复制清单")+(count?" · "+count:""),()=>copy(pair,notes.map(x=>x.note)),"","copy");
    copyList.id="copyList";copyList.disabled=!count;
    copyList.title=T("将勾选的页面、意见及诊断复制为 Markdown");
    const log=button(T("本机记录"),()=>history(id,data,clear),"","history");
    actions.append(copyList,log);
    if(!notes.length)return actions;
    const group=el("section","reading-notes");
    group.append(el("strong","",T("文中意见 · ")+notes.length));
    for(const {record,note:comment} of notes){
      const row=el("div","reading-note");
      const check=el("input");check.type="checkbox";check.checked=comment.checked!==false;
      check.setAttribute("aria-label",T("加入清单 · ")+annotationPlace(comment));
      check.onchange=()=>{comment.checked=check.checked;savePair(id,record);refresh()};
      const edit=label(button("",()=>annotate(id,record,comment,comment),"square","note"),T("编辑此条意见"));
      const open=button("",()=>{
        if(app.mode!=="pdf"){annotate(id,record,comment,comment);return}
        app.closeDrawer();
        if(comment.figure)app.figures.target(comment.target||comment.figure);
        else app.reader.jump(comment.page,comment.ratio||0,comment.column||0);
      },"reading-note-link");
      open.append(el("b","",annotationPlace(comment)),el("span","",comment.note));
      row.append(check,open,edit);group.append(row);
    }
    group.append(actions);return group;
  }
  return {note,toggle,add,draw,annotate};
}
