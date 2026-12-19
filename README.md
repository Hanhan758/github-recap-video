# GitHub 项目年报视频

把一年的 GitHub 活动做成一支横屏短片。输入 GitHub 用户名或一份统计 JSON，输出含 3D 功能窗口、贡献日历、协作项目和原创器乐的 MP4。

![使用虚构项目生成的动效预览](docs/preview.gif)

*预览使用仓库内的虚构示例。GIF 仅展示部分画面，完整视频有音乐。*

## 用 Agent 制作

把 [skills/github-recap-video](skills/github-recap-video) 整个目录加入支持 [Agent Skills](https://agentskills.io/specification) 的客户端。保留文件夹名与其中的脚本。以 Codex 为例，在本地克隆后将该目录放到用户技能目录中。已有同名技能时先核对版本。

> 用 $github-recap-video 做我的 2025 年 GitHub 回顾。先核实公开活动和协作项目，再精选六个项目。重点演示功能，标题不要描边。做成明快的 16:9 卡点视频，只有音乐。导出后检查文字、画幅、节奏和音轨。

## 不用 Agent 也能跑

使用 Python 3.10+、FFmpeg（支持 libx264、AAC、`-fps_mode passthrough`）、ffprobe和中文字体。示例命令在仓库根目录运行，使用独立的 Python 环境。所有输入和输出都留在本地，现有输出不会被覆盖。

```bash
git clone https://github.com/Hanhan758/github-recap-video.git
cd github-recap-video
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r skills/github-recap-video/scripts/requirements.txt
cd skills/github-recap-video
mkdir -p ../../../recap-output
python scripts/render.py assets/demo.json --plan
python scripts/render.py assets/demo.json --preview ../../../recap-output/story.png
python scripts/render.py assets/demo.json --out ../../../recap-output/movie.mp4
python scripts/render.py assets/demo.json --check-titles ../../../recap-output/movie.mp4
python scripts/verify.py ../../../recap-output/movie.mp4 --shots 17 --bpm 128 --sheet ../../../recap-output/qa.png
```

内置示例有 17 镜，时长 63.75 秒。换数据后请用 `--plan` 返回的镜头数和 BPM。字体无法自动识别时，为预览和渲染指定同一份 `--font`，字体集合可加 `--font-index`。Linux 可使用 Noto Sans CJK SC。

## 换成自己的项目

从上面的技能目录继续。采集需要已登录的 [GitHub CLI](https://cli.github.com/)。将 USERNAME 替换为自己的账号。

```bash
python scripts/collect.py --user USERNAME --year 2025 --out ../../../recap-output/year.json
python scripts/render.py ../../../recap-output/year.json --limit 6 --plan
```

检查年报口径，给要展示的项目写一句简短的用途说明，按功能选用看板、图谱、波形、代码分支、存储分析或词卡。再将 `--plan` 换成 `--preview` 或 `--out` 和新文件名。默认渲染明确标为公开的项目。需要私有简介时，用独立本地文件与 `--private` 参数，输出只供审阅。不要把真名、敏感路径、截图、凭据或未公开资料提交到本仓库。

| 模块 | 做法 |
| --- | --- |
| 统计 | 用归属和仓库名去重。提交、PR、Issue、评审与建库分别计算。仅有评论的协作需自行核实后补入。 |
| 画面 | 高饱和配色，透视投影的分层窗口。用程序动画演示功能，主标题独立排版。 |
| 声音 | 轻快的本地合成器乐。默认 128 BPM，每镜 8 拍，全片无旁白。 |
| 验收 | 核对 1080p30、音视频时间戳、完整解码、每个切点与首拍附近的瞬态，再逐镜查看文字和画面。 |

详见[输入与隐私边界](skills/github-recap-video/references/input.md)、[可复核的验收标准](skills/github-recap-video/references/acceptance.md)和[技能入口](skills/github-recap-video/SKILL.md)。离线测试在仓库根目录执行 `python -m unittest discover -s tests`。
