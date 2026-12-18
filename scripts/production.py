"""Page-specific image tool packets, review history and delivery."""

import base64
import hashlib
import json
import math
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote

import direction as art
from library import get_refs
from pages import pdf_lib, rgb
from PIL import Image, ImageChops, ImageFilter, ImageStat
from project import digest, label, load, write


def describe(name, look):
    return (
        name
        + "（"
        + look["basis"]
        + "）"
        + "，".join(k + " " + v for k, v in look["colors"].items())
        + "。"
        + look.get("note", "")
    )


def setup(book, cast, scenes):
    data = {
        "title": book["title"],
        "edition": book["edition"],
        "style": book["style"],
        "roles": {},
        "scenes": {},
    }
    for person in cast:
        name, _, var = person.partition("@")
        role = book["roles"][name]
        if not var:
            if len(role["looks"]) != 1:
                raise ValueError("请选用 姓名@造型 " + name)
            var = next(iter(role["looks"]))
        data["roles"][name + "@" + var] = dict(identity=role["identity"], look=role["looks"][var])
    for place in scenes:
        data["scenes"][place] = book["scenes"][place]
    return data


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def current(book, record):
    if record.get("original"):
        return True
    try:
        return record["palette"] == fingerprint(setup(book, record["cast"], record["scenes"]))
    except (KeyError, ValueError):
        return False


def check_file(p, row):
    original = p.file(row["input"])
    if not original.is_file() or digest(original) != row["sha256"]:
        raise ValueError("分页原图缺失或被修改 " + str(original))
    return original


def fresh(p,c,book,record,size):
    if not current(book,record):
        return False
    if "direction_hash" not in record:
        return True
    try:
        return record["direction_hash"] == fingerprint(
            art.signature(p,c,record["number"],size,record["direction"]))
    except (ValueError,KeyError,TypeError):
        return False


def packet(p, a, preview=False):
    book = load(p.book)
    catalog = load(p.index)
    manifest, row = p.row(a.chapter, a.number)
    size = len(manifest["pages"])
    original = check_file(p, row)
    cfg = art.settings(p)
    prefs = art.preferences(cfg)
    d = art.context(p,a,size)
    base = setup(book, d.get("cast",[]), d.get("scene",[]))
    data,rules,guide = art.apply_states(base,d,cfg)
    errors = art.color_conflicts(book,data,d["notes"])
    if errors:
        raise ValueError("配色冲突，请修正造型、状态或页注 " + " / ".join(errors))
    cel = (getattr(a,"finish",None) or prefs["finish"])=="cel"
    ids = []
    lines = [
        "只给图 1 的这一页黑白漫画填色，输出单张完整彩色页。若提供其余图，仅供配色参考，不复制其构图、人物或文字。",
        "严格沿每个已有轮廓填色，背景也只填现有色块。空白维持简洁，禁止新增任何原图没有的景物、纹理、装饰、人物、线条或投影。不修补或美化原画。",
        "图 1 是唯一构图依据。必须保持原宽高比 %d×%d、全部四边、分格、格间白边、透视、人物五官与姿势、线稿、黑色实块、网点和留白。"
        % tuple(row["size"]),
        "色层置于原墨线下。逐字原样保留所有对白、标点、注音、拟声词、页码和署名，气泡底保持原色。禁止翻译、补字、重排、镜像、裁切、添加标志、色卡或水印。",
        "作品与版本　" + data["title"] + " " + data["edition"],
        "统一画风　" + (data["style"] or "保持本作原有的明暗关系和线稿风格。"),
    ]
    if cel:
        lines.extend([
            "沿原作画风做精细赛璐璐分色。每种材质用干净的固有色和少量边界明确的深浅面，完整着色到轮廓内缘。保留网点、纯黑墨稿、原有纸白及反白文字。不要喷笔色斑、水彩晕染或过曝。以本作设定和分格要求为准，只处理原稿可见的元素。",
            "按本作场景、时间和光源区分前后景。若有室内日景，暖白和浅米灰可作为中性墙面的参考。夜景保留墨黑和局部环境光，禁止整页罩色。",
            "有人物时按本页状态区分发根、额纹和眼部细节。非人角色按本作形体、材质和固有色上色，禁止套用人类肤色。",
        ])
        lines.extend([prefs["palette"],prefs["skin"],prefs["materials"],
                      prefs["lights"][d.get("lighting",prefs["lighting"])]])
    lines.extend(guide)
    for actor, info in data["roles"].items():
        look = info["look"]
        name=actor.split("@")[0]
        display=name if name in rules["states"] else actor
        lines.append(describe(display + "　" + info["identity"], look))
        ids.extend(look.get("refs", []))
    for place, look in data["scenes"].items():
        lines.append(describe(place, look))
        ids.extend(look.get("refs", []))
    ids.extend(book["style_refs"])
    if d["notes"]:
        lines.append("本页位置及光照说明　" + d["notes"])
    ids = art.select_refs(cfg,d,data,catalog,ids,a.refs,a.chapter)
    sources = get_refs(p, catalog, ids)
    paths = [str(original)]
    seen = {row["sha256"]}
    for rid, r in zip(ids, sources):
        if not r.get("file") or r["sha256"] in seen:
            continue
        seen.add(r["sha256"])
        paths.append(str(p.file(r["file"])))
        use = r["note"]
        if r["name"] in rules["states"]:
            use = "仅参考与本场相符的发肤及材质。优先使用本场的状态和衣色，忽略相异的服装和时期。"
        lines.append("图 %d 仅参考 %s %s。%s" % (len(paths), r["kind"], r["name"], use))
    anchor=d.get("anchor")
    if anchor:
        _, prev = p.row(a.chapter, anchor)
        if not prev["history"] or anchor == a.number:
            raise ValueError("连续性参考需为另一张已验收的页面")
        path = p.target(a.chapter, anchor)
        last = prev["history"][-1]
        if digest(path) != last["sha256"] or not fresh(p,a.chapter,book,last,size):
            raise ValueError("连续性参考已变更，请先复核")
        paths.append(str(path))
        lines.append("图 %d 只用于统一同场景光线、服装、道具和印刷质感。" % len(paths))
    inputs=[p.rel(Path(path)) for path in paths]
    sample = art.choose_sample(p,d,cel,cfg) if a.refs!=[] else None
    if sample and sample["sha256"] not in seen and not (anchor and sample["sha256"]==last["sha256"]):
        paths.append(sample["path"])
        inputs.append(p.rel(Path(sample["path"])))
        lines.append("图 %d 为分色样张，只学习%s。严禁引入样张的人物、服饰、特殊能力、字样和构图，角色颜色以本页色卡为准。"%(len(paths),sample["scope"]))
    else:
        sample=None
    result = dict(prompt="\n".join(lines), referenced_image_paths=paths)
    record = dict(
        cast=list(data["roles"]),
        scenes=list(data["scenes"]),
        palette=fingerprint(base),
        direction_hash=fingerprint(art.signature(p,a.chapter,a.number,size,d)),
        direction=d, level=art.review_level(d,cfg), rules=rules,
        refs=ids, inputs=inputs, input_hashes=[digest(Path(f)) for f in paths],
        sample={k:v for k,v in (sample or {}).items() if k!="path"},
        prompt=result["prompt"],
        number=a.number,
    )
    if preview:
        return result,record
    write(p.job(a.chapter) / "生图任务" / ("%04d.json" % a.number), record)
    return result


def compare(original, output):
    with Image.open(original) as x, Image.open(output) as y:
        source = rgb(x)
        img = rgb(y)
    aspect = abs((img.width / img.height) / (source.width / source.height) - 1)
    factor = min(1, 800 / max(source.size))
    small = tuple(max(1, round(factor * n)) for n in source.size)
    thumb = img.resize(small)
    r, g, b = thumb.split()
    chroma = ImageChops.subtract(
        ImageChops.lighter(ImageChops.lighter(r, g), b),
        ImageChops.darker(ImageChops.darker(r, g), b),
    )
    colored = sum(chroma.histogram()[20:]) / math.prod(small)

    def ink(im):
        return im.convert("L").point([255 if i < 85 else 0 for i in range(256)])

    original_ink = ink(source.resize(small))
    gen_ink = ink(thumb).filter(ImageFilter.MaxFilter(5))
    total = ImageStat.Stat(original_ink).sum[0]
    missed = ImageStat.Stat(ImageChops.subtract(original_ink, gen_ink)).sum[0] / max(1, total)
    warnings = []
    if aspect > 0.018:
        warnings.append("画幅比例变化，请复查四边和变形")
    if colored < 0.015:
        warnings.append("彩色区域较少，请确认是否漏色")
    if missed > 0.20:
        warnings.append("墨线位置差异偏大，请检查文字与分格")
    return dict(
        size=img.size,
        aspect_delta=round(aspect, 4),
        chroma_fraction=round(colored, 4),
        ink_miss=round(missed, 4),
        warnings=warnings,
    )


def accept(p, a):
    m, row = p.row(a.chapter, a.number)
    src = check_file(p, row)
    dst = p.target(a.chapter, a.number)
    if a.original:
        if a.image:
            raise ValueError("原样保留时无需指定候选图")
        file = src
        record = dict(original=True, cast=[], scenes=[])
        metrics = {"warnings": []}
    else:
        if not a.image:
            raise ValueError("请指定生图结果文件或 --original")
        file = Path(a.image).resolve(strict=True)
        record = load(p.job(a.chapter) / "生图任务" / ("%04d.json" % a.number))
        if record["number"] != a.number or not fresh(p,a.chapter,load(p.book),record,len(m["pages"])):
            raise ValueError("请先更新本页生图任务")
        from quality import assess
        from batch import check_accept
        check_accept(p,a,record,file)
        metrics = assess(p,a.chapter,a.number,src,file,row,record)
        if tuple(metrics["size"]) != tuple(row["size"]):
            raise ValueError("成品必须与原稿等大，请先校正色层及尺寸")
        if metrics["warnings"] and not a.reason:
            raise ValueError("请复查后用 --reason 记录保留原因，或重新生成\n" + str(metrics))
    if not a.review.strip():
        raise ValueError("验收需要记录核对结果")
    if row["history"]:
        if not a.revise:
            raise ValueError("已有成品。修订请使用 --revise")
        if not dst.exists() or digest(dst) != row["history"][-1]["sha256"]:
            raise ValueError("已有成品被外部修改或缺失，请先核对")
        backup = (
            p.out / "历史版本" / a.chapter / ("%04d-v%02d.png" % (a.number, len(row["history"])))
        )
        backup.parent.mkdir(parents=True, exist_ok=True)
        if backup.exists() and digest(backup) != digest(dst):
            raise ValueError("历史版本冲突")
        if not backup.exists():
            shutil.copy2(dst, backup)
        row["history"][-1]["archived"] = p.rel(backup)
    elif dst.exists():
        raise ValueError("目标已有未登记文件，请先核对")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(dst.parent)) as tmp:
        stage = Path(tmp) / "result.png"
        with Image.open(file) as im:
            if im.format == "PNG" and im.mode == "RGB" and im.getexif().get(274, 1) == 1:
                im.load()
                shutil.copyfile(file, stage)
            else:
                rgb(im).save(stage)
        record.update(review=a.review, reason=a.reason, qa=metrics, sha256=digest(stage))
        row["history"].append(record)
        os.replace(stage, dst)
        try:
            write(p.manifest(a.chapter), m)
        except Exception:
            if len(row["history"]) > 1:
                shutil.copy2(backup, dst)
            else:
                os.replace(dst, stage)
            raise
    return dict(output=str(dst), version=len(row["history"]), qa=metrics)


def recheck(p, a):
    manifest, row = p.row(a.chapter, a.number)
    check_file(p, row)
    if not row["history"] or not a.review.strip():
        raise ValueError("需要有已验收的成品和本次复核说明")
    prev = row["history"][-1]
    dst = p.target(a.chapter, a.number)
    if digest(dst) != prev["sha256"]:
        raise ValueError("已有成品被外部修改，请先核对")
    book = load(p.book)
    if fresh(p,a.chapter,book,prev,len(manifest["pages"])):
        raise ValueError("该页没有待复核的色卡变化")
    data = setup(book, prev["cast"], prev["scenes"])
    prev.setdefault("rechecks", []).append(dict(old_palette=prev["palette"], review=a.review))
    prev["palette"] = fingerprint(data)
    if "direction" in prev:
        prev["direction_hash"]=fingerprint(art.signature(p,a.chapter,a.number,len(manifest["pages"]),prev["direction"]))
    write(p.manifest(a.chapter), manifest)
    return dict(file=str(dst), review=a.review)


def status(p, c):
    book = load(p.book)
    m = load(p.manifest(c))
    report = dict(
        chapter=c, total=len(m["pages"]), approved=0, original=[], pending=[], review=[], damaged=[]
    )
    if m.get("source_sha256"):
        source = p.file(m["source"])
        if not source.exists() or digest(source) != m["source_sha256"]:
            report["damaged"].append("原件")
    for row in m["pages"]:
        n = row["number"]
        dst = p.target(c, n)
        try:
            check_file(p, row)
        except ValueError:
            report["damaged"].append(n)
            continue
        if not row["history"]:
            report["damaged" if dst.exists() else "pending"].append(n)
            continue
        prev = row["history"][-1]
        if not dst.is_file() or digest(dst) != prev["sha256"]:
            report["damaged"].append(n)
        elif not fresh(p,c,book,prev,len(m["pages"])):
            report["review"].append(n)
        else:
            report["approved"] += 1
            if prev.get("original"):
                report["original"].append(n)
    return report


def proof(p, a):
    report = status(p, a.chapter)
    if report["damaged"]:
        raise ValueError("存在文件校验失败的页，请先处理 " + str(report["damaged"]))
    target = p.out / "校对" / (a.chapter + ".html")

    def location(f):
        if a.embed:
            with Image.open(f) as im:
                mime = Image.MIME[im.format]
            return "data:" + mime + ";base64," + base64.b64encode(f.read_bytes()).decode()
        return quote(Path(os.path.relpath(f, target.parent)).as_posix())

    rows = load(p.manifest(a.chapter))["pages"]
    pages = []
    total = 0
    for row in rows:
        n = row["number"]
        if not row["history"] or n in report["review"]:
            continue
        last = row["history"][-1]
        original = p.file(row["input"])
        result = p.target(a.chapter, n)
        total += original.stat().st_size + result.stat().st_size
        if a.embed and total > 32 * 1024**2:
            raise ValueError("嵌入图片超过 32 MiB，请用默认的本地链接模式")
        with Image.open(result) as img:
            newsize = img.size
        pages.append(
            dict(
                n=n,
                src=location(original),
                dst=location(result),
                size=row["size"],
                newSize=newsize,
                review=last["review"]
                + "".join("　复核　" + x["review"] for x in last.get("rechecks", [])),
                prompt=last.get("prompt"),
                kept=last.get("original", False),
            )
        )
    if not pages:
        raise ValueError("暂无可校对的已验收页面")
    data = json.dumps(
        dict(title=load(p.book)["title"] or a.chapter, chapter=a.chapter, pages=pages),
        ensure_ascii=False,
    )
    template = (Path(__file__).resolve().parents[1] / "assets" / "compare.html").read_text(
        encoding="utf-8"
    )
    write(target, template.replace("__BOOK_JSON__", data.replace("<", "\\u003c")))
    return dict(
        file=str(target), included=len(pages), pending=report["pending"], review=report["review"]
    )


def export(p, a):
    reports = [status(p, c) for c in a.chapters]
    if len(set(a.chapters)) != len(a.chapters):
        raise ValueError("章节重复")
    if any(i["damaged"] or i["review"] or i["pending"] for i in reports):
        raise ValueError("有未完成、待复核或损坏的页面，请先检查 status。\n" + str(reports))
    files = [
        (c, p.target(c, n))
        for c in a.chapters
        for n in range(1, len(load(p.manifest(c))["pages"]) + 1)
    ]
    base = label(a.name or a.chapters[0])
    output = []
    for fmt in dict.fromkeys(a.formats):
        as_dir = fmt in ("jpg", "webp", "png")
        dst = p.pack / (base + ("_" + fmt if as_dir else "." + fmt))
        if dst.exists():
            raise ValueError("已存在，请用新的 --name " + str(dst))
        with tempfile.TemporaryDirectory(dir=str(p.pack)) as tmp:
            temp = Path(tmp) / dst.name
            if fmt == "pdf":
                pdf = pdf_lib()
                with pdf.open() as doc:
                    for c, path in files:
                        with Image.open(path) as im:
                            w, h = im.size
                        page = doc.new_page(width=w * 72 / 180, height=h * 72 / 180)
                        page.insert_image(page.rect, filename=str(path))
                    doc.save(str(temp), deflate=True, garbage=3)
                with pdf.open(str(temp)) as check:
                    if len(check) != len(files):
                        raise ValueError("导出的 PDF 页数不符")
            elif fmt in ("cbz", "zip"):
                with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_STORED) as z:
                    for i, (c, path) in enumerate(files, 1):
                        z.write(path, "%06d.png" % i)
                with zipfile.ZipFile(temp) as z:
                    if z.testzip() or len(z.namelist()) != len(files):
                        raise ValueError("压缩包校验失败")
            else:
                temp.mkdir()
                for i, (c, path) in enumerate(files, 1):
                    target = temp / ("%06d.%s" % (i, fmt))
                    if fmt == "png":
                        shutil.copy2(path, target)
                    else:
                        with Image.open(path) as im:
                            im.convert("RGB").save(target, quality=96, subsampling=0)
            temp.rename(dst)
        output.append(str(dst))
    return dict(paths=output, total=len(files), chapters=a.chapters)
