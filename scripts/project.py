"""Workspace layout and immutable source manifests."""

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from pages import ARCHIVES, SUPPORTED, parts, read_pages, selection


def json_text(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(data if isinstance(data, str) else json_text(data) + "\n")
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for bit in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(bit)
    return h.hexdigest()


def label(name):
    if (
        not isinstance(name, str)
        or name != name.strip()
        or not name
        or name.endswith(".")
        or len(name) > 80
        or re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
        or re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)", name)
    ):
        raise ValueError("非法文件夹名 " + repr(name))
    return name


def inside(root, path):
    path = path.resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        raise ValueError("路径超出工作区 " + str(path))
    return path


class Project:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.raw = self.root / "01_黑白原稿"
        self.input = self.raw / "原文件"
        self.jobs = self.raw / "分页"
        self.refs = self.root / "02_上色参考"
        self.book = self.refs / "配色.json"
        self.index = self.refs / "来源.json"
        self.out = self.root / "03_彩色成品"
        self.first = self.out / "初版图片"
        self.pack = self.out / "导出"

    def init(self, title):
        for path in (
            self.input,
            self.jobs,
            self.refs / "角色",
            self.refs / "画风",
            self.refs / "场景与道具",
            self.refs / "用户提供",
            self.first,
            self.pack,
        ):
            inside(self.root, path).mkdir(parents=True, exist_ok=True)
        if not self.book.exists():
            write(
                self.book,
                dict(title=title, edition="", style="", style_refs=[], roles={}, scenes={}),
            )
        elif title:
            profile = load(self.book)
            if profile["title"] and profile["title"] != title:
                raise ValueError("作品名不符，请为另一部作品使用独立工作区")
            profile["title"] = title
            write(self.book, profile)
        if not self.index.exists():
            write(self.index, {})
        return [str(x) for x in (self.input, self.refs, self.first)]

    def rel(self, p):
        return inside(self.root, p).relative_to(self.root).as_posix()

    def file(self, rel):
        return inside(self.root, self.root / rel)

    def job(self, c):
        return inside(self.jobs, self.jobs / label(c))

    def manifest(self, c):
        return self.job(c) / "任务.json"

    def row(self, c, num):
        m = load(self.manifest(c))
        if num < 1 or num > len(m["pages"]):
            raise ValueError("页号超出本章范围")
        return m, m["pages"][num - 1]

    def target(self, c, num):
        return inside(self.first, self.first / label(c) / ("%04d.png" % num))

    def prepare(self, a):
        dest = self.job(a.chapter)
        if dest.exists():
            raise ValueError("本章已建档，请用 status 续做或换新章名重新分页")
        src = Path(a.source).resolve(strict=True)
        if src.is_file() and src.suffix.lower() not in SUPPORTED:
            raise ValueError("输入需为支持的漫画容器、PDF 或图片")
        if not 256 <= a.edge <= 8192:
            raise ValueError("PDF 长边应在 256 到 8192 之间")
        wanted = selection(a.pages) if a.pages else None
        spreads = selection(a.spreads) if a.spreads and a.spreads != "wide" else set()
        if bool(a.spreads) != bool(a.split):
            raise ValueError("请同时指定 --split rtl/ltr 和 --spreads 2,5-8 或 wide")
        cuts = {}
        for raw in a.cut:
            page, vals = raw.split(":")
            if int(page) in cuts:
                raise ValueError("每页的切点须合并为一项")
            cuts[int(page)] = list(map(int, vals.split(",")))
        if not (src == self.input or self.input in src.parents):
            if src.is_dir():
                raise ValueError(
                    "请先把图片目录复制到 01_黑白原稿/原文件 下再处理，避免误读整个工作空间"
                )
            target = self.input / src.name
            if target.exists() and digest(target) != digest(src):
                raise ValueError("同名原件内容不同，请换文件名")
            if not target.exists():
                shutil.copy2(src, target)
            src = target
        if src.is_dir() and any(
            x.suffix.lower() in ARCHIVES | {".pdf"} for x in src.rglob("*") if x.is_file()
        ):
            raise ValueError("目录含书籍或归档，请指定单个容器路径，图片目录请单独入册")
        pages, seen, wide = [], set(), []
        with tempfile.TemporaryDirectory(dir=str(self.jobs), prefix=".prep-") as tmp:
            stage = Path(tmp) / "pages"
            stage.mkdir()
            for i, (name, image, direct) in enumerate(read_pages(src, a.edge), 1):
                if wanted and i not in wanted:
                    continue
                seen.add(i)
                w, h = image.size
                if w / h >= 1.12:
                    wide.append(i)
                split = (
                    a.split if (i in spreads or (a.spreads == "wide" and w / h >= 1.12)) else None
                )
                boxes = parts(image, a.seam, split, cuts.get(i, []))
                for box in boxes:
                    num = len(pages) + 1
                    fname = "%04d.png" % num
                    if direct and len(boxes) == 1 and not a.normalize:
                        local = direct
                        final = direct
                    else:
                        local = stage / fname
                        final = dest / fname
                        image.crop(box).save(local, compress_level=3)
                    pages.append(
                        dict(
                            number=num,
                            source_page=i,
                            member=name,
                            box=box,
                            size=[box[2] - box[0], box[3] - box[1]],
                            input=self.rel(final),
                            sha256=digest(local),
                            history=[],
                        )
                    )
                if wanted and i >= max(wanted):
                    break
            if not pages:
                raise ValueError("未发现可用图片")
            missing = ((wanted or set()) | spreads | set(cuts)) - seen
            if missing:
                raise ValueError("页码超出已选范围 " + str(sorted(missing)[:20]))
            write(
                stage / "任务.json",
                dict(
                    chapter=a.chapter,
                    source=self.rel(src),
                    source_sha256=digest(src) if src.is_file() else None,
                    pages=pages,
                ),
            )
            stage.rename(dest)
        (self.first / a.chapter).mkdir(parents=True, exist_ok=True)
        return dict(
            total=len(pages),
            wide_source_pages=wide,
            manifest=str(self.manifest(a.chapter)),
            first=str(self.file(pages[0]["input"])),
            last=str(self.file(pages[-1]["input"])),
        )
