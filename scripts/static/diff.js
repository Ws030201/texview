import {T} from "./language.js";
import {$,el,label,button,api,qs,fail,icon,date,base,store} from "./common.js";

export function sourceComparator(app,back,highlight,diagnostics){
  let current=0,relabel=()=>{};
  function draw(rows,split){
    const wrap=el("div","diff "+(split?"split":"unified"));
    const build=(ln,text,kind,other)=>{
      const side=el("div","line "+kind);
      side.append(el("span","line-no",ln||""));
      if(!split)side.append(el("span","line-no",other||""));
      if(text!==null)side.append(el("span","sigil",kind==="add"?"+":kind==="del"?"−":" "),highlight(text));
      return side;
    };
    let section=null;
    let insertions=0,deletions=0;
    for(const [l,x,r,y] of rows){
      const header=(y??x).match(/^\s*\\(?:chapter|(?:sub){0,2}section|part)\*?(?:\[[^\]]*\])?\{([^}]*)/);
      if(!section||header){
        section=el("details");section.open=true;
        const summary=el("summary");
        summary.append(icon("down"),el("span","",header?header[1]:T("文档起始")));
        if(!header)summary.lastElementChild.dataset.start="";
        section.append(summary);wrap.append(section);
      }
      const row=el("div","diff-row");
      if(x!==y){if(l)deletions++;if(r)insertions++;}
      if(split){
        row.append(build(l,x,x===null?"blank":x!==y?"del":""),build(r,y,y===null?"blank":x!==y?"add":""));
      }else{
        if(x===y)row.append(build(l,x,"",r));
        else{
          if(l)row.append(build(l,x,"del",null));
          if(r)row.append(build(null,y,"add",r));
        }
      }
      section.append(row);
    }
    if(!rows.length)wrap.append(el("p","hint",T("两个文件都为空。")));
    $("preview").replaceChildren(wrap);
    return {insertions,deletions};
  }
  function reviseButtons(buttons,spec){
    const enabled=app.caps.latexdiff&&spec.m&&spec.a.endsWith(".tex")&&spec.b.endsWith(".tex");
    const b=button(T("修订 PDF"),()=>diagnostics.run("/api/latexdiff",spec),"","build");
    b.disabled=!enabled;
    b.title=enabled?T("用 latexdiff 构建临时副本"):!app.caps.hasLatexdiff?T("未安装 latexdiff"):
      !app.caps.latexdiff?T("需要 --allow-latexdiff 和管理权限"):T("请选择主稿和两个 TeX 文件");
    buttons.append(b);
    if(!enabled)buttons.append(el("small","revision-note",b.title));
  }
  async function show(spec){
    const id=++current;
    try{
      const result=await api("/api/diff?"+qs(spec));
      if(id!==current||app.project!==spec.p)return;
      app.freeze();app.tools.compare.close();app.clearSearch();app.closeDrawer();
      $("modal").close();
      app.mode="diff";app.setReading(false);
      $("book").hidden=$("leftbook").hidden=$("sidebook").hidden=$("empty").hidden=true;
      const bar=$("modebar");bar.hidden=$("preview").hidden=false;
      const switchMode=button("",()=>{split=!split;store("split",split);render()});
      const name=el("b","",base(spec.a)+" ↔ "+base(spec.b));
      name.title=spec.left+" · "+spec.a+" ↔ "+spec.right+" · "+spec.b;
      const count=el("small","");
      let split=store("split")??innerWidth>=760;
      const render=()=>{
        const {insertions,deletions}=draw(result.rows,split);
        count.textContent="+"+insertions+"  −"+deletions;
        switchMode.textContent=split?T("统一"):T("并排");
      };
      const btns=el("div","revision-buttons");
      reviseButtons(btns,spec);
      bar.replaceChildren(icon("code"),name,count,switchMode,btns,
        label(button("",back,"square","close"),T("返回阅读")));
      relabel=()=>{
        switchMode.textContent=split?T("统一"):T("并排");
        btns.replaceChildren();reviseButtons(btns,spec);
        label(bar.lastElementChild,T("返回阅读"));
        const start=$("preview").querySelector("[data-start]");
        if(start)start.textContent=T("文档起始");
        if(!result.rows.length)$("preview").querySelector(".hint").textContent=T("两个文件都为空。");
      };
      render();
      $("preview").scrollTop=0;app.review.index();
    }catch(e){
      if($("modal").open && $("diff-error"))$("diff-error").textContent=e.message;
      else fail(e);
    }
  }
  function choose(versions,commits,defaults=[]){
    const hint=el("p","",T("选择两份工作区文本，或比较同一文件的源码快照和 Git 提交。路径相对于当前项目。"));
    const form=el("form");
    const files=el("datalist");files.id="paths";
    const d=app.data;
    const paths=[...(d.sources||[]),...(d.docs||[])].map(x=>x.path);
    paths.forEach(s=>files.append(new Option(s,s)));
    const history=versions.filter(v=>v.source);
    const controls=[];
    for(let i=0;i<2;i++){
      const block=el("div","version-select"),label=el("label","",i?T("右侧 · 新版本"):T("左侧 · 旧版本"));
      const select=el("select");
      select.append(new Option(T("当前工作区"),"work"));
      history.forEach(v=>select.append(new Option(T("快照 · ")+(v.label||date(v.t)),"snap:"+v.id)));
      commits.forEach(v=>select.append(new Option(v.id.slice(0,8)+" · "+v.title,"git:"+v.id)));
      if(defaults[i]&&[...select.options].some(option=>option.value===defaults[i]))select.value=defaults[i];
      else if(!i && select.options.length>1)select.selectedIndex=1;
      const path=el("input");
      path.setAttribute("list","paths");
      path.required=true;
      path.placeholder=T("相对路径");
      path.value=app.main||paths[i]||"";
      if(i && select.options.length===1 && paths.length>1)
        path.value=paths.find(x=>x!==controls[0].path.value)||path.value;
      label.append(select);block.append(label,path);form.append(block);
      controls.push({select,path});
    }
    const error=el("p","bad");error.id="diff-error";
    const submit=el("button","primary",T("查看源码差异"));
    form.append(files,error,submit);
    form.onsubmit=e=>{
      e.preventDefault();
      const [left,right]=controls;
      show({p:app.project,m:app.main,left:left.select.value,right:right.select.value,
            a:left.path.value,b:right.path.value});
    };
    app.modal(T("源码对比"),hint,form);
  }
  return {show,choose,relabel:()=>relabel(),cancel:()=>{current++;relabel=()=>{}}};
}
