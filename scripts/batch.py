"""A named pass has one immutable starting point. Commit only after manual inspection."""
from pathlib import Path
from types import SimpleNamespace
from project import load,write,digest,inside,label
from production import packet,check_file,fingerprint,fresh
from pages import selection
from direction import read_plan


def folder(p,c,r):
    root=p.job(c)
    return inside(root,root/"制作批次"/label(r))


def draftfile(p,c,n):
    return p.job(c)/"生图任务"/("%04d.json"%n)


def checkpoint(p,c,n,r):
    return folder(p,c,r)/("%04d.json"%n)


def start(p,a):
    c=a.chapter
    dest=folder(p,c,a.run)
    mf=dest/"起点.json"
    if mf.exists():
        raise ValueError("批次已经存在，请用 queue 续做")
    m=load(p.manifest(c))
    wanted=selection(a.pages) if a.pages else set(range(1,len(m["pages"])+1))
    if max(wanted)>len(m["pages"]):
        raise ValueError("所选页超出范围")
    begin={}
    for n in sorted(wanted):
        row=m["pages"][n-1]
        h=row["history"]
        if h and (not a.revise or h[-1].get("original")):
            continue
        check_file(p,row)
        if h and digest(p.target(c,n))!=h[-1]["sha256"]:
            raise ValueError("成品被改动，第 %d 页"%n)
        begin[str(n)]={"version":len(h),"sha256":h[-1]["sha256"] if h else None}
    if not begin:
        raise ValueError("没有待处理的页。如需整卷重制，请加 --revise")
    write(mf,{"chapter":c,"run":a.run,"pages":begin})
    return dict(run=a.run,total=len(begin),folder=str(dest))


def state(p,c,n,r,start,row,book,size):
    h=row["history"]
    dst=p.target(c,n)
    if h and (not dst.is_file() or digest(dst)!=h[-1]["sha256"]):
        return "damaged"
    if not h and dst.exists():
        return "damaged"
    if len(h)!=start["version"]:
        if h and h[-1].get("run")==r and len(h)>start["version"]:
            return "approved" if fresh(p,c,book,h[-1],size) else "review"
        return "changed"
    if h and h[-1]["sha256"]!=start["sha256"]:
        return "changed"
    log=checkpoint(p,c,n,r)
    if not log.exists():
        return "pending"
    e=load(log)
    task=draftfile(p,c,n)
    if not task.is_file():
        return "stale"
    rec=load(task)
    if fingerprint(rec)!=e["task_hash"]:
        return "stale"
    if not fresh(p,c,book,rec,size):
        return "stale"
    for k in ("raw","candidate"):
        if k in e:
            path=p.file(e[k])
            if not path.is_file() or digest(path)!=e[k+"_hash"]:
                return "damaged"
    if e.get("candidate"):
        return "inspect"
    if e.get("raw"):
        return "compose"
    return "generate"


def queue(p,a):
    c,r=a.chapter,a.run
    begin=load(folder(p,c,r)/"起点.json")["pages"]
    manifest=load(p.manifest(c))
    rows=manifest["pages"]
    plans=read_plan(p,c,len(rows))
    wanted=selection(a.pages) if getattr(a,"pages",None) else set(map(int,begin))
    if wanted-set(map(int,begin)):
        raise ValueError("请只选批次内页码")
    groups={}
    book=load(p.book)
    for n in sorted(wanted):
        row=rows[n-1]
        try:
            check_file(p,row)
            key=state(p,c,n,r,begin[str(n)],row,book,len(rows))
        except (ValueError,FileNotFoundError):
            key="damaged"
        groups.setdefault(key,[]).append(n)
    return dict(run=r,total=len(wanted),approved=len(groups.get("approved",[])),groups=groups,
                unplanned=sorted(wanted-set(plans)))


def verify_start(p,c,n,r,row):
    start=load(folder(p,c,r)/"起点.json")["pages"].get(str(n))
    h=row["history"]
    if not start or len(h)!=start["version"] or (h and h[-1]["sha256"]!=start["sha256"]):
        raise ValueError("本页不在本批次内或成品已更新，请检查 queue")


def issue(p,a):
    c,n,r=a.chapter,a.number,a.run
    _,row=p.row(c,n)
    verify_start(p,c,n,r,row)
    task,record=packet(p,a,preview=True)
    record["run"]=r
    f=checkpoint(p,c,n,r)
    if f.exists():
        old=load(f)
        if old["task_hash"]==fingerprint(record) and not a.reset:
            write(draftfile(p,c,n),record)
            return task
        if not a.reset:
            raise ValueError("任务已变更。核对后用 --reset 建新记录，保留旧文件")
        archive(f,old)
    write(draftfile(p,c,n),record)
    write(f,dict(task_hash=fingerprint(record),packet=task))
    return task


def archive(f,e):
    from uuid import uuid4
    write(f.parent/"旧记录"/(f.stem+"-"+uuid4().hex+".json"),e)


def verify_task(p,c,n,r):
    mf,row=p.row(c,n)
    check_file(p,row)
    verify_start(p,c,n,r,row)
    f=checkpoint(p,c,n,r)
    e=load(f)
    rec=load(draftfile(p,c,n))
    if rec.get("run")!=r or fingerprint(rec)!=e["task_hash"] or not fresh(p,c,load(p.book),rec,len(mf["pages"])):
        raise ValueError("任务已变更，请核对 packet 和批次")
    return f,e,row


def receive(p,a):
    import shutil
    from PIL import Image
    c,n,r=a.chapter,a.number,a.run
    f,e,_=verify_task(p,c,n,r)
    path=Path(a.image).resolve(strict=True)
    with Image.open(path) as img:
        if a.direct and img.size!=tuple(p.row(c,n)[1]["size"]):
            raise ValueError("直接送审的色稿须与原稿同尺寸")
        img.verify()
    sha=digest(path)
    dst=inside(f.parent,f.parent/"色稿"/("%04d-%s%s"%(n,sha[:16],path.suffix.lower())))
    dst.parent.mkdir(parents=True,exist_ok=True)
    if "raw" in e and e["raw_hash"]!=sha:
        if not a.reset:
            raise ValueError("已有不同色稿。核对后用 --reset 另存并使旧候选失效")
        archive(f,e)
        for k in ("candidate","candidate_hash"):
            e.pop(k,None)
    if not dst.exists():
        with dst.open("xb") as out, path.open("rb") as src:
            shutil.copyfileobj(src,out)
    if digest(dst)!=sha:
        raise ValueError("色稿备份校验失败")
    e.update(raw=p.rel(dst),raw_hash=sha)
    if a.direct:
        e.update(candidate=p.rel(dst),candidate_hash=sha)
    write(f,e)
    return dict(raw=str(dst),sha256=sha)


def remember(p,c,n,r,candidate):
    f,e,_=verify_task(p,c,n,r)
    if e.get("candidate"):
        archive(f,e)
    e.update(candidate=p.rel(candidate),candidate_hash=digest(candidate))
    write(f,e)


def process(p,a):
    from compose import candidate
    from quality import assess
    progress=queue(p,a)
    result={}
    errors={}
    c=a.chapter
    for n in progress["groups"].get("compose",[]):
        try:
            f,e,row=verify_task(p,c,n,a.run)
            original=check_file(p,row)
            args=SimpleNamespace(chapter=c,number=n,image=p.file(e["raw"]),keep=None,protect=None,output=None)
            value=candidate(p,args,original)
            dest=Path(value["candidate"])
            value["qa"]=assess(p,c,n,original,dest,row)
            remember(p,c,n,a.run,dest)
            result[n]=value
        except (ValueError,RuntimeError,OSError) as exc:
            errors[n]=str(exc)
    return dict(candidates=result,errors=errors,skipped={k:v for k,v in progress["groups"].items() if k!="compose"})


def check_accept(p,a,record,file):
    r=record.get("run")
    if not r:
        return
    _,e,_=verify_task(p,a.chapter,a.number,r)
    if "candidate" not in e or digest(file)!=e["candidate_hash"] or p.file(e["candidate"])!=file:
        raise ValueError("本页需验收本批次候选。用 compose --run 或 retouch --run 登记")
    record["raw_hash"]=e.get("raw_hash")
    record["candidate"]=e["candidate"]
