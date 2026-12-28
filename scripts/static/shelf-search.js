import {T} from "./language.js";
import {$,button,el,icon} from "./common.js";
import {matchesTerms,pageFor,paperPath,recent,updated} from "./shelf-state.js";

// Use the publication metadata already in memory. Opening the picker never scans a folder.
export function quickOpen(context){
  const dialog=$("jump"),field=$("jumpQuery"),list=$("jumpResults");
  let rows=[],index=0;
  function select(i,scroll=true){
    if(!rows.length){field.removeAttribute("aria-activedescendant");return}
    rows[index]?.setAttribute("aria-selected","false");
    index=(i+rows.length)%rows.length;
    const node=rows[index];
    node.setAttribute("aria-selected","true");
    field.setAttribute("aria-activedescendant",node.id);
    if(scroll)node.scrollIntoView({block:"nearest"});
  }
  function draw(){
    if(!dialog.open)return;
    const {projects,active,projectURL,actions,assets}=context();
    const q=field.value.trim(),recentIDs=recent();
    const last=rows[index]?.dataset.key;
    list.replaceChildren();rows=[];index=0;
    const frag=document.createDocumentFragment();
    function group(title,items,limit){
      if(!items.length)return;
      const heading=el("h2","",title);
      heading.setAttribute("role","presentation");frag.append(heading);
      for(const item of items.slice(0,limit)){
        const node=item.href?el("a"):button("");
        if(item.href)node.href=item.href;
        if(item.paper){node.target="_blank";node.rel="noopener"}
        node.className="jumpItem";
        const i=rows.length;
        node.tabIndex=-1;node.id="jump-"+i;node.dataset.key=item.key;
        node.setAttribute("role","option");node.setAttribute("aria-selected","false");
        node.addEventListener("pointermove",()=>select(i,false));
        node.onclick=()=>{
          dialog.close();
          if(item.run)item.run();
        };
        const text=el("span","jumpText");text.append(el("strong","",item.name));
        if(item.note)text.append(el("small","",item.note));
        const mark=el("span","jumpIcon");mark.append(icon(item.glyph));
        node.append(mark,text);
        if(item.hint)node.append(el("small","jumpHint",item.hint));
        node.append(icon(item.paper?"external":"right"));
        frag.append(node);rows.push(node);
      }
    }
    const candidates=projects.filter(g=>!g.archived||q||g.id===active);
    const papers=[],folders=[];
    const ranks=new Map(recentIDs.map((id,i)=>[id,i]));
    for(const g of candidates){
      if(matchesTerms(q,g.name))folders.push({key:"g"+g.id,name:g.name,note:g.archived?T("已归档"):null,
        hint:g.documents+T(" 篇"),glyph:"folder",href:projectURL(g),score:g.id===active?1:0});
      for(const doc of g.papers){
        if(!doc.pdf||!matchesTerms(q,doc.name,doc.prefix+doc.file,doc.prefix+doc.pdf,g.name))continue;
        const page=pageFor(doc),hint=doc.status==="stale"?T("待重新编译"):updated(doc)?T("有新版"):page?T("第 ")+page+T(" 页"):"PDF";
        papers.push({key:"p"+doc.id,name:doc.name,note:(g.archived?T("已归档 · "):"")+g.name+" / "+doc.prefix+doc.pdf,
          hint,glyph:"book",paper:true,href:paperPath(doc.id),score:(active===g.id?100:0)+(ranks.has(doc.id)?40-ranks.get(doc.id):0)});
      }
    }
    const rank=(a,b)=>b.score-a.score;
    const shortcuts=actions.filter(a=>matchesTerms(q,a.name)).map(a=>({...a,key:"a"+a.name}));
    const showProjects=()=>group(T("项目"),folders.sort(rank),q?20:4);
    const showPapers=()=>group(T("文稿"),papers.sort(rank),q?30:5);
    if(q&&folders.length){showProjects();showPapers()}else{showPapers();showProjects()}
    if(q&&assets)group(T("当前项目的图表与资料"),assets(q),20);
    group(T("快捷操作"),shortcuts,10);
    if(!rows.length)frag.append(el("p","jumpEmpty",T("没有匹配的内容，试试项目名或文件名。")));
    list.append(frag);
    select(Math.max(0,rows.findIndex(n=>n.dataset.key===last)));
    if(!index)list.scrollTop=0;
  }
  function open(){
    field.value="";rows=[];
    dialog.showModal();draw();
    field.focus();
  }
  $("quick").onclick=open;
  $("jumpClose").onclick=()=>dialog.close();
  field.oninput=()=>{rows=[];draw()};
  field.onkeydown=e=>{
    if(e.isComposing)return;
    if(e.key==="Enter"){e.preventDefault();rows[index]?.click()}
    if(e.key==="ArrowUp"||e.key==="ArrowDown"){e.preventDefault();select(index+(e.key==="ArrowDown"?1:-1))}
    if(e.key==="Escape"){e.preventDefault();dialog.close()}
  };
  dialog.addEventListener("click",e=>{
    const r=dialog.getBoundingClientRect();
    if(e.target===dialog&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))dialog.close();
  });
  dialog.addEventListener("close",()=>{list.replaceChildren();field.value="";rows=[]});
  return {open,refresh:draw};
}
