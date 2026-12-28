"""Original, synthetic demo papers. Called only by the explicit 'demo' command."""
from __future__ import annotations

import math
from pathlib import Path
import textwrap

GREEN = ".105 .32 .255"
GOLD = ".74 .44 .18"
INK = ".12 .19 .18"
MUTED = ".32 .395 .37"


def text(x,y,content,size=11,font="F",color=INK):
    escaped=content.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
    return f"BT {color} rg /{font} {size} Tf {x} {y} Td ({escaped}) Tj ET\n"


def line(x1,y1,x2,y2,color=GREEN,weight=1):
    return f"{color} RG {weight} w {x1} {y1} m {x2} {y2} l S\n"


def chart(x,y,w,h,series):
    art=f".961 .971 .950 rg {x} {y} {w} {h} re f\n"
    art+=text(x+17,y+h-21,["MEAN FLOW   /   L PER SECOND","STATION READINGS   /   INDEX","SAMPLE COUNTS   /   DAYS"][series],9,"H",MUTED)
    for i in range(5):
        base=y+29+(h-70)*i/4
        art+=line(x+39,base,x+w-20,base,".827 .862 .808",.55)
        art+=text(x+13,base-3,str(25*i),8,"H",MUTED)
    for i,name in enumerate(["JAN","MAR","MAY","JUL","SEP","NOV"]):
        art+=text(round(x+38+(w-55)*i/6),y+11,name,8,"H",MUTED)
    for n,color in enumerate((GOLD,GREEN)):
        points=[]
        for i in range(24):
            a=i/24
            value=.5+.2*math.sin(a*8+series+.5*n)+.10*(1 if n else -1)+.05*math.cos(i*1.3)
            px=round(x+40+(w-63)*i/23,1)
            py=round(y+29+(h-70)*value,1)
            if series:
                bar_width=max(1,round((w-64)/60))
                art+=f"{color} rg {px+n*bar_width} {y+29} {bar_width} {py-y-29:.1f} re f\n"
            else:
                points.append(f"{px} {py}")
        if points:
            art+=f"{color} RG 2.3 w 1 J 1 j "+points[0]+" m "+" l ".join(points[1:])+" l S\n"
            for p in points[::3]:
                px,py=map(float,p.split())
                art+=f"{color} rg {px-2:.1f} {py-2:.1f} 4 4 re f\n"
    return art


def document(pages,width=612,height=792):
    """Emit small, searchable PDF pages with correct byte offsets and standard fonts."""
    objects=["<< /Type /Catalog /Pages 2 0 R >>","",
             "<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>",
             "<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold >>",
             "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    refs=[]
    for page in pages:
        index=len(objects)+1
        refs.append(f"{index} 0 R")
        objects.extend([f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                        "/Resources << /Font << /F 3 0 R /B 4 0 R /H 5 0 R >> >> "
                        f"/Contents {index+1} 0 R >>",
                        f"<< /Length {len(page.encode('ascii'))} >>\nstream\n{page}endstream"])
    objects[1]="<< /Type /Pages /Kids ["+" ".join(refs)+f"] /Count {len(refs)} >>"
    out=bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets=["0000000000 65535 f "]
    for idx,obj in enumerate(objects,1):
        offsets.append(f"{len(out):010d} 00000 n ")
        out.extend(f"{idx} 0 obj\n{obj}\nendobj\n".encode("ascii"))
    trailer=f"xref\n0 {len(offsets)}\n"+"\n".join(offsets)
    trailer+=f"\ntrailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF\n"
    return bytes(out)+trailer.encode("ascii")


def article(title,count=3):
    paragraphs=[
        ("Seasonal flow patterns",
         "How do urban streams respond to a change in rainfall? We compare the same two sampling sites "
         "at fixed intervals. The upper station has a shorter summer plateau. Both series follow a similar "
         "annual cycle, with the largest difference in early spring."),
        ("Station coverage",
         "We aggregate observations across stations before comparing weeks. Site A and site B use the "
         "same time grid. A gap in one series changes the effective sample size, even when the other "
         "series has no missing days. The panel below makes this difference visible."),
        ("Sampling intervals",
         "The shape of a seasonal curve depends on how often readings are collected. A monthly median "
         "can hide a short rise in the river. We retain observation counts alongside the estimates so "
         "a reviewer can identify intervals where a single reading would dominate.")]
    pages=[]
    for page,(section,body) in enumerate(paragraphs[:count],1):
        content=text(59,741,"FIELD NOTES    /    DEMONSTRATION SERIES",9,"H",GREEN)
        content+=line(59,725,553,725,GREEN,1.5)
        content+=text(59,676,title,26,"B")
        content+=text(59,648,"Open Water Lab     /     Synthetic teaching example",11,"H",MUTED)
        content+=text(59,589,str(page)+"    "+section,18,"B",GREEN)
        for i,part in enumerate(textwrap.wrap(body,85)):
            content+=text(59,563-i*17,part,12)
        content+=chart(59,242,494,214,page-1)
        content+=text(59,220,f"Figure {page}.  {section} at the upstream (green) and downstream (ochre) sites.",10)
        content+=text(59,160,"Reading this example",13,"B")
        content+=text(59,137,"Compare the companion paper or open the figures view to inspect a chart in detail.",11)
        content+=text(59,119,"Every observation on this page is simulated. This is a layout sample, not a research result.",11)
        content+=line(59,77,553,77,".808 .845 .804",.7)
        content+=text(59,54,"TEXVIEW    /    SAMPLE MANUSCRIPT",8,"H",MUTED)
        content+=text(540,54,str(page),11,"H",GREEN)
        pages.append(content)
    return document(pages)


def populate(base: Path,library,options):
    folder=base/"River study"
    folder.mkdir()
    (folder/"figures").mkdir()
    captions=["Seasonal flow patterns","Station coverage","Sampling intervals"]
    parts=[]
    for n,caption in enumerate(captions):
        name=f"figures/chart-{n+1}.pdf"
        (folder/name).write_bytes(document([chart(0,0,494,214,n)],494,214))
        parts.append(r"\begin{figure}\includegraphics{"+name+r"}\caption{"+caption+r"}\end{figure}")
    (folder/"main.tex").write_text("\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\n"+
        "\n".join(parts)+r"\begin{table}\caption{Station summary}\end{table}"+"\n\\end{document}\n")
    (folder/"notes.md").write_text("# Review notes\n\nCheck the flow estimates on page 1.\n\n"
                                   "- Compare the sampling intervals\n- Inspect the second figure\n")
    (folder/"sites.csv").write_text("site,series,samples\nUpper,A,24\nLower,B,24\n")
    (folder/"methods.pdf").write_bytes(article("Methods and observations",2))
    (folder/"main.pdf").write_bytes(article("Seasonal flow in urban rivers"))
    library.register(options(["add",str(folder),"--main","main.tex","--name","Seasonal flow in urban rivers"]))
    library.register(options(["add",str(folder),"--project","--name","Urban rivers"]))
    for title,name in [("Sampling design","Station coverage"),("Field notebook","Sampling intervals")]:
        root=base/title
        root.mkdir()
        (root/"report.pdf").write_bytes(article(name,2))
        library.register(options(["add",str(root),"--pdf","report.pdf","--name",title]))
