/** Optional pure client-side checks. Run with node tools/check_ui.mjs. */
import assert from "node:assert/strict";
import {align,signature} from "../scripts/static/delta.js";
import {markdown,annotationsFor} from "../scripts/static/feedback.js";
import {keyOf,ref} from "../scripts/static/records.js";

const pages=values=>values.map(key=>({key,signature:signature(key)}));
function rows(left,right){
  const result=align(pages(left),pages(right));
  assert.deepEqual(result.map(x=>x.a).filter(Boolean),left.map((_,i)=>i+1));
  assert.deepEqual(result.map(x=>x.b).filter(Boolean),right.map((_,i)=>i+1));
  for(const row of result)if(row.kind==="same")assert.equal(left[row.a-1],right[row.b-1]);
  return result;
}
assert.deepEqual(rows(["a","b","c"],["a","x","b","c"]).map(r=>r.kind),["same","added","same","same"]);
assert.deepEqual(rows(["a","b","c"],["a","c"]).map(r=>r.kind),["same","removed","same"]);
assert.deepEqual(rows(["a","a","b"],["a","a","b"]).map(r=>r.kind),["same","same","same"]);
const a="A long and very detailed description of the initial trial settings and apparatus used.";
const b="Several observations from the second set of measurements suggest that this effect is small.";
const matched=rows([a,b],["New chapter",a+" Extra.",b+" One."]);
assert.deepEqual(matched.map(r=>r.kind),["added","changed","changed"]);
assert.equal(matched.filter(r=>r.kind==="changed").some(r=>r.uncertain),false);
assert.equal(rows(["a","b"],["c","d"])[0].uncertain,true);
function cases(n){
  if(!n)return [[]];
  const prior=cases(n-1);
  return [...prior,...prior.flatMap(list=>["a","b","c"].map(s=>[s,...list]))];
}
const inputs=cases(3);
for(const left of inputs)for(const right of inputs)rows(left,right);

const before={id:"vbefore",v:"1",t:123,file:{url:"/?token=private"}};
const after={id:"vafter",v:"2",t:321};
assert(!Object.hasOwn(ref(before),"file"));
assert.notEqual(keyOf(before,after),keyOf(after,before));
const notes={left:ref(before),right:ref(after),pages:{
  note:{a:4,b:5,kind:"changed",note:"确认文字。token=sampleSecret",checked:true},
  skip:{a:2,b:2,kind:"changed",note:"Shall be skipped",checked:false}},
  diagnostics:[{kind:"Error",file:"methods.tex",line:47,message:"Undefined control sequence. https://example.test/?ticket=private"}]};
const result=markdown("main.tex",notes);
for(const expected of ["main.tex","vbefore","vafter","4 → 5","确认文字","methods.tex:47","Error"])assert(result.includes(expected));
for(const forbidden of ["sampleSecret","Shall be skipped","private","https://"])assert(!result.includes(forbidden));
assert(!markdown("main.pdf",notes,false).includes("methods.tex"));
console.log("Client checks passed (alignment, insertions, repeated pages, private records, Markdown)");
import {normalize,searchPage} from "../scripts/static/text-search.js";
const hits=[];
searchPage([{str:"2 "},{str:"Methods",hasEOL:true},{str:"The experiments are "},{str:"ﬁnal."}],2,normalize("METHODS the"),hits);
assert.equal(hits[0].term,"Methods The");
assert.equal(hits[0].start,2);
assert.equal(hits[0].end,12);
const ligatures=[];
searchPage([{str:"ﬁnal 结果",hasEOL:true},{str:"与分析"}],3,normalize("final 结 果与"),ligatures);
assert.equal(ligatures[0].term,"ﬁnal 结果 与");
assert.equal(ligatures[0].end,8);
console.log("Search snippets, line wraps and glyph offsets passed");
import {inkBounds,combineBounds,defaultBounds,readingFrame,turnTarget,resolveDestination,internalRect,locationFromHash} from "../scripts/static/paper-layout.js";

const ink=new Uint8ClampedArray(100*120*4).fill(255);
assert.equal(inkBounds(ink,100,120),null);
for(let y=23;y<100;y++)for(let x=18;x<82;x++)ink[4*(y*100+x)]=0;
ink[(17*100+3)*4]=0;
const bounds=inkBounds(ink,100,120);
assert(Math.abs(bounds.left-.161)<1e-6&&Math.abs(bounds.right-.839)<1e-6);
assert.deepEqual(combineBounds([null,null]),defaultBounds);
assert.deepEqual(combineBounds([bounds,null,{left:.13,right:.95}]),{left:.13,right:.95});
assert.deepEqual(readingFrame(bounds,"width"),{left:0,right:1});
assert.deepEqual(readingFrame(bounds,"body"),bounds);
const L=readingFrame(bounds,"column"),R=readingFrame(bounds,"column",1);
assert(L.left===bounds.left&&R.right===bounds.right&&R.left===L.right);
assert.deepEqual(turnTarget(1,5,0,-1,true),{page:1,column:0});
assert.deepEqual(turnTarget(1,5,0,1,true),{page:1,column:1});
assert.deepEqual(turnTarget(1,5,1,1,true),{page:2,column:0});
assert.deepEqual(turnTarget(2,5,0,-1,true),{page:1,column:1});
assert.deepEqual(turnTarget(5,5,1,1,true),{page:5,column:1});
assert.deepEqual(turnTarget(1,5,1,1,false),{page:2,column:0});
const vp={width:600,height:800,convertToViewportPoint:(x,y)=>[x,800-y]};
const doc={numPages:3,getPage:()=>({getViewport:()=>vp}),getPageIndex:r=>r.num-1,
  getDestination:key=>key==="chart"?[{num:2},{name:"XYZ"},390,400,null]:null};
assert.deepEqual(await resolveDestination(doc,"chart"),{page:2,ratio:.425,column:1});
assert.deepEqual(await resolveDestination(doc,[0,{name:"FitH"},null]),{page:1,ratio:0,column:0});
assert.equal(await resolveDestination(doc,[17,{name:"XYZ"},null,42]),null);
assert.equal(await resolveDestination(doc,"missing"),null);
const local={subtype:"Link",rect:[530,110,500,90],dest:"chart"};
assert.deepEqual(internalRect(local,vp),{left:500/600,top:690/800,width:.05,height:.025});
for(const invalid of [{action:"Print"},{annotationFlags:32},{actions:{}},{noHTML:true},{url:"https://example.invalid/"},{unsafeUrl:"javascript:noop"},
    {rect:[-10,0,-1,10]},{rect:[NaN,0,5,6]},{subtype:"Widget"},{rect:[0,0,599,799]}])
  assert.equal(internalRect({...local,...invalid},vp),null);
assert.deepEqual(locationFromHash("#page=12&offset=111&column=right"),{
  page:12,ratio:.111,column:1,gallery:false,figure:"",find:""});
assert.equal(locationFromHash("#find=ice+age").find,"ice age");
assert.equal(locationFromHash("#figure=fig%3Asignal").figure,"fig:signal");
assert.equal(locationFromHash("#figures").gallery,true);
assert.equal(locationFromHash("#find=bad%00value").find,"");
assert.equal(locationFromHash("#page=99999999").page,null);
const comment={page:2,endPage:3,checked:true,note:"请缩短这段 **文字**",quote:"test & <abc>",edited:100};
const caption={figure:"fig:results",note:"请补图例。password=verySecret",checked:true,edited:98};
const records={pairs:{first:{right:after,annotations:[caption]},
  second:{right:{v:after.v},annotations:[comment,{checked:false,note:"Ignored",page:4}]},
  third:{right:before,annotations:[{note:"Wrong version"}]}}};
const comments=annotationsFor(records,after).map(x=>x.note);
assert.equal(comments.length,3);
assert.equal(comments[0],comment);
const message=markdown("paper.pdf",notes,false,comments);
for(const value of ["第 2–3 页","test & \\<abc\\>","\\*\\*文字\\*\\*","fig:results","请补图例","已隐藏"])
  assert(message.includes(value));
for(const value of ["Ignored","Wrong version","verySecret","methods.tex"])assert(!message.includes(value));
console.log("Reading layout, column turns, local PDF links, deep links and attributed notes passed");
import {mergeReviews} from "../scripts/static/records.js";
const initial={confirmed:null,marks:[1,2],pairs:{p:{left:null,right:after,
  annotations:[{uid:"first",note:"old"}],diagnostics:[],pages:{"1/1":{a:1,b:1}}}}};
const here=structuredClone(initial),other=structuredClone(initial);
here.marks=[2,3];other.marks=[1,2,4];
here.pairs.p.annotations.push({uid:"a",note:"focus"});
other.pairs.p.annotations.push({uid:"b",note:"clarity"});
other.pairs.p.annotations[0].note="revised";
other.pairs.p.diagnostics.push({kind:"Error",message:"x"});
here.pairs.p.pages["2/2"]={a:2,b:2};delete other.pairs.p.pages["1/1"];
other.confirmed=after;
const merged=mergeReviews(initial,here,other);
assert.deepEqual(merged.marks,[2,3,4]);
assert.deepEqual(merged.confirmed,after);
assert.deepEqual(merged.pairs.p.annotations.map(n=>n.note),["revised","clarity","focus"]);
assert.deepEqual(Object.keys(merged.pairs.p.pages),["2/2"]);
assert.equal(merged.pairs.p.diagnostics.length,1);
const cleared={confirmed:null,marks:[],pairs:{}};
const afterErase=mergeReviews(initial,here,cleared);
assert.deepEqual(afterErase.marks,[3]);
assert.deepEqual(afterErase.pairs.p.annotations.map(n=>n.note),["focus"]);
assert.deepEqual(Object.keys(afterErase.pairs.p.pages),["2/2"]);
assert.deepEqual(mergeReviews(initial,cleared,initial),cleared);
console.log("Concurrent tabs preserve independent edits and do not restore erased entries");
import {comparisonIds,readingLabel,updated,rememberPDF,pageFor,recentPaper,paperPath,matchesTerms,paperOptions,indexShelf} from "../scripts/static/shelf-state.js";
import {bundleParams} from "../scripts/static/shelf-downloads.js";
const publications = [
  {id:"a", status:"ready", name:"Draft", figures:2, updated:1, discovered:false, v:"v1"},
  {id:"b", status:"stale", name:"Other", figures:0, updated:3, discovered:true, v:"v2"},
];
const rawGroup = {id:"root", available:true, ids:["b","a"], documents:2, pdfs:2, figures:3};
const shelf = indexShelf({items:publications, projects:[rawGroup]}, new Intl.Collator("en"));
assert.deepEqual(shelf.items[0].papers, publications);
assert.equal(shelf.items[0].freeImages, 1);
assert.equal(shelf.items[0].status, "mixed");
assert.equal(shelf.documentsById.get("b"), publications[1]);
assert(!Object.hasOwn(rawGroup, "papers"));
assert.deepEqual(bundleParams(shelf.items, "figures"), {projects:"root",mode:"figures"});
assert.deepEqual(bundleParams(publications, "pdf"), {ids:"a,b",v:"v1,v2",mode:"pdf"});
console.log("Project grouping, figure ownership and version-pinned download parameters passed");
const storageMock=new Map();
globalThis.localStorage={getItem:key=>storageMock.get(key)??null,setItem:(key,value)=>storageMock.set(key,value)};
const english={id:"a",docId:"first",pdf:"paper.pdf",v:"v1"};
const translated={id:"b",docId:"second",pdf:"cn/paper.pdf",v:"v2"};
assert.equal(recentPaper([english,translated]),undefined);
assert.deepEqual(paperOptions([{id:"en",name:"main",prefix:"",pdf:"main.pdf"},
  {id:"cn",name:"main",prefix:"chinese/",pdf:"main.pdf"},{id:"appendix",name:"Supplement"}]).map(d=>d.title),
  ["main · main.pdf","main · chinese/main.pdf","Supplement"]);
assert.equal(updated(english),false);
rememberPDF("a","first","v1",20);
rememberPDF("b","second","v2",19);
assert.equal(recentPaper([english,translated]),translated);
assert.equal(recentPaper([english,{...translated,pdf:null}]),english);
assert.equal(updated(translated),false);
assert.equal(updated({...translated,v:"v3"}),true);
assert.equal(updated({...english,v:"",pdf:null}),false);
assert.equal(pageFor(english),0);
storageMock.set("texview.2.read:first",JSON.stringify({page:6}));
assert.equal(pageFor(english),6);
assert.equal(pageFor(translated),0);
assert.equal(readingLabel({...english,v:"v5",status:"stale"}),"查看现有 PDF");
assert.equal(readingLabel(english),"继续读第 6 页");
assert.equal(readingLabel(translated),"打开 PDF");
assert.equal(readingLabel({...translated,pdf:null}),"");
assert.deepEqual(comparisonIds(new Set(["b","a"]),[english]),["b","a"]);
assert.deepEqual(comparisonIds(new Set(),[english,translated]),["a","b"]);
assert.deepEqual(comparisonIds(new Set(["b"]),[english,translated]),[]);
assert.deepEqual(comparisonIds(new Set(["a","b","c"]),[english,translated]),[]);
assert.ok(matchesTerms("Ｍａｉｎ  修订","修订稿","path/Main.tex"));
assert.ok(!matchesTerms("main 图表","main.tex","修订稿"));
assert.equal(paperPath("doc-01"),"/?p=doc-01");
assert.equal(paperPath("p",{page:7,ratio:.4278,zoom:"column",column:1}),"/?p=p#page=7&offset=428&column=right");
assert.equal(paperPath("p",{page:3,ratio:-.3,token:"hidden"}),"/?p=p#page=3");
assert.ok(!JSON.stringify([...storageMock.values()]).includes("paper.pdf"));
console.log("Per-document resume, local update flags, search and safe page links passed");
import {region,describeRegion,pageRegion,cropBounds} from "../scripts/static/marks.js";
import {figureContext,selected} from "../scripts/static/annotations.js";
import {justOne} from "../scripts/static/feedback.js";
const box=region(.6,.8,.3,.1);
assert.deepEqual(box,{x:.3,y:.1,w:.3,h:.7});
assert.deepEqual(region(-1,-1,2,3),{x:0,y:0,w:1,h:1});
assert.equal(region(NaN,1),null);
assert.equal(region(0,Infinity),null);
assert.deepEqual(region(.2,.9),{x:.2,y:.9,w:0,h:0});
assert.equal(describeRegion(region(.1,.2)),"左上 · x 10%, y 20%");
assert.deepEqual(pageRegion(box,{x:.1,y:.2,w:.5,h:.4}),{x:.25,y:.24,w:.15,h:.28});
for(const mark of [box,region(0,0),region(1,1),region(1,0),region(0,0,1,1)]){
  const crop=cropBounds(mark);
  assert(crop.x>=0&&crop.y>=0&&crop.x+crop.w<=1.0001&&crop.y+crop.h<=1.0001);
  assert(crop.w>0&&crop.h>0&&crop.x<=mark.x&&crop.y<=mark.y);
}
const sourceFigure=figureContext({kind:"pdf",label:"fig:flow",id:"v1",path:"plots/a.pdf",page:3,v:"rev-a"});
assert(!sourceFigure.page);
assert.equal(sourceFigure.assetPage,3);
assert.equal(figureContext({label:"figure",path:"../outside.png"}).path,"");
assert.equal(figureContext({label:"figure",path:"/outside/a.png"}).path,"");
const urgent={...sourceFigure,region:box,note:"Add units\nKeep labels short",checked:true,urgent:true,topic:"labels"};
const done={...comment,done:true,note:"Finished request"};
assert(!selected(done));
const handoff=markdown("example.pdf",notes,false,[comment,done,urgent]);
for(const key of ["fig:flow","plots/a.pdf","rev-a","图文件页码 3","优先处理","x 30%–60%, y 10%–80%","左上为原点","Add units\n  Keep labels short"])
  assert(handoff.includes(key),key);
assert(handoff.indexOf("fig:flow")<handoff.indexOf("请缩短"));
assert(!handoff.includes("Finished request"));
assert(!handoff.includes("data:image"));
const single=markdown("example.pdf",justOne(notes,done));
assert(single.includes("Finished request")&&!single.includes("methods.tex")&&!single.includes("确认文字"));
const excerpt=markdown("table.pdf",notes,false,[{...urgent,excerpt:true,crop:{x:.1,y:.2,w:.5,h:.4},page:2}]);
assert(excerpt.includes("第 2 页")&&excerpt.includes("页面区域")&&excerpt.includes("x 25%–40%, y 24%–52%"));
console.log("Page and image markers, excerpt coordinates, priority, resolution, individual handoff and privacy passed");
