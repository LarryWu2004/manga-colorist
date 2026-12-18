"""Resolve shot-specific art direction before building an image edit."""
import copy
import re
from pathlib import Path
import shutil
from pages import selection
from project import load, write, digest, inside, label

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FIELDS = {"cast", "scene", "states", "features", "regions", "shots", "episode", "tags",
          "notes", "level", "sample", "lighting", "anchor", "exclude", "allow_blue"}
KINDS = {"skin", "background", "paper", "special", "normal", "object", "detail"}


def preferences(cfg=None):
    values=load(ASSETS / "preferences.json")
    for key,value in (cfg or {}).get("preferences",{}).items():
        if key not in values:
            raise ValueError("未识别的作品偏好 "+key)
        if isinstance(values[key],dict):
            values[key].update(value)
        else:
            values[key]=value
    return values


def settings(p):
    path = p.refs / "作品设定.json"
    return load(path) if path.is_file() else {}


def planfile(p, c):
    return p.job(c) / "分场计划.json"


def read_plan(p, c, size):
    path = planfile(p, c)
    plan = load(path) if path.is_file() else {}
    if set(plan) - {"segments", "pages"}:
        raise ValueError("分场计划只包含 segments 与 pages")
    result = {}
    for part in plan.get("segments", []):
        base = dict(part)
        spec = base.pop("pages")
        for n in selection(spec):
            if n > size or n in result:
                raise ValueError("场次重叠或越界，第 %d 页。单页例外写入 pages" % n)
            result[n] = base
    for key, page in plan.get("pages", {}).items():
        n = int(key)
        if not 1 <= n <= size or str(n) != key:
            raise ValueError("无效的分页编号 " + key)
        result[n] = dict(result.get(n, {}), **page)
    for n, entry in result.items():
        unknown = set(entry) - FIELDS
        if unknown:
            raise ValueError("第 %d 页未识别字段 %s" % (n, sorted(unknown)))
        for key in ("cast", "scene", "features", "shots", "exclude", "tags"):
            v = entry.get(key, [])
            if not isinstance(v, list) or not all(isinstance(i, str) for i in v):
                raise ValueError("%s 必须是字符串数组" % key)
        if entry.get("level","auto") not in ("auto","normal","focus"):
            raise ValueError("level 可用 auto、normal、focus")
        for z in entry.get("regions", []):
            if z.get("kind") not in KINDS or not z.get("name"):
                raise ValueError("第 %d 页的区域需要 kind 和 name" % n)
            x,y,w,h = z["box"]
            if not (0 <= x < x+w <= 100.001 and 0 <= y < y+h <= 100.001):
                raise ValueError("区域按左、上、宽、高的百分数标记，第 %d 页" % n)
            if z.get("color") and not re.fullmatch(r"#[0-9a-fA-F]{6}", z["color"]):
                raise ValueError("区域校色用 #RRGGBB")
    return result


def review_level(d,cfg=None):
    tags = set(d.get("tags", []))
    if d.get("regions") or d.get("features") or d.get("level")=="focus":
        return "focus"
    if tags.intersection(preferences(cfg)["qa"]["focus_tags"]):
        return "focus"
    return "normal"


def new_plan(p, c):
    m = load(p.manifest(c))
    f, g = planfile(p,c), p.refs/"作品设定.json"
    if not f.exists():
        write(f, {"segments":[],"pages":{}})
    if not g.exists():
        write(g, {"states":{}, "features":{}, "shots":{}, "exclude":[]})
    return dict(plan=str(f), settings=str(g), total=len(m["pages"]))


def page_plan(p, c, n, size):
    return read_plan(p,c,size).get(n,{})


def context(p, a, size):
    d = copy.deepcopy(page_plan(p,a.chapter,a.number,size))
    for k in ("cast", "scene", "anchor", "sample", "lighting"):
        if getattr(a,k,None) is not None:
            d[k] = getattr(a,k)
    d["notes"] = " ".join(filter(None,(d.get("notes"),a.notes))).strip()
    return d


def directives(cfg, d):
    states = {}
    for name,key in d.get("states",{}).items():
        info = cfg.get("states",{}).get(key)
        if not info or info.get("actor") != name:
            raise ValueError("未登记对应角色状态 %s / %s" % (name,key))
        states[name] = info
    features = {}
    for k in d.get("features",[]):
        info = cfg.get("features",{}).get(k)
        if not info or not info.get("when") or not info.get("paint"):
            raise ValueError("请补齐作品设定的出现条件及分色 " + k)
        features[k] = info
    return dict(states=states,features=features)


def apply_states(data, d, cfg):
    rules = directives(cfg,d)
    data = copy.deepcopy(data)
    actors = {}
    for key,info in data["roles"].items():
        name = key.split("@")[0]
        if name in actors:
            raise ValueError("同一角色出现冲突造型，请选本场造型，回忆格在分格说明中另记 " + name)
        actors[name] = info
    lines = []
    for name, state in rules["states"].items():
        if name not in actors:
            raise ValueError("状态缺少本页角色 " + name)
        info = actors[name]
        look = info["look"]
        colors = look["colors"]
        for field in state.get("omit",[]):
            colors.pop(field,None)
        for field,val in state.get("colors",{}).items():
            if not re.search(r"#[0-9A-Fa-f]{6}",val):
                raise ValueError("状态色缺少色值 " + name + field)
            colors[field] = val
        if "identity" in state:
            info["identity"] = state["identity"]
        if "refs" in state:
            look["refs"] = state["refs"]
        look["note"] = state.get("note","")
        look["basis"] = state.get("basis","推定")
        lines.append(name+" 当前状态 "+d["states"][name]+"。服装与状态按本场，忽略其他造型。")
    for name,rule in rules["features"].items():
        lines.append(name+"　仅当"+rule["when"]+"。"+rule["paint"])
    for z in d.get("regions",[]):
        pos = "、".join("%g"%x for x in z["box"])
        lines.append("原稿左上起，左、上、宽、高百分数 "+pos+"　"+z["name"]+" "+z.get("color","")+" "+z.get("note",""))
    if d.get("regions"):
        lines.append("坐标仅供定位，逐轮廓分色，不画方框、注释或标记。")
    return data, rules, lines


# Conservative language check. Structured states take precedence over base looks.
FAMILIES = {"卡其":"暖","米黄":"暖","米白":"白","浅杏":"暖","茶褐":"暖","茶棕":"暖",
            "金黄":"暖","深棕":"暖","藏蓝":"蓝","蓝黑":"蓝","深灰":"灰","砖红":"红",
            "银白":"白","蜜金":"暖","绯红":"红","棕":"暖","褐":"暖","金":"暖",
            "黄":"暖","橙":"暖","蓝":"蓝","红":"红","灰":"灰","黑":"黑","白":"白","绿":"绿","紫":"紫"}
TERMS = ("衬衫","上衣","外套","衣服","头发","发色","短发","长发","裤子","裙子")
PART = {"上衣":("上衣","衬衫","衣服","衣"), "头发":("头发","发色","短发","长发","发"),
        "裤子":("裤子","裤"),"裙子":("裙子","裙"),"外套":("外套","外衣")}


def color_conflicts(book, data, notes):
    errors = []
    for key,item in data["roles"].items():
        name = key.split("@")[0]
        names = [name]+[s for s in book["roles"][name].get("aliases",[]) if len(s)>=2]
        if len(name)>=4:
            names.append(name[-2:])
        colors = item["look"]["colors"]
        for phrase in re.split(r"[，。；、\n,;]",notes):
            if not any(s in phrase for s in names) or re.search(r"不要|避免|禁止|并非|不穿|回忆格",phrase):
                continue
            for term in TERMS:
                if term not in phrase:
                    continue
                group = next(v for v in PART.values() if term in v)
                value = next((colors[k] for k in [term]+list(group) if k in colors),None)
                if not value:
                    continue
                a,b = phrase.split(term,1)
                shade = next((k for k in FAMILIES if re.search(re.escape(k)+r"色?(?:的)?$",a)
                              or re.match(r"^(?:为|是|用|改成|穿|[：: ]){0,3}[浅深暗]?" +re.escape(k),b)),None)
                base = next((v for k,v in FAMILIES.items() if k in value),None)
                exact = re.match(r"[\s为是用：:]*#([A-Fa-f0-9]{6})",b)
                if (exact and exact[0][-6:].lower() not in value.lower()) or (
                        shade and base and FAMILIES[shade]!=base and shade not in value):
                    errors.append("%s %s 登记为 %s，页注为「%s」"%(name,term,value,phrase))
    return list(dict.fromkeys(errors))


def sample_root(p):
    return inside(p.refs,p.refs/"分色样本")


def sample_index(p):
    f=sample_root(p)/"index.json"
    return load(f) if f.exists() else {}


def register_sample(p,a):
    from production import fresh
    name=label(a.key)
    if name in ("auto","none"):
        raise ValueError("auto 和 none 是保留名称")
    m,row=p.row(a.chapter,a.number)
    h=row["history"]
    book=load(p.book)
    if not h or not fresh(p,a.chapter,book,h[-1],len(m["pages"])):
        raise ValueError("请先验收或复核样本页")
    if not a.scope.strip():
        raise ValueError("请说明这张样本可借鉴的分色细节")
    src=p.target(a.chapter,a.number)
    sha=digest(src)
    if sha!=h[-1]["sha256"]:
        raise ValueError("样本页与验收记录不符")
    idx=sample_index(p)
    root=sample_root(p)
    root.mkdir(parents=True,exist_ok=True)
    dst=inside(root,root/(sha+".png"))
    info=dict(file=dst.name,sha256=sha,tags=a.tags,scope=a.scope,
              source=book["title"]+" "+a.chapter+" 第%d页"%a.number,
              title=book["title"],chapter=a.chapter,number=a.number)
    if name in idx and idx[name]!=info:
        raise ValueError("样本编号已用，请另取名")
    if not dst.exists():
        with src.open("rb") as inp,dst.open("xb") as out:
            shutil.copyfileobj(inp,out)
    if digest(dst)!=sha:
        raise ValueError("样本备份不一致")
    idx[name]=info
    write(root/"index.json",idx)
    return {name:info}


def choose_sample(p,d,cel,cfg):
    prefs = preferences(cfg)
    key = str(d.get("sample",prefs["sample"]))
    if key=="none" or (not cel and key=="auto"):
        return None
    library = sample_index(p)
    title=load(p.book)["title"]
    library={k:v for k,v in library.items() if v.get("title")==title}
    if key=="auto":
        if not library:
            return None
        words = d.get("tags",[])+d.get("scene",[])+d.get("features",[])
        def rank(k):
            tags=library[k]["tags"]
            return sum(3 for t in tags if t in words)+sum(1 for t in tags if t in d.get("notes",""))
        key=max(library,key=rank)
        if not rank(key):
            return None
    if key not in library:
        raise ValueError("未登记的样张 "+key)
    item=library[key]
    f=inside(sample_root(p),sample_root(p)/item["file"])
    if not f.is_file() or digest(f)!=item["sha256"]:
        raise ValueError("样张缺失或文件已变化 "+key)
    return dict(id=key, path=str(f), **item)


def select_refs(cfg, d, data, catalog, base, explicit, chapter):
    if explicit is not None:
        return list(dict.fromkeys(explicit))
    names={s.split("@")[0] for s in data["roles"]}
    tags=set(d.get("tags",[])+d.get("features",[])+d.get("scene",[]))
    special=bool(d.get("features") or any(z["kind"]=="special" for z in d.get("regions",[])))
    active={z["actor"] for z in d.get("regions",[]) if z.get("kind")=="special" and z.get("actor")}
    avoid=set(cfg.get("exclude",[])+d.get("exclude",[]))
    priority=list(dict.fromkeys(d.get("shots",[])))
    if avoid.intersection(priority):
        raise ValueError("手选镜头同时被排除 "+str(avoid.intersection(priority)))
    for rid in priority:
        if not catalog.get(rid,{}).get("file"):
            raise ValueError("镜头缺少登记的本地图片 "+rid)
    ranked=[]
    for rid in dict.fromkeys(base+list(cfg.get("shots",{}))):
        if rid in avoid or rid in priority:
            continue
        if rid not in catalog:
            raise ValueError("参考编号未登记 "+rid)
        r=catalog[rid]
        shot=cfg.get("shots",{}).get(rid,{})
        if not r.get("file") or (r["basis"]!="用户指定" and re.search(r"彩封|封面|书衣",r["source"]+r["note"])):
            continue
        if chapter in shot.get("exclude_chapters",[]) or (shot.get("feature") and shot["feature"] not in d.get("features",[])):
            continue
        if (shot.get("special") or shot.get("feature")) and (not special or (active and r["kind"]=="角色" and r["name"] not in active)):
            continue
        if shot.get("episode") and d.get("episode") and shot["episode"]!=d["episode"]:
            continue
        if r["kind"]=="角色" and r["name"] not in names:
            continue
        if shot.get("states") and not set(shot["states"]).intersection(d.get("states",{}).values()):
            continue
        common=tags.intersection(shot.get("tags",[]))
        episode=bool(d.get("episode") and d["episode"]==shot.get("episode"))
        if rid not in base and not common and not episode and not shot.get("states"):
            continue
        score={"用户指定":120,"动画":65,"公式书":55,"授权":30,"原作":20}.get(r["basis"],5)
        score+=50*episode+min(36,12*len(common))+8*(r["name"] in names)
        ranked.append((score,rid))
    # Give distinct roles a chance before adding a second pose of the same actor.
    ordered=sorted(ranked,key=lambda e:-e[0])
    limit=preferences(cfg)["max_references"]
    for allow_repeat in (False,True):
        for _,rid in ordered:
            if len(priority)>=limit:
                break
            if not allow_repeat and catalog[rid]["kind"]=="角色" and any(
                catalog[k]["name"]==catalog[rid]["name"] for k in priority):
                continue
            if catalog[rid]["sha256"] not in {catalog[k]["sha256"] for k in priority}:
                priority.append(rid)
    return priority

def signature(p, c, n, size, d):
    cfg=settings(p)
    return {"page":page_plan(p,c,n,size),"rules":directives(cfg,d),"preferences":cfg.get("preferences",{}),
            "exclude":cfg.get("exclude",[]),
            "shots":{k:v for k,v in cfg.get("shots",{}).items()
                     if k in d.get("shots",[]) or set(v.get("tags",[])) & set(d.get("tags",[])+d.get("scene",[])+d.get("features",[]))
                     or (d.get("episode") and v.get("episode")==d["episode"])}}


def audit_plan(p,c):
    from types import SimpleNamespace as A
    from production import packet
    m=load(p.manifest(c))
    entries=read_plan(p,c,len(m["pages"]))
    issues={}
    ready=[]
    for n in sorted(entries):
        try:
            a=A(chapter=c,number=n,cast=None,scene=None,notes="",refs=None,anchor=None)
            _,r=packet(p,a,preview=True)
            ready.append({"n":n,"level":r["level"],"shots":r["refs"],"sample":r.get("sample",{}).get("id")})
        except (ValueError,KeyError,FileNotFoundError,TypeError) as exc:
            issues[n]=str(exc)
    return dict(plan=str(planfile(p,c)),ready=ready,issues=issues,
                unplanned=[r["number"] for r in m["pages"] if r["number"] not in entries
                           and not (r["history"] and r["history"][-1].get("original"))])
