#!/usr/bin/env python3
"""CLI for $manga-colorist. Codex handles web search, image editing and visual review."""

import sys

sys.dont_write_bytecode = True
import argparse
from pathlib import Path

from library import BASES, register, sync
from production import (
    accept,
    check_file,
    compare,
    export,
    packet,
    proof,
    recheck,
    status,
)
from project import Project, json_text


def arguments():
    parser = argparse.ArgumentParser(description="漫画上色工作区")
    parser.add_argument("--root", default=".", help="工作区，默认当前目录")
    sub = parser.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init", help="创建三个目录，已有内容不清空")
    init.add_argument("--title", default="")
    prep = sub.add_parser("prepare", help="登记单卷、单章或单页")
    prep.add_argument("chapter")
    prep.add_argument("source", help="原文件路径或工作区原文件内的图片目录")
    prep.add_argument("--pages", help="原始页序，如 1,3-6")
    prep.add_argument("--edge", type=int, default=2400, help="PDF 渲染长边")
    prep.add_argument("--normalize", action="store_true", help="图片也另存为分页 PNG")
    prep.add_argument("--split", choices=["rtl", "ltr"])
    prep.add_argument("--spreads", help="原始页序或 wide")
    prep.add_argument("--seam", type=float, default=0.5, help="从左边起计的中缝比例")
    prep.add_argument(
        "--cut", action="append", default=[], help="长条漫原页号:切点纵坐标,切点纵坐标"
    )
    ref = sub.add_parser("ref", help="登记已核实的参考图或来源")
    ref.add_argument("kind", choices=["角色", "画风", "场景与道具"])
    ref.add_argument("--name", default="")
    ref.add_argument("--basis", required=True, choices=BASES)
    ref.add_argument("--source", required=True, help="出处页网址或可核实的本地出处")
    ref.add_argument("--note", required=True, help="造型、可用部位、光照与局限")
    exclusive = ref.add_mutually_exclusive_group()
    exclusive.add_argument("--file")
    exclusive.add_argument("--image-url")
    ref.add_argument("--verified-host", help="合成 DNS 环境下，已核实的公开图片主机名")
    sub.add_parser("sync", help="检查配色档案、建立角色目录和图册")
    job = sub.add_parser("packet", help="组织生图提示词和本地图片清单")
    check = sub.add_parser("check", help="比较原页与候选图的比例、墨线、彩色面积")
    save = sub.add_parser("accept", help="目视核对后保存本页")
    again = sub.add_parser("recheck", help="记录新色卡复核结论，保持现有合格图片不变")
    again.add_argument("--review", required=True)
    for cmd in (job, check, save, again):
        cmd.add_argument("chapter")
        cmd.add_argument("number", type=int)
    job.add_argument("--cast", nargs="+", help="姓名或 姓名@造型")
    job.add_argument("--scene", nargs="+")
    job.add_argument("--anchor", type=int, help="同章已验收的页号")
    job.add_argument("--refs", nargs="*", help="覆盖默认参考图顺序，可留空只用色卡")
    job.add_argument("--notes", default="")
    job.add_argument("--lighting", choices=["base","depth"],help="沿用样张或加深分面")
    job.add_argument("--sample",help="auto、none 或本作品样张名")
    job.add_argument("--run",help="制作批次名")
    job.add_argument("--reset",action="store_true",help="变更批次任务，留存旧文件")
    job.add_argument("--finish", choices=["cel","custom"],
                     help="cel 默认清晰分色，custom 仅使用用户另定画风与色卡")
    tone = sub.add_parser("compose", help="将内置生图的颜色对齐到原稿，生成原尺寸候选图")
    tone.add_argument("chapter")
    tone.add_argument("number", type=int)
    tone.add_argument("image")
    tone.add_argument("--protect", help="与原稿同尺寸的蒙版，白色处保留原稿灰度")
    tone.add_argument("--keep", nargs=2, metavar=("RGB","MASK"), help="用同尺寸白色蒙版保留已经核实的局部颜色")
    tone.add_argument("--output", help="在本章的分色候选目录内写入新 PNG，可指定文件名，默认自动编号")
    tone.add_argument("--run")
    patch=sub.add_parser("retouch",help="蒙版内局部套色，检查区外像素和原灰度")
    patch.add_argument("chapter")
    patch.add_argument("number",type=int)
    patch.add_argument("base",help="已按原稿合成的基图")
    patch.add_argument("image",help="新色稿，整页或裁片")
    patch.add_argument("mask",help="原尺寸蒙版，白改黑留")
    patch.add_argument("--box",nargs=4,type=float,help="供色裁片的左、上、宽、高百分数")
    patch.add_argument("--align",action="store_true")
    patch.add_argument("--run")
    patch.add_argument("--output")
    plan=sub.add_parser("plan",help="建分场计划或预检现有分场")
    plan.add_argument("chapter")
    plan.add_argument("--init",action="store_true")
    sample=sub.add_parser("sample",help="将本作品已核准页存为本作品的分色样本")
    sample.add_argument("chapter")
    sample.add_argument("number",type=int)
    sample.add_argument("key",help="本作品内唯一的样本名")
    sample.add_argument("--tags",nargs="+",required=True)
    sample.add_argument("--scope",required=True)
    center=sub.add_parser("center",help="生成多版本校对中心，筛选问题和放大局部")
    center.add_argument("chapter")
    center.add_argument("--run",help="同时显示批次候选")
    center.add_argument("--scan",action="store_true",help="对现有成品重做颜色预警")
    begin=sub.add_parser("begin",help="按当前历史建立一个新批次")
    begin.add_argument("--revise",action="store_true")
    queue=sub.add_parser("queue",help="查看本批次断点和待处理阶段")
    receive=sub.add_parser("receive",help="记录内置生图返回的单页色稿")
    bulk=sub.add_parser("batch",help="对已登记色稿增量套色与检查，保留人工验收")
    for command in (begin,queue,receive,bulk):
        command.add_argument("chapter")
        command.add_argument("run")
        if command is not receive:
            command.add_argument("--pages")
    receive.add_argument("number",type=int)
    receive.add_argument("image")
    receive.add_argument("--reset",action="store_true")
    receive.add_argument("--direct",action="store_true",help="无需本地合成时，将原尺寸色稿直接列入候选")
    check.add_argument("image")
    save.add_argument("image", nargs="?")
    save.add_argument("--original", action="store_true", help="保留已有彩页或有意留白")
    save.add_argument("--review", required=True, help="目视复核结论")
    save.add_argument("--reason", default="", help="复核后保留告警页的具体原因")
    save.add_argument("--revise", action="store_true")
    stat = sub.add_parser("status", help="检查缺页、损坏、旧配色")
    stat.add_argument("chapter", nargs="?")
    preview = sub.add_parser("proof", help="建立已验收页面的原稿和彩稿滑动对照")
    preview.add_argument("chapter")
    preview.add_argument("--embed", action="store_true", help="短篇可将两份图片嵌入 HTML")
    out = sub.add_parser("export", help="按传入章序导出已验收成品")
    out.add_argument("chapters", nargs="+")
    out.add_argument("--name")
    out.add_argument(
        "--formats", nargs="+", required=True, choices=["pdf", "cbz", "zip", "jpg", "webp", "png"]
    )
    return parser.parse_args()


def main():
    a = arguments()
    p = Project(a.root)
    if a.cmd == "init":
        return p.init(a.title)
    if not p.book.is_file() or not p.index.is_file():
        raise ValueError("请先在本工作区执行 init")
    if a.cmd == "prepare":
        return p.prepare(a)
    if a.cmd == "ref":
        return register(p, a)
    if a.cmd == "sync":
        return sync(p)
    import batch
    if a.cmd == "plan":
        from direction import new_plan,audit_plan
        return (new_plan if a.init else audit_plan)(p,a.chapter)
    if a.cmd == "sample":
        from direction import register_sample
        return register_sample(p,a)
    if a.cmd == "center":
        from center import center
        return center(p,a)
    if a.cmd in ("begin","receive","queue","batch"):
        return {"begin":batch.start,"receive":batch.receive,"queue":batch.queue,"batch":batch.process}[a.cmd](p,a)
    if a.cmd == "packet":
        return batch.issue(p,a) if a.run else packet(p, a)
    if a.cmd in ("compose","retouch"):
        if a.run:
            batch.verify_task(p,a.chapter,a.number,a.run)
        if a.cmd=="compose":
            from compose import candidate
            result=candidate(p,a,check_file(p,p.row(a.chapter,a.number)[1]))
        else:
            from retouch import retouch
            result=retouch(p,a)
        if a.run:
            batch.remember(p,a.chapter,a.number,a.run,Path(result["candidate"]))
        return result
    if a.cmd == "check":
        from quality import assess
        _,row=p.row(a.chapter,a.number)
        return assess(p,a.chapter,a.number,check_file(p,row),Path(a.image),row)
    if a.cmd == "accept":
        return accept(p, a)
    if a.cmd == "recheck":
        return recheck(p, a)
    if a.cmd == "status":
        if a.chapter:
            return status(p, a.chapter)
        return [status(p, d.parent.name) for d in sorted(p.jobs.glob("*/任务.json"))]
    if a.cmd == "export":
        return export(p, a)
    if a.cmd == "proof":
        return proof(p, a)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json_text(main()))
    except Exception as e:
        print("操作未完成　%s　%s" % (type(e).__name__, e), file=sys.stderr)
        sys.exit(1)
