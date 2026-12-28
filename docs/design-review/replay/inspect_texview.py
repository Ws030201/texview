"""Exploratory UX measurements. Run from a texview source tree with its browser test tools."""
import argparse,os,sys,shutil,tempfile,json,time,zipfile,threading
from urllib.parse import urlencode, urlsplit, parse_qs
from pathlib import Path

ROOT=Path.cwd()
sys.path.insert(0,str(ROOT/"tools"))
from check_browser import tv, Firefox, example_paper, paged_pdf, until
from check_library import cli

def save(d):
    (out/"findings.json").write_text(json.dumps(d,ensure_ascii=False,indent=2))

def fixture(root):
    example_paper(root)
    (root/"assets/means.pdf").unlink()
    now=time.time()
    os.utime(root/"build/experiment.pdf",(now-90,now-90))
    os.utime(root/"paper.tex",(now-45,now-45))
    return cli("add",root,"--main","paper.tex","--pdf","build/experiment.pdf","--name","河流监测 · 英文主稿")

def exercise(b,app,http,tmp):
    url=f"http://127.0.0.1:{http.server_port}/"
    m={"runs":[],"regions":{}}
    def val(key,value):
        m[key]=value;save(m);print(key,str(value)[:250],flush=True)
    def shot(name,*selectors):
        b.shot(name)
        m["regions"][name]=b.script("""const box=r=>[r.x,r.y,r.width,r.height].map(Math.round);
            return {size:[innerWidth,innerHeight],targets:arguments[0].map(s=>{
                const n=document.querySelector(s);return n?box(n.getBoundingClientRect()):null})}""",list(selectors))
        save(m)
    def go(page):
        b.request("/url",{"url":url+page.lstrip("/")})
    def query(text):
        b.script("const f=g('filter');f.value=arguments[0];f.dispatchEvent(new Event('input',{bubbles:true}))",text)
    def click(selector):
        target=b.request("/element",{"using":"css selector","value":selector})
        b.request("/element/"+next(iter(target.values()))+"/click",{})
    def set_select(selector,value):
        b.script("const s=document.querySelector(arguments[0]);s.value=arguments[1];s.dispatchEvent(new Event('change',{bubbles:true}))",selector,value)
    def clean():
        b.script("g('toast').hidden=true;document.activeElement?.blur()")
    def w(expr,t=20):
        b.wait(expr,t)
    def current():
        return b.script("""const q=s=>document.querySelector(s);return {
          visible:[...document.querySelectorAll('.paperCard .paperName')].map(n=>n.textContent),
          read:q('.readProject')?.title,read_label:q('.readProject')?.textContent,bundle:q('.projectActions button:last-child')?.textContent,
          status:q('.projectSummary')?.innerText,selected:g('batch').hidden?0:g('selected').innerText}""")
    root=tmp/"river"
    first=fixture(root)
    b.size(1366,768)
    go("?"+urlencode(dict(ticket=app.auth.ticket())))
    w("g('items')?.querySelector('.entry .loaded')&&g('featured').querySelector('img')")
    if b.script("return document.documentElement.dataset.theme==='dark'"):b.script("g('appearance').click()")
    w("g('items')?.querySelector('.state.stale')")
    val("stale",b.script("return [g('featured').innerText,g('items').querySelector('.state').innerText]"))
    shot("01-stale",".spotActions .read",".entry .state")
    (root/"translate").mkdir()
    (root/"lab").mkdir()
    (root/"lab/run.csv").write_text("method,precision,interval\nOne,.971,0.08\nTwo,.964,0.074")
    (root/"lab/review.md").write_text("# 复核说明\n\n核对摘要、图 1 和附录第 2 页。")
    shutil.copy2(root/"assets/means.png",root/"lab/mean.png")
    (root/"lab/extra.pdf").write_bytes(paged_pdf(["Supplement","Field log"]))
    (root/"translate/translation.pdf").write_bytes(paged_pdf(["Translation","Plots","Review","Conclusion"],"Plots"))
    os.utime(root/"translate/translation.pdf",(time.time()-220,)*2)
    second=cli("add",root,"--pdf","translate/translation.pdf","--name","河流监测 · 中文译稿")
    grant=cli("add",root,"--project","--name","城市河流水质遥感监测与变化分析")
    assert first["project_id"]==second["project_id"]==grant["project_id"]
    w("g('items').textContent.includes('3 篇文稿')")
    click(".entry .paperName")
    w("document.querySelectorAll('.paperCard').length===3 && document.querySelector('.papers img')&&g('paperFilter')")
    clean()
    val("initial",current())
    shot("02-overview",".projectActions",".projectFilters",".paperCard .openPaper")
    query("中文译稿")
    w("document.querySelectorAll('.paperCard').length===1")
    val("query",current())
    shot("03-search","#lookup",".readProject",".paperCard .paperName")
    home=b.request("/window")
    old=set(b.request("/window/handles"))
    click(".projectActions .readProject")
    opened=next(iter(until(lambda:set(b.request("/window/handles"))-old)))
    b.request("/window",{"handle":opened})
    w("g('book')?.querySelector('canvas')")
    val("opened",b.script("return [g('mainName').innerText, g('total').textContent, g('fresh').textContent]"))
    shot("04-opened","#docIdentity","#fresh")
    b.request("/window",method="DELETE")
    b.request("/window",{"handle":home})
    w("g('filter')?.value==='中文译稿'")
    query("")
    set_select("#folderFilter","translate")
    w("document.querySelectorAll('.paperCard').length===1")
    val("folder",current())
    b.script("""Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async v=>window.shared=v}});
        document.querySelector('.copyProject').click()""")
    w("window.shared")
    link=b.script("return new URL(window.shared).hash")
    val("share_keys",list(parse_qs(link[1:])))
    clean()
    shot("05-folder","#folderFilter",".readProject",".copyProject")
    set_select("#folderFilter","")
    set_select("#paperFilter",second["id"])
    w("location.hash.includes('paper=')&&document.querySelectorAll('.paperCard').length===1")
    clean()
    val("single",current())
    shot("06-package","#paperFilter",".projectActions button:last-child",".paperCard .paperName")
    click(".projectActions button:last-child")
    package=until(lambda:next((f for f in b.download_dir.glob("*.zip") if zipfile.is_zipfile(f)),None))
    with zipfile.ZipFile(package) as z:
        val("zip",dict(name=package.name,files=z.namelist(),test=z.testzip()))
    w("!g('toast').hidden")
    shot("07-downloaded","#toast")
    clean()
    set_select("#paperFilter","")
    w("!location.hash.includes('paper=')&&document.querySelectorAll('.paperCard').length===3")
    click(".paperCard .selectBox input")
    val("selection_before",current())
    shot("08-select","#batch",".paperCard .selectBox")
    query("中文译稿")
    val("selection_filtered",current())
    shot("09-lost","#lookup",".paperCard .selectBox")
    click(".paperCard .selectBox input")
    val("selection_after",current())
    shot("10-reselect","#batch","#lookup")
    query("")
    click(".paperCard .selectBox input")
    query("河流")
    val("selection_still_visible",current())
    query("")
    set_select("#folderFilter","translate")
    go(link)
    b.request("/refresh",{})
    w("document.querySelectorAll('.paperCard').length===3")
    val("shared_reopened",current())
    shot("11-shared","#folderFilter",".papers .blockTitle")
    m["runs"].append("scope")
    save(m)
    more_tests(b,root,first,second,url,m,shot,val,current,click,w,query,clean,go,set_select)
def main():
    with tempfile.TemporaryDirectory(prefix="texview-ux-fixtures-") as directory:
        tmp=Path(directory)
        os.environ["TEXVIEW_HOME"]=str(tmp/"state")
        app=tv.App(tv.options(["library","--port","0","--organize"]))
        with tv.Server(("127.0.0.1",0),tv.H) as http:
            http.app=app
            thread=threading.Thread(target=http.serve_forever,daemon=True)
            thread.start()
            app.start()
            try:
                browser=Firefox(tmp,out)
                browser.download_dir=tmp/"downloads"
                browser.download_dir.mkdir()
                with browser.running() as b:
                    exercise(b,app,http,tmp)
            finally:
                app.close()
                http.shutdown()
                thread.join(4)

if __name__=="__main__":
    cli_parser=argparse.ArgumentParser(description=__doc__)
    cli_parser.add_argument("--out",type=Path,required=True)
    args=cli_parser.parse_args()
    out=args.out.absolute()
    out.mkdir(exist_ok=True,parents=True)
    from additional import more_tests
    main()
