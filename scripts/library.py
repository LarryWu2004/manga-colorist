"""Verified evidence, reusable palettes and a local reference album."""

import hashlib
import html
import ipaddress
import json
import os
import re
import socket
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pages import bounds
from PIL import Image
from project import digest, inside, label, load, write

BASES = ["用户指定", "原作", "公式书", "动画", "授权", "二创", "推定"]
LIMIT = 32 * 1024**2


def verified_url(url, verified_host=None):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username
        or u.password
        or u.port not in (None, 443)
    ):
        raise ValueError("图片直链需为公开 HTTPS 地址")
    proxy_dns = ipaddress.ip_network("198.18.0.0/15")
    allow_proxy = u.hostname == verified_host and re.fullmatch(
        r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}", u.hostname
    )
    for row in socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM):
        addr = ipaddress.ip_address(row[4][0])
        if addr in proxy_dns:
            if not allow_proxy:
                raise ValueError(
                    "检测到代理的合成 DNS 地址。仅已核实的公开可存图片可指定 --verified-host 和确切域名"
                )
        elif not addr.is_global or addr.is_multicast:
            raise ValueError("仅支持公网图片地址")
    return url


class Redirect(HTTPRedirectHandler):
    def __init__(self, verified_host):
        self.verified_host = verified_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(
            req, fp, code, msg, headers, verified_url(newurl, self.verified_host)
        )


def register(p, a):
    sources = load(p.index)
    folder = p.refs / a.kind
    if a.kind != "画风":
        folder = folder / label(a.name)
    folder = inside(p.refs, folder)
    folder.mkdir(parents=True, exist_ok=True)
    item = dict(kind=a.kind, name=a.name, basis=a.basis, source=a.source, note=a.note)
    if a.basis not in ("用户指定", "推定") and not re.match("^https?://", a.source) and not a.file:
        raise ValueError("请记录可核对的来源页链接或提供本地出处")
    data = None
    if a.file:
        f = Path(a.file).resolve(strict=True)
        if f.stat().st_size > LIMIT:
            raise ValueError("参考文件超过 32 MiB")
        data = f.read_bytes()
    if a.image_url:
        with build_opener(Redirect(a.verified_host)).open(
            Request(verified_url(a.image_url, a.verified_host), headers={"Accept": "image/*"}),
            timeout=20,
        ) as r:
            data = r.read(LIMIT + 1)
        item["image_url"] = a.image_url
    if data is not None:
        if len(data) > LIMIT:
            raise ValueError("参考文件超过 32 MiB")
        with Image.open(BytesIO(data)) as im:
            bounds(*im.size)
            ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}.get(im.format)
            if not ext:
                raise ValueError("请使用 PNG、JPEG、WebP、GIF 格式的参考")
            im.verify()
        with Image.open(BytesIO(data)) as im:
            im.load()
        item["sha256"] = hashlib.sha256(data).hexdigest()
    rid = "R" + hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()[:10]
    if data is not None:
        target = folder / (rid + ext)
        if target.exists() and digest(target) != item["sha256"]:
            raise ValueError("参考图被改动，请先检查 " + str(target))
        if not target.exists():
            with target.open("xb") as fh:
                fh.write(data)
        item["file"] = p.rel(target)
    item["date"] = sources.get(rid, {}).get("date", date.today().isoformat())
    sources[rid] = item
    write(p.index, sources)
    return {rid: item}


def get_refs(p, src, ids):
    if not isinstance(ids, list):
        raise ValueError("refs 需为 ID 数组")
    result = []
    for k in ids:
        if k not in src:
            raise ValueError("未登记的参考 " + str(k))
        row = src[k]
        if row.get("file"):
            f = p.file(row["file"])
            if not f.is_file() or digest(f) != row["sha256"]:
                raise ValueError("参考图丢失或已改动 " + k)
        result.append(row)
    return result


def looks(book):
    for name, role in book["roles"].items():
        for variant, look in role["looks"].items():
            yield "角色", name, variant, look
    for name, scene in book["scenes"].items():
        yield "场景与道具", name, "", scene


def sync(p):
    book, src = load(p.book), load(p.index)
    gaps = []
    if not book["roles"] and not book["scenes"] and not book["style"]:
        gaps.append("请按实际画面登记角色、场景或画风")
    elif not book["style"]:
        gaps.append("请补充本作画风说明")
    style_evidence = get_refs(p, src, book["style_refs"])
    if style_evidence and not any(r.get("file") for r in style_evidence):
        gaps.append("画风已有出处，缺少本地参考图")
    for name, person in book["roles"].items():
        if "@" in name or not person.get("identity") or not person.get("looks"):
            raise ValueError("角色需要可识别的 identity 和 looks，名字不可含 @ " + name)
        if person.get("tier") not in ["主要", "配角", "临时"]:
            raise ValueError("记录角色级别 " + name)
    for kind, name, var, look in looks(book):
        inside(p.refs, p.refs / kind / label(name)).mkdir(parents=True, exist_ok=True)
        if look.get("basis") not in BASES or not look.get("colors"):
            raise ValueError("缺少配色或依据 " + name + var)
        for value in look["colors"].values():
            if not re.search(r"#[a-fA-F0-9]{6}\b", value):
                raise ValueError("请提供 #RRGGBB 色值并与中文用空格隔开 " + name + " " + value)
        evidence = get_refs(p, src, look.get("refs", []))
        reason = name + " " + var
        if look["basis"] == "推定":
            gaps.append(reason + "（推定，沿用至有证据修正）")
        elif not evidence or not any(e["basis"] == look["basis"] for e in evidence):
            gaps.append(reason + " 缺少对应依据")
        if kind == "角色" and book["roles"][name]["tier"] == "主要":
            if not any(e["basis"] in BASES[:5] for e in evidence):
                gaps.append(reason + " 主要角色尚无官方或用户依据")
            if not any(e.get("file") for e in evidence):
                gaps.append(reason + " 主要角色目前没有本地参考图")
    album(p, book, src, gaps, p.refs / "参考图册.html")
    for category, key in [("角色", "roles"), ("场景与道具", "scenes"), ("画风", "style")]:
        for name in book[key] if key != "style" else ["画风"]:
            short = dict(book, roles={}, scenes={}, style_refs=[], style="")
            folder = p.refs / category
            if key == "style":
                short.update(style=book["style"], style_refs=book["style_refs"])
            else:
                short[key][name] = book[key][name]
                folder = folder / name
            selected = set(short["style_refs"])
            for _, _, _, look in looks(short):
                selected.update(look.get("refs", []))
            evidence = {
                i: r
                for i, r in src.items()
                if i in selected
                or (r["kind"] == category and (r["name"] == name or key == "style"))
            }
            album(
                p,
                short,
                evidence,
                [g for g in gaps if g.startswith(name + " ") or (key == "style" and "画风" in g)],
                folder / "配色卡.html",
            )
    return dict(
        roles=len(book["roles"]), sources=len(src), review=gaps, album=str(p.refs / "参考图册.html")
    )


def album(p, book, src, gaps, target):
    esc = html.escape
    labels = {i: "参考 " + str(n) for n, i in enumerate(src, 1)}

    def links(ids):
        return "".join('<a href="#%s">%s</a> ' % (esc(i), labels[i]) for i in ids)

    out = [
        """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>漫画配色参考</title><style>
body{background:#f5f2ea;color:#252c30;font:16px/1.65 "Microsoft YaHei",sans-serif;max-width:1120px;margin:4vw auto;padding:0 4vw}
h1{font:700 36px/1.3 "SimSun",serif}h2{margin:2em 0 .7em;border-top:2px solid;padding-top:.55em}
small,a{color:#116758}a{overflow-wrap:anywhere}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr));gap:14px}
article{background:white;padding:18px;border-radius:9px;overflow-wrap:anywhere}article:target{outline:3px solid #df8528}
img{width:100%;height:235px;object-fit:contain}i{display:inline-block;width:24px;height:24px;border:1px solid #0002;vertical-align:middle;margin-right:9px;border-radius:50%}
p{margin:5px 0}b{font-size:19px}aside{color:#894913}h3{margin:0 0 .4em}
</style>"""
    ]
    out.append(
        "<small>漫画上色　／　配色档案</small><h1>" + esc(book["title"] or "新作品") + "</h1>"
    )
    out.append(
        "<p>"
        + esc(book["edition"])
        + "</p><p>"
        + esc(book["style"])
        + " "
        + links(book["style_refs"])
        + "</p>"
    )
    if gaps:
        out.append("<aside>" + " · ".join(map(esc, gaps)) + "</aside>")
    for category in ("角色", "场景与道具"):
        if not any(x[0] == category for x in looks(book)):
            continue
        out.append("<h2>" + category + "</h2><section>")
        for kind, name, var, look in looks(book):
            if category != kind:
                continue
            role = book["roles"].get(name, {}) if kind == "角色" else {}
            out.append(
                "<article><small>"
                + esc(role.get("tier", "") + "　" + look["basis"])
                + "</small><h3>"
                + esc(name + "　" + var)
                + "</h3><p>"
                + esc(role.get("identity", ""))
                + "</p>"
            )
            for k, v in look["colors"].items():
                color = re.search(r"#[a-fA-F0-9]{6}", v).group(0)
                out.append(
                    '<p><i style="background:' + color + '"></i>' + esc(k + "　" + v) + "</p>"
                )
            out.append(
                "<p>"
                + esc(look.get("note", ""))
                + "</p>"
                + links(look.get("refs", []))
                + "</article>"
            )
        out.append("</section>")
    if src:
        out.append("<h2>出处与参考图</h2><section>")
    for i, r in src.items():
        out.append(
            '<article id="'
            + esc(i)
            + '"><small>'
            + esc(labels[i] + " · " + r["basis"] + (" · 仅出处" if not r.get("file") else ""))
            + "</small><h3>"
            + esc(r["name"] or r["kind"])
            + "</h3>"
        )
        if r.get("file"):
            file = inside(p.refs, p.file(r["file"]))
            rel = quote(Path(os.path.relpath(file, target.parent)).as_posix())
            out.append(
                '<a href="'
                + rel
                + '"><img loading="lazy" src="'
                + rel
                + '" alt="'
                + esc(r["name"])
                + '"></a>'
            )
        url = r["source"]
        out.append("<p>" + esc(r["note"]) + "</p>")
        out.append(
            (
                '<a rel="noreferrer" href="' + esc(url) + '">查看出处</a>'
                if url.startswith(("http://", "https://"))
                else esc(url)
            )
            + "</article>"
        )
    if src:
        out.append("</section>")
    if book.get("research_notes") and target.parent == p.refs:
        notes = book["research_notes"]
        out.append("<h2>考据记录</h2>")
        for note in notes if isinstance(notes, list) else [notes]:
            out.append("<p>" + esc(str(note)) + "</p>")
    out.append("</html>")
    write(inside(p.refs, target), "".join(out))
