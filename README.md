# 漫画上色 · manga-colorist

给 Codex 使用的漫画上色技能。支持黑白单页、条漫、PDF、CBZ 和图片目录，也可以局部修色或接续上一卷。

默认采用清晰的赛璐璐分色。每部作品单独保存角色色卡、服装、场景、特殊状态和核准样张，同一作品可以跨卷复用。已动画化的作品优先参考同期官方设定与正片截图。原创作品可以使用作者资料或按原稿建立推定色卡。

## 安装

仓库已公开，无需登录 GitHub。安装 Git 和 Python 后，首次安装可在 PowerShell 运行以下命令。

```powershell
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skillDir = Join-Path $homeDir 'skills/manga-colorist'
git clone https://github.com/LarryWu2004/manga-colorist.git $skillDir
python -m pip install "Pillow>=9.2"
```

如果目标目录已有手工安装的版本，先备份并核对本地修改。通过上面的命令安装后，更新可用 `git -C $skillDir pull --ff-only`。

处理 PDF 时另装 `python -m pip install PyMuPDF`。启用本地色层配准和局部合成时需要 NumPy 和 OpenCV，可用 `python -m pip install numpy opencv-python-headless`。如果环境已有可用的 `cv2`，直接复用即可。

## 使用

在 Codex 中打开漫画所在目录，新建对话并将文件或路径交给 Codex。每部作品使用独立工作区，原稿和生成结果都放在技能目录之外。

> 使用 $manga-colorist 给这部漫画第一卷上色。保留原尺寸、原字和网点。先做代表页，核对后继续整卷。允许在本地把生成的色层配准到原稿。

Codex 负责读图、选取参考和调用内置图像编辑工具。Python 脚本负责分页、管理制作批次、合成、检查和导出。尺寸与灰度校验可帮助保护底稿，仍需目视核对文字、人物、遮挡和颜色边界。

## 使用指南

- [技能入口与默认流程](SKILL.md)
- [文件格式、分页和导出](references/commands.md)
- [角色与场景考据](references/research.md)
- [分场、样张、断点续做和校对中心](references/workflow.md)
- [清晰分色与原字保护](references/cel.md)
- [逐页生图与验收](references/coloring.md)

仓库仅包含通用流程、脚本、模板和默认分色偏好。实际漫画、参考图、角色档案、成品和模型权重由各作品工作区自行管理。
