"""Build an offline multi-version inspection desk, without changing approval state."""
import os
import json
from pathlib import Path
from urllib.parse import quote
from production import status
from direction import read_plan, review_level, settings, ASSETS
from project import load, digest, write, label
from quality import inspect


def center(p,a):
    c=a.chapter
    issues=status(p,c)
    if issues["damaged"]:
        raise ValueError("请先处理损坏的源文件或成品 "+str(issues["damaged"]))
    out=p.out/"校对"/(c+(("_"+label(a.run)) if a.run else "")+"_校对中心.html")
    rows=load(p.manifest(c))["pages"]
    plans=read_plan(p,c,len(rows))
    cfg=settings(p)
    pending={}
    if a.run:
        from batch import checkpoint,queue
        progress=queue(p,a)
        for group,ns in progress["groups"].items():
            pending.update({n:group for n in ns})
    def link(f):
        return quote(Path(os.path.relpath(f,out.parent)).as_posix())
    pages=[]
    for row in rows:
        n,h=row["number"],row["history"]
        last=h[-1] if h else {}
        d=dict(last.get("direction",{}))
        d.update(plans.get(n,{}))
        src=p.file(row["input"])
        versions={"原稿":link(src)}
        alerts=[]
        previous_flags=[]
        view=None
        old=h[-2] if len(h)>1 else None
        if old and old.get("archived"):
            f=p.file(old["archived"])
            if f.is_file() and digest(f)==old["sha256"]:
                versions["上版"]=link(f)
                if a.scan and d.get("regions") and not old.get("original"):
                    previous_flags=inspect(f,d,row["size"],cfg)["flags"]
            else:
                alerts.append("历史图缺失或有变动")
        if h:
            view=p.target(c,n)
            versions["成品"]=link(view)+"?v="+last["sha256"][:10]
        if pending.get(n)=="inspect":
            entry=load(checkpoint(p,c,n,a.run))
            view=p.file(entry["candidate"])
            versions["候选"]=link(view)
            d=load(p.job(c)/"生图任务"/("%04d.json"%n)).get("direction",d)
        if n in issues["review"]:
            alerts.append("配色或计划已改，待复核")
        qa=last.get("qa",{})
        regions=d.get("regions",[])
        if view and ("候选" in versions or (a.scan and not last.get("original"))):
            qa=inspect(view,d,row["size"],cfg)
        if qa.get("regions"):
            regions=qa["regions"]
        alerts.extend(qa.get("warnings",qa.get("flags",[])))
        if pending.get(n) in ("damaged","changed","review","stale"):
            alerts.append("批次需复核")
        pages.append(dict(n=n,v=versions,alerts=list(dict.fromkeys(alerts)),regions=regions,previous=previous_flags,
                          level="focus" if alerts else qa.get("level",review_level(d,cfg)),
                          size=row["size"],kept=last.get("original",False),
                          stage=pending.get(n,""),reason=last.get("reason",""),review=last.get("review",""),
                          tags=d.get("tags",[])))
    if not pages:
        raise ValueError("尚未分页")
    data=dict(title=load(p.book)["title"],chapter=c,pages=pages,run=a.run)
    encoded=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    write(out,(ASSETS/"center.html").read_text(encoding="utf8").replace("__DATA__",encoded))
    return dict(file=str(out),total=len(pages),flagged=[e["n"] for e in pages if e["alerts"]],
                focus=sum(e["level"]=="focus" for e in pages),regions=sum(len(e["regions"]) for e in pages),
                previous=[e["n"] for e in pages if e["previous"]])
