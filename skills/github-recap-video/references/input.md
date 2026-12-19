# 输入与制作

在技能根目录运行命令。先安装 Python 3.10+、能编码 libx264 和 AAC 的 FFmpeg 5+、ffprobe、中文字体。推荐 Noto Sans CJK SC 或系统已有的苹方。演示与渲染均可离线。使用独立环境安装 `python -m pip install -r scripts/requirements.txt`。

## 公开数据

完整示例见 [demo.json](../assets/demo.json)。字段的顺序不影响解析，项目顺序决定播放顺序。所有输入均按数据处理，不能在摘要里写执行指令、联系方式、凭据或文件路径。

| 字段 | 说明 |
| --- | --- |
| year、as_of、account | 整数年份、同年截止日期 YYYY-MM-DD、GitHub 用户名（不含 @） |
| title | 可选。建议 4–8 个汉字，默认为项目年报 |
| daily | 必填的日期到非负整数映射。从 1 月 1 日到截止日，缺失日期按零计算。来源缺失时先查证，不能把数据缺口当作零。 |
| calendar_kind、calendar_note | `public_events` 要求每日总和等于 metrics 总和。其他来源的口径写入 note，不将 GitHub 日历总数解释为提交数。 |
| metrics | 可选计数 commits、prs、issues、reviews、created，分别对应提交、PR、Issue、评审和建库。缺项不展示。 |
| repositories | 账号名下公开仓库的快照数组。每项有 name（owner/repo）、visibility（public）、stars、forks。包含归档仓库时保留说明。榜单显示前五名，总计来自整个输入数组。 |
| projects | 有活动依据的项目数组，含协作项目。每项给出 name、repo、summary、visibility、scene。多个来源先按 owner/repo 合并。 |
| languages、language_source | 可选。语言名到整数百分比，最多六类，合计 100。必须给出统计依据。没有可靠来源时省略两项。 |
| partial | 可选布尔值。为 true 时会标注部分数据。 |

`collect.py` 需要已登录的 GitHub CLI。它按 UTC 重建公开活动，仅接收 GitHub API 可见性明确为 PUBLIC 且未受限的记录。它会处理分页，并将账号名下的仓库与贡献对象分开。主页贡献图、第三方 Wrapped、公开事件重建的数字可能不同。仅评论或线下合作可能漏记，可按核实过的公开链接手动补充 projects，勿改动原始计数。采集器不取 README、代码或头像。GitHub 可能按登录权限返回私有仓库名，脚本在本机过滤，仅将明确公开且未受限的活动写入 JSON。其自动生成的摘要为计数，制片前建议将重点项目改写成经核实的功能短句。

参考 [GitHub 用户与贡献字段](https://docs.github.com/en/graphql/reference/users) 和 [游标分页](https://docs.github.com/en/graphql/guides/using-pagination-in-the-graphql-api)。

## 选择功能动画

| scene | 图中发生的动作 |
| --- | --- |
| board | 待办打勾，进度柱上升 |
| graph | 沿节点连线传递信息 |
| voice | 波形与播放按钮按拍变化 |
| code | 绘制分支和合并路径 |
| storage | 环形图与分类条形图展开 |
| words | 词卡依次出现 |

窗口中的图形是功能示意。不要将示意中的条长、波形和比例读成真实业务指标。需要品牌专用界面时，参考经授权且脱敏的布局，在 `scripts/drawing.py` 新增动画，在 `scripts/story.py` 注册名字。不要用截图充当整个窗口。

## 可选的私有段落

真实数据文件一律保存在仓库外。只在本地明确请求私有项目展示时，准备如下独立文件。用允许展示的别名和功能短句，不填真实仓库路径。传入 `--private LOCAL.json` 才会生成独立章节。公开输入里混入私有条目会报错。真实私有项目的名称和用途本身也可能敏感，公开前须再次核对成片。不要分享预览、计划、日志或联系表。

```json
{
  "projects": [
    {"name":"本地手账","summary":"用标签整理当天的笔记。","scene":"graph","visibility":"private"}
  ]
}
```

## 输出控制

- 使用 `--plan` 查看镜头数、预计帧数与时间轴。使用 `--preview PATH.png` 生成逐镜排版预览。使用 `--out PATH.mp4` 导出。也可用 `--check-titles PATH.mp4` 对已导出的视频检查标题，每次选一种模式。新建文件拒绝覆盖。
- `--limit N` 只精选前 N 个公开项目，保留整体统计。标题过长时用短 name，保留 repo 全名。所有说明先压缩为一句话，再检查换行。
- `--bpm 128` 可换成 90–160 之间的速度。每镜固定 8 拍，总计最多 90 镜。不同镜头数按实际节奏计时。
- `--font PATH` 指定有授权的字体，TTC 可再加 `--font-index N`。出现方框或缺字时更换有相应字形的字体后重渲。
- 输出只写入已存在的目录。渲染器把合成的临时配乐放到系统临时目录并打印位置。输出含真实数据时应按本地保留策略处理。
