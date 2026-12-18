"""Read comic containers as ordered images. Never extract a supplied archive path."""

import io
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from posixpath import dirname, join, normpath
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps

IMAGES = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".tif",
    ".tiff",
    ".bmp",
    ".gif",
    ".avif",
    ".jpe",
    ".jfif",
}
ARCHIVES = {".cbz", ".zip", ".rar", ".cbr", ".7z", ".cb7", ".cbt", ".tar", ".epub"}
SUPPORTED = IMAGES | ARCHIVES | {".pdf"}
LIMIT = 256 * 1024**2
TOTAL = 12 * 1024**3


def natural(name):
    return [int(x) if x.isdecimal() else x.casefold() for x in re.split(r"(\d+)", str(name))]


def usable(name):
    p = PurePosixPath(str(name).replace("\\", "/"))
    return (
        not p.is_absolute()
        and not any(x.startswith(".") or x == "__MACOSX" for x in p.parts)
        and p.suffix.lower() in IMAGES
    )


def bounds(w, h):
    if w < 1 or h < 1 or w * h > 88_000_000:
        raise ValueError("单页尺寸超限，请分段处理或降低 PDF 渲染尺寸")


def rgb(im):
    bounds(*im.size)
    im = ImageOps.exif_transpose(im)
    if "A" in im.getbands() or "transparency" in im.info:
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", im.size, "white")
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return im.convert("RGB")


def frames(src, name, direct=None):
    with Image.open(src) as im:
        n = im.n_frames if im.format == "TIFF" else 1
        for i in range(n):
            im.seek(i)
            suffix = "#%d" % (i + 1) if n > 1 else ""
            can_link = (
                direct
                and im.format in ("JPEG", "PNG", "WEBP")
                and im.getexif().get(274, 1) == 1
                and im.mode in ("L", "RGB")
                and "transparency" not in im.info
            )
            yield name + suffix, rgb(im), direct if can_link else None


def pdf_lib():
    try:
        import pymupdf

        return pymupdf
    except ImportError:
        try:
            import fitz

            if hasattr(fitz, "open"):
                return fitz
        except ImportError:
            pass
        raise ValueError("PDF 需要 PyMuPDF，请使用当前解释器安装 pymupdf")


def pdf_pages(path, edge):
    pdf = pdf_lib()
    with pdf.open(str(path)) as doc:
        if doc.needs_pass:
            raise ValueError("请提供已解锁且有权使用的 PDF")
        for i, page in enumerate(doc):
            rect = page.rect
            if min(rect.width, rect.height) <= 0:
                raise ValueError("PDF 页面尺寸无效")
            scale = edge / max(rect.width, rect.height)
            pix = page.get_pixmap(
                matrix=pdf.Matrix(scale, scale), colorspace=pdf.csRGB, alpha=False
            )
            yield (
                "PDF#%d" % (i + 1),
                Image.frombytes("RGB", (pix.width, pix.height), pix.samples),
                None,
            )


def epub_order(z):
    """Image-only/fixed layout EPUB. Follow OPF spine, never fetch linked content."""

    def xml(name):
        if z.getinfo(name).file_size > 8 * 1024**2:
            raise ValueError("EPUB 目录文件过大")
        data = z.read(name)
        if b"<!ENTITY" in data.upper():
            raise ValueError("EPUB 含自定义 XML 实体")
        return ET.fromstring(data)

    def local(base, href):
        u = urlsplit(href)
        if u.scheme or u.netloc or u.path.startswith("/"):
            raise ValueError("EPUB 引用了外部资源")
        return normpath(join(dirname(base), unquote(u.path)))

    opf = xml("META-INF/container.xml").find(".//{*}rootfile").attrib["full-path"]
    root = xml(opf)
    items = {
        i.attrib["id"]: local(opf, i.attrib["href"]) for i in root.findall(".//{*}manifest/{*}item")
    }
    ordered = []
    for ref in root.findall(".//{*}spine/{*}itemref"):
        path = items[ref.attrib["idref"]]
        if usable(path):
            ordered.append(path)
            continue
        x = xml(path)
        refs = []
        for node in x.iter():
            tag = node.tag.split("}")[-1]
            if tag in ("img", "image"):
                href = (
                    node.get("src")
                    or node.get("href")
                    or node.get("{http://www.w3.org/1999/xlink}href")
                )
                if href:
                    refs.append(local(path, href))
        if (
            len(refs) != 1
            or not usable(refs[0])
            or any(("".join(b.itertext())).strip() for b in x.findall(".//{*}body"))
        ):
            raise ValueError("EPUB 非单图页，需先按版面渲染，避免丢失文字或拼图")
        ordered.extend(refs)
    return ordered


def zipped(path):
    with zipfile.ZipFile(path) as z:
        order = (
            epub_order(z)
            if path.suffix.lower() == ".epub"
            else sorted([x for x in z.namelist() if usable(x)], key=natural)
        )
        if len(z.namelist()) != len(set(z.namelist())):
            raise ValueError("压缩包有重名条目，请先核对")
        total = 0
        for name in order:
            info = z.getinfo(name)
            total += info.file_size
            if info.flag_bits & 1 or info.file_size > LIMIT or total > TOTAL:
                raise ValueError("压缩包加密或展开后过大，请先分卷或提供已解锁版本")
            yield from frames(io.BytesIO(z.read(info)), name)


def other_archive(path):
    # Transcode to a tar pipe with libarchive. Only regular images go to numbered temp files.
    cmd = shutil.which("bsdtar") or shutil.which("tar")
    if not cmd or b"bsdtar" not in subprocess.check_output([cmd, "--version"]).lower():
        raise ValueError("此格式需要 bsdtar (libarchive)。也可提供 CBZ 或图片目录")
    with tempfile.TemporaryDirectory(prefix="comic-") as temp, tempfile.TemporaryFile() as err:
        rows, total = [], 0
        with subprocess.Popen(
            [cmd, "-cf", "-", "--format=pax", "@" + str(path.resolve())],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=err,
        ) as proc:
            try:
                with tarfile.open(fileobj=proc.stdout, mode="r|", bufsize=1024 * 128) as stream:
                    for m in stream:
                        total += m.size
                        if m.size < 0 or m.size > LIMIT or total > TOTAL:
                            raise ValueError("归档展开过大，请分卷")
                        if not m.isfile() or not usable(m.name):
                            continue
                        out = Path(temp) / str(len(rows))
                        with stream.extractfile(m) as src, out.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                        rows.append((m.name, out))
                while proc.stdout.read(65536):
                    pass
                if proc.wait():
                    err.seek(0)
                    raise ValueError(
                        "bsdtar 无法完整解包，请检查压缩方式或密码。"
                        + err.read(500).decode(errors="replace")
                    )
            finally:
                if proc.poll() is None:
                    proc.kill()
        for name, file in sorted(rows, key=lambda x: natural(x[0])):
            yield from frames(file, name)


def read_pages(src, edge):
    if src.is_dir():
        paths = sorted(
            [
                f
                for f in src.rglob("*")
                if f.is_file() and not f.is_symlink() and usable(f.relative_to(src).as_posix())
            ],
            key=lambda f: natural(f.relative_to(src)),
        )
        for p in paths:
            yield from frames(p, p.relative_to(src).as_posix(), p)
    elif src.suffix.lower() in IMAGES:
        yield from frames(src, src.name, src)
    elif src.suffix.lower() == ".pdf":
        yield from pdf_pages(src, edge)
    elif src.suffix.lower() in ARCHIVES:
        if zipfile.is_zipfile(src):
            yield from zipped(src)
        else:
            yield from other_archive(src)
    else:
        raise ValueError("不认识的文件格式。请指定单卷压缩包、PDF、图片或图片目录")


def selection(spec):
    numbers = set()
    for token in spec.split(","):
        if not re.fullmatch(r"[1-9]\d{0,5}(-[1-9]\d{0,5})?", token):
            raise ValueError("页码请用 1,3-5 格式")
        pair = list(map(int, token.split("-")))
        if pair[-1] < pair[0]:
            raise ValueError("范围须递增")
        numbers.update(range(pair[0], pair[-1] + 1))
    return numbers


def parts(image, seam, split, cuts):
    w, h = image.size
    if split:
        if cuts:
            raise ValueError("同一原页不能同时横切和竖切")
        x = round(w * seam)
        if not 0 < x < w:
            raise ValueError("分隔线位置超出原页")
        boxes = [(0, 0, x, h), (x, 0, w, h)]
        return boxes[::-1] if split == "rtl" else boxes
    ys = [0] + cuts + [h]
    if ys != sorted(set(ys)):
        raise ValueError("条漫切点必须严格递增且在画面内部")
    return [(0, t, w, b) for t, b in zip(ys, ys[1:])]
