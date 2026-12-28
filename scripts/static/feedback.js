import {T,labels,english} from "./language.js";
import {$,el,button,label,date,toast} from "./common.js";
import {editComment,annotationPlace,clean,selected,regionSource,topics} from "./annotations.js";
import {describeRegion,highlight,pageRegion} from "./marks.js";
import {savePair,revision} from "./records.js";

export const pageKey=row=>(row.a||0)+"/"+(row.b||0);
const words=labels({added:"新增",removed:"删除",same:"未变",changed:"修改"});
export function pageLabel(row){
  const pages=row.a&&row.b&&row.a!==row.b?row.a+" → "+row.b:row.b||row.a;
  return T("第 ")+pages+T(" 页");
}
export const changeLabel=row=>row.uncertain?T("需核对"):row.visual?T("图文"):words[row.kind];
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
function markdownNote(note){
  const parts=[literal(annotationPlace(note))];
  if(note.figure&&note.page)parts.push(T("第 ")+note.page+T(" 页"));
  if(note.path&&note.path!==note.figure)parts.push(literal(note.path));
  if(note.assetPage>1)parts.push(T("图文件页码 ")+note.assetPage);
  if(note.assetVersion)parts.push(T("图版本 ")+literal(note.assetVersion));
  if(note.region)parts.push((note.crop?T("页面区域"):regionSource(note))+" · "+
    describeRegion(pageRegion(note.region,note.crop))+T("（左上为原点）"));
  if(note.quote)parts.push(T("原文「")+literal(note.quote)+(english?"”":"」"));
  if(Object.hasOwn(topics,note.topic))parts.push(topics[note.topic]);
  if(note.urgent)parts.push(T("优先处理"));
  return "- [ ] "+parts.join(" · ")+" — "+String(note.note).split(/\r?\n/).map(line=>literal(line)
    .replace(/^([#>+\-]|\d+\.)/,"\\$1")).join("\n  ");
}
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
  const notes=annotations.filter(selected).sort((a,b)=>Number(!!b.urgent)-Number(!!a.urgent));
  if(notes.length)out.push("",T("### 文中意见"));
  for(const note of notes)out.push(markdownNote(note));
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
      const parent=$("modal")?.open?$("modalBody"):document.querySelector("dialog[open]")||document.body;
      parent.append(area);area.focus();area.select();
      try{if(!document.execCommand("copy"))throw new Error()}finally{area.remove()}
    }
    if(app.copied)app.copied(message);else toast(message);
  }catch{
    const area=el("textarea","export");
    area.readOnly=true;area.value=value;
    app.modal(T("请手动复制"),el("p","hint",T("浏览器未允许直接写入剪贴板。")),area);
    area.focus();area.select();
  }
}
export const diagnosticKey=d=>JSON.stringify([d.kind,d.file,d.line,clean(d.message)]);
// Rows are shared by the manuscript review drawer and the project image inspector.
export function noteRows({notes,id,refresh,edit,open,copyOne,filter}){
  const group=el("section","reading-notes");
  const heading=el("div","note-heading");
  const active=notes.filter(x=>!x.note.done).length;
  const title=el("strong","",T("文中意见 · ")+notes.length);
  const choices=el("select","note-filter");
  choices.setAttribute("aria-label",T("筛选意见"));
  const modes={all:T("全部"),pending:T("待处理"),figures:T("图表"),priority:T("优先处理"),done:T("已处理")};
  for(const [v,t] of Object.entries(modes))choices.append(new Option(t,v));
  choices.value=filter.value||"all";
  choices.onchange=()=>{filter.value=choices.value;render()};
  heading.append(title,choices);group.append(heading);
  const list=el("div","comment-items");
  const summary=el("small","note-summary",T("待处理")+" "+active+" · "+T("已处理")+" "+(notes.length-active));
  group.append(summary,list);
  function render(){
    list.replaceChildren();
    for(const {record,note,stale} of notes){
      if((choices.value==="pending"&&note.done)||(choices.value==="done"&&!note.done)||
         (choices.value==="figures"&&!note.figure)||(choices.value==="priority"&&(!note.urgent||note.done)))continue;
      const row=el("div","reading-note"+(note.done?" resolved":""));
      const check=el("input");check.type="checkbox";check.checked=!stale&&selected(note);check.disabled=!!(note.done||stale);
      label(check,T("加入清单 · ")+annotationPlace(note));
      check.onchange=()=>{note.checked=check.checked;savePair(id,record);refresh()};
      const where=button("",()=>open(record,note),"reading-note-link");
      const meta=[annotationPlace(note)];
      if(note.topic&&topics[note.topic])meta.push(topics[note.topic]);
      if(note.region)meta.push(describeRegion(note.region).split(" · ")[0]);
      const place=el("b","",meta.join(" · "));
      if(note.urgent&&!note.done)place.prepend(el("i","",T("优先")));
      where.title=[...meta,note.note].join(" · ");
      where.append(place,el("span","",note.note));
      if(stale)where.append(el("small","stale-note",T("图文件已更换，已从清单排除。")));
      const tools=el("div","reading-note-tools");
      tools.append(label(button("",()=>edit(record,note),"square","note"),T("编辑此条意见")),
        label(button("",()=>copyOne(record,note),"square","copy"),T("仅复制这条意见")));
      const done=button(note.done?T("重新打开"):T("标为已处理"),()=>{
        note.done=!note.done;savePair(id,record);refresh();
      },"resolve-note",note.done?"restore":"check");
      tools.append(done);
      row.append(check,where,tools);list.append(row);
    }
    if(!list.childElementCount)list.append(el("p","hint",T("此筛选下没有意见。")));
  }
  render();
  return group;
}
export const justOne=(record,note)=>({left:record.left,right:record.right,pages:{},diagnostics:[],
  annotations:[{...note,checked:true,done:false}]});

export function feedback(app,refresh){
  const filter={};
  const currentNotes=(data,right)=>annotationsFor(data,right).map(entry=>({
    ...entry,stale:!!(right.v===app.version&&entry.note.assetVersion&&!app.figures.matches(entry.note))
  }));
  const copy=(pair,annotations)=>copyText(app,markdown((app.data.name||app.project)+" / "+(app.main||app.pdf),pair,app.caps.source,annotations),T("已复制 Markdown 审阅清单"));
  function annotate(id,record,context,existing=null){
    const isCurrent=record.right?.v===app.version&&app.mode==="pdf"&&app.reader.file;
    const preview=context.preview||(isCurrent&&(context.figure?app.figures.previewFor(context):async signal=>{
      const {raster}=await import("./reader.js");
      if(signal.aborted)return;
      const pdfPage=await isCurrent.doc.getPage(context.page);
      const width=pdfPage.getViewport({scale:1}).width;
      if(signal.aborted)return;
      const node=await raster(pdfPage,1700/width,3600000,task=>{
        signal.addEventListener("abort",()=>task.cancel(),{once:true});
      });
      return {node};
    }));
    editComment({app,id,record,context,existing,preview,onChange:(saved,continuing)=>{
      refresh();
      if(continuing)return;
      if(!saved){toast(T("已移除意见"));return}
      const all=currentNotes(app.review.document().data||{pairs:{}},record.right).filter(x=>!x.stale).map(x=>x.note);
      toast(T("已保存 · ")+annotationPlace(saved),T("复制清单"),()=>copy(record,all));
    }});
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
    const notes=currentNotes(data,pair.right),valid=notes.filter(x=>!x.stale).map(x=>x.note);
    const count=Object.values(pair.pages).filter(v=>v.checked).length+(app.caps.source?pair.diagnostics.length:0)+
      valid.filter(selected).length;
    if(id!==filter.id||filter.v!==pair.right.v)Object.assign(filter,{id,v:pair.right.v,value:"all"});
    const countLabel=$("quickNote").querySelector("em");
    const viewNotes=label($("viewNotes"),T("查看所有意见")+" · "+notes.length);
    viewNotes.hidden=!notes.length;
    viewNotes.onclick=e=>{
      e.stopPropagation();app.openDrawer();app.showTab("history");
      document.querySelector(".reading-notes")?.scrollIntoView({block:"start"});
    };
    countLabel.textContent=notes.length;countLabel.hidden=!notes.length;
    const copyList=button(T("复制清单")+(count?" · "+count:""),()=>copy(pair,valid),"","copy");
    copyList.id="copyList";copyList.disabled=!count;
    copyList.title=T("将勾选的页面、意见及诊断复制为 Markdown");
    const log=button(T("本机记录"),()=>history(id,data,clear),"","history");
    actions.append(copyList,log);
    if(!notes.length)return actions;
    const group=noteRows({notes,id,refresh,filter,
      edit:(record,note)=>annotate(id,record,note,note),
      open:(record,note)=>{
        if(app.mode!=="pdf"||app.version!==record.right.v){annotate(id,record,note,note);return}
        app.closeDrawer();
        if(note.figure){app.figures.target(note.target||note.figure,note);return}
        const box=note.region,reader=app.reader;
        const y=box?Math.max(0,box.y-.15):note.ratio||0;
        reader.jump(note.page,y,box?+(box.x+box.w/2>=.5):note.column||0);
        const sheet=reader.sheets[note.page-1];
        if(box&&sheet){
          if(!reader.fitted())reader.node.scrollLeft=sheet.offsetLeft+(box.x+box.w/2)*sheet.offsetWidth-reader.node.clientWidth/2;
          highlight(sheet,box);
        }
      },
      copyOne:(record,note)=>copy(justOne(record,note))
    });
    group.insertBefore(actions,group.querySelector(".comment-items"));return group;
  }
  return {note,toggle,add,draw,annotate,currentNotes};
}
