"""Fast print checks and optional targeted colour checks. Flags require human review."""
from PIL import Image, ImageColor
from pathlib import Path
import colorsys
from direction import preferences, review_level, page_plan, settings
from pages import rgb
from project import load


def palette(im):
    # Quantize only the sample used for diagnostics. Leave the deliverable untouched.
    tiny=im.copy()
    tiny.thumbnail((300,410))
    colors=tiny.getcolors(tiny.width*tiny.height)
    valid=blue=strong=red=gray=tinted=cool=0
    flat=[]
    hues=[]
    for count,(r,g,b) in colors:
        hi=max(r,g,b)
        diff=hi-min(r,g,b)
        if hi<65:
            continue
        valid+=count
        gray+=count*(diff<12)
        tinted+=count*(diff>18)
        strong+=count*(diff>=115)
        blue+=count*(b-r>33 and b-g>6 and g-r>4)
        cool+=count*(b-r>=18 and b-g>=-5 and g-r>3)
        if hi>=185:
            flat.append((count,r-g,b-g))
        red+=count*(r-g>58 and r-b>44)
        if diff>=20:
            hues.append((count,360*colorsys.rgb_to_hsv(r,g,b)[0]))
    # Dispersion of chroma across a marked single-material surface. Ignore dark ink.
    weight=max(1,sum(n for n,_,_ in flat))
    a=sum(n*r for n,r,_ in flat)/weight
    b=sum(n*v for n,_,v in flat)/weight
    spread=(sum(n*((r-a)**2+(v-b)**2) for n,r,v in flat)/weight)**.5
    return (dict(area=valid,blue=round(blue/max(1,valid),3),
                 cool=round(cool/max(1,valid),3),spread=round(spread,1),
                 saturated=round(strong/max(1,valid),3),gray=round(gray/max(1,valid),3),
                 tint=round(tinted/max(1,valid),3),red=round(red/max(1,valid),3)),hues)


def bounds(box,size):
    x,y,w,h=box
    a,b=size
    return (int(x*a/100),int(y*b/100),min(a, max(int(x*a/100)+1,round((x+w)*a/100))),
            min(b, max(int(y*b/100)+1,round((y+h)*b/100))))


def inspect(image,d,expected,cfg=None):
    limits=preferences(cfg)["qa"]
    marks=[]
    details=[]
    with Image.open(image) as source:
        img=rgb(source)
        if tuple(expected)!=img.size:
            marks.append("与原稿尺寸不一致")
        counts,_=palette(img)
        if counts["blue"]>limits["blue_share"] and not d.get("allow_blue"):
            marks.append("蓝色面积偏大，请核对背景及场景光源")
        if counts["saturated"]>limits["saturated_share"]:
            marks.append("高饱和面积偏大，请核对主次")
        for z in d.get("regions",[]):
            crop=img.crop(bounds(z["box"],img.size))
            q,hues=palette(crop)
            kind=z["kind"]
            warnings=[]
            if q["area"]>=4:
                if kind=="skin" and q["gray"]>=limits["gray_skin_share"]:
                    warnings.append("肤色疑似漏填")
                if kind=="skin" and q["blue"]>.18:
                    warnings.append("肤色疑似串入冷色")
                if kind=="background" and q["cool"]>limits["blue_share"] and not (d.get("allow_blue") or z.get("allow_blue")):
                    warnings.append("背景泛蓝")
                if z.get("flat") and q["spread"]>limits["flat_spread"]:
                    warnings.append("单色面色差大，请查晕染或越界")
                if kind=="paper" and q["tint"]>limits["paper_tint_share"]:
                    warnings.append("纸白或对白染色")
                if kind=="normal" and z.get("forbid_red") and q["red"]>.018:
                    warnings.append("普通状态出现了标为禁用的红色")
                if kind=="special" and z.get("red") and q["red"]<.009:
                    warnings.append("特殊部位缺少预期红色")
                if z.get("color"):
                    r,g,b=ImageColor.getrgb(z["color"])
                    if max(r,g,b)-min(r,g,b)>23:
                        expected_hue=360*colorsys.rgb_to_hsv(r,g,b)[0]
                        share=sum(n for n,h in hues if abs((h-expected_hue+180)%360-180)<limits["hue_tolerance"])
                        if share<.22*q["area"]:
                            warnings.append("与登记的局部色相差异较大")
            elif z.get("red") or kind=="skin":
                warnings.append("暗部可见面积过小，需放大确认")
            marks.extend(z["name"]+" "+s for s in warnings)
            details.append(dict(name=z["name"],kind=kind,box=z["box"],metrics=q,flags=warnings))
    return dict(level="focus" if marks else review_level(d,cfg), metrics=counts, regions=details, flags=marks)


def assess(p,c,n,src,file,row,record=None):
    from production import compare
    metrics=compare(src,file)
    if record is None:
        f=p.job(c)/"生图任务"/("%04d.json"%n)
        record=load(f) if f.is_file() else {}
    d=record.get("direction")
    if d is None:
        d=page_plan(p,c,n,len(load(p.manifest(c))["pages"]))
    qa=inspect(file,d,row["size"],settings(p))
    metrics.update(qa)
    metrics["warnings"].extend(qa["flags"])
    return metrics
