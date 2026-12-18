# 分场、样本与批次

命令前缀均为 python -X utf8 M --root W。目录和页码遵循 [命令与分页](commands.md)。不同作品不共用 W。拍摄角度、眼睛、服装、场次和例外由 Codex 读图判断，脚本按已登记信息执行。

## 一部作品的档案

执行 plan 第001话 --init，创建缺失的 02_上色参考/作品设定.json 和本章分页目录的 分场计划.json，不覆盖已有内容。前者供整部作品跨卷复用，后者只用于本章。以下是虚构示例，参考编号需换成 ref 的实际返回值。无资料时省略 shots、refs 和 episode。

~~~json
{
  "preferences": {"lighting":"base", "sample":"auto"},
  "states": {
    "夜班": {
      "actor":"小舟",
      "basis":"推定",
      "colors":{"大衣":"#7D513A 棕色", "发卡":"#F4BF44 金黄"},
      "note":"长发在安全帽内，袖口与大衣同色。"
    }
  },
  "features": {
    "通信灯":{"when":"胸针亮起，且画面画出灯芯","paint":"灯芯琥珀色，灯壳保留银灰，不在衣服上补光圈。"}
  },
  "shots": {
    "R1111111111":{"episode":"S1E3","tags":["旧车站"],"states":["夜班"]}
  },
  "exclude":[]
}
~~~

- 状态针对配色档案同名人物。colors 按同名部位覆盖，过时字段用 omit 数组删除。若换发型、年龄或装备，必要时同时覆盖 identity、refs、note。不同阶段分开登记。场景沿用本作配色，不要在角色默认卡里同时列多套互斥衣装。
- features 只登记本作实际出现的特殊表现。记录触发条件、可见部位、左右及颜色，非写实生物、机械、魔法、非人肤色均按本作规则处理。允许 features、states 和 shots 为空。
- 在 shots 按参考编号记集数、tags、states 或 feature，exclude_chapters 可排除不适用章节。跨章禁用的图片放顶层 exclude。先人工查对同一剧情和时期，再标注。知道集数不代表确定了同一镜头。自动选择按人物、集数、状态和标签在本地匹配，默认最多三张外观和剧情参考。优先已核实的对应镜头，避免用彩封装饰色。只有出处没有图片的条目不进入图像输入。
- 本作 preferences 可覆盖 assets/preferences.json 同名键。默认 cel 使用清晰分色，lighting 选 base 或 depth。用户要求其他技法时将 finish 设为 custom，并在本作 配色.json 的 style 里写明。custom 跳过预设分色和自动样张，继续保护文字和构图。默认不过度改变光影。无动画、无人物、无能力的漫画可直接用场景和材质设定，不套用无关档案。

## 分场与页级例外

~~~json
{
  "segments":[
    {"pages":"1-4,8","cast":["小舟@冬装"],"scene":["旧车站"],"states":{"小舟":"夜班"},"tags":["夜景","金属"],"episode":"S1E3"}
  ],
  "pages":{
    "2":{
      "features":["通信灯"],"shots":["R1111111111"],"level":"focus",
      "notes":"右格胸针亮，左格已熄灭。玻璃内侧是倒影。",
      "regions":[
        {"name":"右格灯芯","kind":"special","actor":"小舟","box":[68,36,4,3],"color":"#FBB641"},
        {"name":"手背","kind":"skin","box":[40,68,6,3]},
        {"name":"候车室墙面","kind":"background","box":[10,20,8,6],"flat":true}
      ]
    }
  }
}
~~~

segments 不重叠。pages 同名字段整项覆盖，不同字段继承。只有页计划时可留空 segments。换装和变身跨多页使用同一状态，跨场景混排页按分格说明例外。日期和回忆按剧情先后核对。用 plan 第001话 查看 ready、issues、unplanned。它不写生图任务。处理遗留冲突后再生图，未规划页可以补表或手动 packet。预检能发现缺失角色、重叠、状态归属、部分常见中文色名和色号冲突，非结构化文句仍需读图核对。

每次 packet 的命令行 cast、scene、anchor、sample、lighting 优先于页表，notes 追加。shots 是本页优先的镜头编号。--refs 手选可完全替换自动来源，空 --refs 跳过参考库和样本，若另指了 anchor 还会附邻页。手选前需核实身份、剧集、许可及实际文件。页级 anchor 使用另一个已验收的同场景页。不要引用本页自身作邻页。

## 样本与长期偏好

只把用户已认可或明确选定的本作成品作为样本，保存在 W/02_上色参考/分色样本，不写入全局技能。自动选取按 tags、scene、features 和本页说明匹配一个本作样本。没有合适样本时继续用工艺偏好和本作档案。新作品从空样本库起步。需要参考上色技法时只学习可迁移的分色规律。人物、道具、文字和画面不得跨作品带入。

~~~text
sample 第001话 2 夜班站台 --tags 旧车站 夜景 金属 --scope "暗部层次、玻璃反光与材质边界"
packet 第001话 3 --sample 夜班站台 --anchor 2
packet 第001话 4 --sample none --lighting depth
~~~

## 批次和中断恢复

确认保留页后执行 begin。一般首次处理选未验收页，重制加 --revise。可用 --pages 指定部分页。命令中的 春季修订 是批次名。重启后先查 queue，不重复 begin。避免多个批次同时写同一页。

~~~text
begin 第001话 春季修订 --pages 1-4 --revise
queue 第001话 春季修订
packet 第001话 2 --run 春季修订
~~~

逐页查看并执行内置生图。图像工具的实际输出路径用于 receive。每收到一张立即登记，批次保存色稿副本、输入和校验值。允许本地合成后再运行 batch，自动跳过已有候选、待生成、已完成和异常项。特殊页也可用 compose 加 --run 和单独蒙版。若只验收生图直接产出的原尺寸成品，receive 加 --direct，随后目检和 check。

~~~text
receive 第001话 春季修订 2 "生图返回的文件.png"
batch 第001话 春季修订
center 第001话 --run 春季修订
check 第001话 2 "该页候选.png"
accept 第001话 2 "该页候选.png" --revise --review "已核对夜班衣色、手部、发卡和站牌。"
queue 第001话 春季修订
~~~

- pending 需 packet。generate 已有任务，使用相同参数再取任务。compose 已有色稿。inspect 已有候选，待目检。approved 只统计本轮登记验收的页面。
- stale 表示任务已变，changed 表示成品被其他批次更新，damaged 表示文件异常，review 表示配色需复核。先查原因。确需更换同页任务或色稿时在 packet 或 receive 加 --reset，保留旧文件。发生中断时先找已返回的色稿，避免重复生成。
- 首次验收省略 accept 的 --revise。导出前同时看 status 和本批 queue，不能用旧成品补足新批次。batch 不调用外部付费接口，也不替人验收。

## 分级质检与局部返工

regions 使用原页左上角为原点的百分数 [左,上,宽,高]。尽量框小，避免把相邻物体、文字或高光放入采样面。坐标只用于提示、检查和局部放大，不直接作为上色边界。

- skin 检查预期有肤色的局部。background 检查异常偏蓝，实际蓝色物体或蓝天可设 allow_blue。paper 检查白底。flat 为 true 的区域按单一材质检查色差。object 可给 color 检查预期色相。detail 仅用于放大。special 和 normal 分开，只有本作明确要求时才用 red 或 forbid_red 核对红色。中性、蓝灰或非人肤色用 object 或 detail。
- check 检查尺寸、墨线、彩色面积、整页蓝色占比、饱和度及标注区域。阈值仅作预警，阴影、网点与风格可能影响统计。普通页目视全页和文字，重点标签、有区域、特殊设定或预警的页放大核对。接受预警前用 --reason 记录理由。成品尺寸不符不能验收。
- 单点问题先以对应原稿局部与必要上下文请求内置编辑。允许本地辅助时，retouch 以原稿可还原的同页基图、供色图、原尺寸白改黑留蒙版为输入。默认供色图与基图等大并已对齐。仅有裁片时传 --box，尺寸变化时加 --align。它校验选区外像素与原稿灰度，输出新候选，后续仍需目检并归档。批次内加 --run。不要以此代替整页首轮上色。
- center 第001话 --scan 生成本地校对中心，按页切换原稿、上版、成品或待验收候选，可拖动比较、点击标注或双击自由放大。按预警、上版疑点、特殊部位、重点页和批次状态筛选。--scan 只更新报告，旧版疑点不改变当前成品的验收状态。

~~~text
retouch 第001话 2 "基图.png" "新色稿.png" "局部蒙版.png" --run 春季修订
retouch 第001话 2 "基图.png" "局部色稿.png" "局部蒙版.png" --box 10 20 30 25 --align
center 第001话 --scan
~~~
