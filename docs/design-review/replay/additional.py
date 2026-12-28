from check_browser import paged_pdf
from check_library import cli
import time, json
from pathlib import Path

def more_tests(b,root,first,second,url,m,shot,val,current,click,w,query,clean,go,set_select):
    # Filter specificity, keyboard focus stability, and actions common to a phone.
    set_select("#folderFilter","translate")
    query("不存在的文稿")
    w("document.querySelector('.noContent')")
    val("empty",current())
    shot("12-empty",".projectActions",".noContent")
    query("")
    set_select("#folderFilter","")
    w("document.querySelectorAll('.paperCard').length===3")
    sizes=[(1440,900),(1366,768),(1280,720),(1024,768),(844,390),(768,1024),(390,844),(375,667),(320,568)]
    measurements=[]
    for wide,high in sizes:
        b.size(wide,high)
        b.script("document.querySelector('main').scrollTop=0")
        d=b.script("""const rect=s=>document.querySelector(s).getBoundingClientRect(), last=rect('.categoryTabs a:last-child'),
          tabs=rect('.categoryTabs'), papers=rect('.paperCard'), btn=rect('.paperCard .openPaper');
          return {viewport:[innerWidth,innerHeight],tabSpan:Math.round(tabs.width),tabAll:document.querySelector('.categoryTabs').scrollWidth,
              lastTabRight:Math.round(last.right), hiddenPx:Math.max(0,Math.round(last.right-tabs.right)),firstTop:Math.round(papers.top), firstBottom:Math.round(papers.bottom),
              firstActionBottom:Math.round(btn.bottom),firstFigureTop:Math.round(rect('.figures').top),
              clickTargets:['.paperCard .openPaper','.paperActions .getPdf','.paperCard .selectBox','#quick'].map(s=>[s,Math.round(rect(s).width),Math.round(rect(s).height)])}""")
        measurements.append(d)
        if wide in (320,390,844,1024):
            shot("13-project-"+str(wide),".categoryTabs",".projectFilters",".paperCard .paperName")
    val("project_sizes",measurements)
    b.size(390,844)
    click(".openPair")
    w("g('parallel')?.open && !g('pairLock').disabled && document.querySelector('.readingPane.current canvas')")
    val("pair_on",b.script("return [g('pairLock').innerText,g('pairLock').getAttribute('aria-pressed'),g('pairSwitch').innerText,g('pairSwitch').lastChild.title]"))
    shot("14-sync-on","#pairSwitch","#pairLock")
    click("#pairLock")
    click("#pairSwitch .sideToggle:last-child")
    w("document.querySelectorAll('.readingPane')[1].classList.contains('current')")
    val("pair_off",b.script("return [g('pairLock').innerText,g('pairLock').getAttribute('aria-pressed'),g('pairSwitch').innerText]"))
    shot("15-sync-off","#pairSwitch","#pairLock")
    b.size(1366,768)
    click("#pairLock")
    w("!document.querySelector('.readingPane[inert]')")
    b.script("""const d=document.querySelector('.pairReader');d.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,deltaY:-120,cancelable:true,bubbles:true}));""")
    time.sleep(.35)
    val("pair_zoom",b.script("""return {toolbar:g('pairZoom').value,firstSheets:[...document.querySelectorAll('.pairReader')].map(n=>Math.round(n.firstChild.getBoundingClientRect().width))}"""))
    shot("16-zoom","#pairZoom",".sideBar")
    click("#pairClose")
    w("!g('parallel').open")
    # The back action is a browser history operation, not an Android gesture emulation.
    click(".categoryTabs [data-tab=figures]")
    w("document.querySelector('.figures canvas')&&!document.querySelector('.paperCard')")
    b.size(390,844)
    click(".figures .assetCard")
    w("g('assetPreview').open&&g('assetBody').querySelector('canvas')")
    shot("17-figure","#assetStrip","#assetHeading","#assetCaption")
    b.request("/back",{})
    time.sleep(.4)
    val("browser_back",b.script("""return {tab:document.querySelector('.categoryTabs [aria-current=page]')?.dataset.tab,
       preview:g('assetPreview')?.open, project:!g('projectSpace').hidden}"""))
    b.script("if(g('assetPreview')?.open)g('assetClose').click()")
    # Dense homepage with a deliberately long real-world pattern of titles.
    b.size(1366,768)
    go("")
    w("g('items')?.childElementCount===1&&!g('shelfPage').hidden")
    labels=["城市热环境 · 期刊返修与附录","低采样率条件下城市地表温度估计与跨季节迁移 · Revision 2",
      "Satellite Image Restoration under Low-Visibility Conditions — Supplementary Notes",
      "森林碳通量观测方法比较","多传感器联合建模及实验记录","野外样本站点与水汽反演","Ground Observations and Robustness Tests"]
    for k,title in enumerate(labels):
        sub=root.parent/("sample-%02d"%k)
        sub.mkdir()
        path=sub/"paper.pdf"
        path.write_bytes(paged_pdf(["Notes","Motivation","Methods","Scope"],"Notes"))
        cli("add",path,"--name",title)
    w("g('items').childElementCount===8")
    time.sleep(.7)
    clean()
    home_sizes=[]
    for wide,high in sizes:
        b.size(wide,high)
        b.script("document.querySelector('main').scrollTop=0")
        d=b.script("""const rect=s=>document.querySelector(s).getBoundingClientRect();
          const visible=[...document.querySelectorAll('.entry')].map(n=>n.getBoundingClientRect());
          return {viewport:[innerWidth,innerHeight],heroTop:Math.round(rect('#featured').top),heroHeight:Math.round(rect('#featured').height),
            firstTop:Math.round(visible[0].top),firstBottom:Math.round(visible[0].bottom),firstTitle:Math.round(rect('.entry .paperName').top),
            cardsVisible:visible.filter(r=>r.bottom<=innerHeight+.2&&r.top>=0).length, cardsPartial:visible.filter(r=>r.top<innerHeight).length,
            titlesVisible:[...document.querySelectorAll('.entry .paperName')].filter(n=>n.getBoundingClientRect().bottom<=innerHeight).length,
            filterWidth:Math.round(rect('#filter').width),titleTruncated:[...document.querySelectorAll('.entry .paperName')].filter(n=>n.scrollWidth>n.clientWidth+1).length}""")
        home_sizes.append(d)
        if wide in (1366,1280,844,390,320,375):
            shot("18-home-"+str(wide),"#featured",".entry .paperName","#heading")
    val("home_sizes",home_sizes)
    b.size(1366,768)
    b.script("document.querySelector('[data-view=list]').click()")
    w("g('shelf').dataset.view==='list'")
    b.script("g('filter').focus()")
    shot("19-list","#heading","#lookup")
    val("list_visible",b.script("return [...document.querySelectorAll('.entry')].filter(n=>n.getBoundingClientRect().bottom<=innerHeight).length"))
    b.script("document.querySelector('[data-view=grid]').click()")
    w("g('shelf').dataset.view==='grid'")
    click("#quick")
    w("g('jump').open")
    b.script("const f=g('jumpQuery');f.value='河流';f.dispatchEvent(new Event('input'))")
    shot("20-quick","#jumpQuery","#jumpResults")
    val("jump",b.script("return g('jumpResults').innerText"))
    click("#jumpClose")
    # A non-blocking background index refresh while a person is choosing a menu item.
    b.script("document.querySelector('main').scrollTop=0")
    click(".entry .more")
    w("!g('options').hidden")
    val("menu_before",b.script("return [g('options').hidden,document.activeElement.tagName,document.activeElement.textContent.slice(0,32)]"))
    shot("21-menu","#options")
    sub=root.parent/"newest"
    sub.mkdir()
    (sub/"latest.pdf").write_bytes(paged_pdf(["New version","Methods"]))
    cli("add",sub/"latest.pdf","--name","新加入的对照实验")
    w("g('items').childElementCount===9")
    val("menu_after",b.script("return [g('options').hidden,document.activeElement.tagName,g('toast').innerText]"))
    shot("22-refresh","#toast",".entry .more")
    clean()
    # Inspect actual text and background fill, including the light and dark themes.
    for theme in ("light","dark"):
        if b.script("return document.documentElement.dataset.theme")!=theme:click("#appearance")
        val(theme,b.script("""const n=g('filter'),p=getComputedStyle(n,'::placeholder'),l=getComputedStyle(g('lookup')),
            t=getComputedStyle(g('keyHint')),s=getComputedStyle(document.querySelector('.summaryLink'));
            return {placeholder:p.color,opacity:p.opacity,bg:l.backgroundColor,keyHint:t.color,keyBg:t.backgroundColor,smallText:s.fontSize,smallColor:s.color}"""))
    b.size(390,844)
    click("#quick")
    w("g('jump').open")
    shot("23-keyboard","#jumpQuery")
    val("external_requests",b.script("return performance.getEntriesByType('resource').filter(e=>!e.name.startsWith(location.origin+'/')&&!e.name.startsWith('blob:')).length"))
    m['runs'].append("viewport+refresh")
    from extended import extra_tests
    extra_tests(b,root,m,shot,val,click,w,query,clean)
