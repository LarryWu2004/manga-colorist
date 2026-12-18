# 文件与命令

在 PowerShell 中可将 $m 设为本技能 scripts/manga.py 的绝对路径，$w 设为当前漫画工作区的绝对路径。以下示例用 M、W 表示两者，实际命令使用引号包住路径或使用变量。--root 放在子命令前。命令行传入的文件建议使用绝对路径。档案中的相对路径由脚本按工作区或对应索引目录解析。命令输出为 JSON，出错时检查返回码。

## 环境

Python 3.8+，Pillow 9.2+。PDF 需要 PyMuPDF。缺依赖时用已有环境或在当前工作区的 01_黑白原稿/.venv 建立独立环境，按需安装 pillow、pymupdf，使用同一解释器运行。7Z、CB7、RAR、CBR、TAR、CBT 使用 bsdtar 或基于 libarchive 的 tar。Windows 可先检查 tar.exe --version。解码能力取决于系统支持，不处理加密及 DRM。外部命令限当前工具所需，避免向用户索取 API 密钥。

~~~text
python -X utf8 M --root W init --title "作品名"
python -X utf8 M --root W status
python -X utf8 M --root W prepare --help
~~~

## 登记为有序页面

每行都是独立的示例，使用实际章名和原稿。prepare 不允许覆盖已有章节。一个章名对应一个输入，章名宜带前导零。单个外部文件将被复制到原文件目录，外部图片目录请先整体复制到 原文件/章名。目录按数字自然序递归读取，卷章容器逐个处理，不把压缩包目录误作图片目录。PDF、TIFF 和 EPUB 保持书内页序，ZIP/CBZ、CBR 等按图片路径自然排序。检查文件名中的卷号和封底位置。

~~~text
python -X utf8 M --root W prepare 第001话 "W/01_黑白原稿/原文件/第001话"
python -X utf8 M --root W prepare 第002话 "第1卷.pdf" --pages 4-21 --edge 2400
python -X utf8 M --root W prepare 第003话 "合扫.cbz" --split rtl --spreads 2,4-8 --seam 0.503
python -X utf8 M --root W prepare 第004话 "条漫.png" --cut 1:1870,3680,5360
~~~

- 已经是干净单页的 RGB 或灰度 PNG、JPEG、WebP 直接引用，不重复裁切。--normalize 可统一转存 PNG。支持 BMP、多页 TIFF 和静态 GIF（只读首帧），AVIF 需本地解码器。带 EXIF 方向的图自动转正，透明背景按纸白分页。固定版单图 EPUB 读取 OPF spine，不直接读取混排电子书。遇到布局复杂的页面，先用可用的本地阅读器正常渲染为 PDF 后核对，再处理。
- --pages、--spreads、--cut 都使用拆分前从 1 起的原始页序。后续 packet、check、accept 用拆分后的连续编号。PDF 默认渲染长边 2400 像素，按小字清晰度和输入限制调整。尺寸过大时分卷处理。
- 默认保留跨页。看中缝、双页页码和内容连续性，只有两张独立扫描页才切开。--split rtl 先右后左，ltr 相反。--seam 从左边开始计，为左右分界的比例，默认一半。--spreads wide 仅在确认所有宽高比至少 1.12 的页面都需要拆分时使用。长条漫沿格间空白指定从上到下的像素切点，可多次使用 --cut 指定不同原页。工具不删除中缝或边缘。
- 可先用临时工作区登记整页检查后，再对正式工作区执行正确拆分。检查 01_黑白原稿/分页/章名/任务.json 的 member、source_page、box 与 input。input 为相对工作区路径。保留原页和清单，切点修正时新建章名验证，不覆盖已有验收结果。

## 进度和交付

~~~text
python -X utf8 M --root W status 第001话
python -X utf8 M --root W plan 第001话 --init
python -X utf8 M --root W plan 第001话
python -X utf8 M --root W center 第001话 --scan
python -X utf8 M --root W proof 第001话
python -X utf8 M --root W export 第001话 第002话 --name 第一卷 --formats pdf cbz
python -X utf8 M --root W export 第001话 --name 预览 --formats jpg webp zip
~~~

- 多页制作见[分场、样本与批次](workflow.md)。plan --init 建立空白配置，补齐后再用 plan 预检。center --scan 可对照当前成品、上版与原稿，查看放大标记和预警。
- pending 是待处理页，review 是已用配色或画风说明发生变化的页，damaged 是原件、分页或成品缺失或校验失败。original 记录主动保留的彩页或留白。先核实文件，恢复正确的原件或重新建章，不能伪造验收、直接修改哈希或用重复页补缺。
- 缺页或待复核时不导出整卷。导出按命令传入的章序，PDF 保留每页比例，CBZ 与 ZIP 只包含依序编号的 PNG。输出到 03_彩色成品/导出，重导时使用新名称。打开成品检查页数、首尾、拆分处、对白、跨页方向。只要求图片时直接交付初版图片目录。
- proof 在 03_彩色成品/校对 生成可拖动比较的本地 HTML，按实际页号列出已验收、未过期的页面，包含校对记录和提示词。原稿和彩稿使用相对路径，短篇可加 --embed 嵌入两份图片。只供用户本地校对，修订后重新生成以更新显示。
