# 视频内容提取器

> 给一个视频链接，在本机生成一份**尽量少丢信息的原始内容档案**：完整语音转写 + 词级时间 + 关键屏幕画面 + 屏幕 OCR 文字 + 视频元数据。
>
> 它**不做摘要**。摘要会压缩掉细节和语境；这个工具先把“原材料”尽量完整地留下来，把“总结”留给你或后续步骤单独做。

## 为什么不是“一键总结”

摘要通常只保留一条主线，容易丢掉例子、限定条件、语气里的犹豫、说话者临时插入的小提醒，以及画面里悄悄变化的一张图。这些细节在只读总结时看不见，就像从简介里了解一本书和真正翻开书是两回事。

这个工具没有试图把视频变成几条结论，而是生成一份可回查的内容索引：

- **语音全文**：保留每个短句与时间戳；原始语音段另存，含逐词时间、词概率、avg_logprob。
- **关键屏幕**：对视频流采样，保存发生变化的画面；不会只留下文字描述。
- **屏幕文字**：本地 RapidOCR 识别幻灯片/编辑器/代码中的文字，与关键帧一一对应。
- **元数据**：标题、作者、简介、标签、统计等一并保留。
- **覆盖率与缺失说明**：每个内容包都会明确说明哪些部分没有被提取，而不是假装“完整”。

它仍然不是视频本身：ASR 会认错专业词；关键帧是抽样不是逐帧；OCR 会漏字或把图标当字符；语气、音乐、表情、动作过程和现场感不在文本里。**低置信词概率会标 ⚠**，方便你回到原视频核对，而不是把机器输出当成定论。

## 快速开始

在仓库根目录运行：

```powershell
# 后端依赖和模型（已有B站字幕环境的可跳过）
powershell -ExecutionPolicy Bypass -File scripts\setup-backend.ps1

# 选装：关键帧抽取 + OCR 的依赖
powershell -ExecutionPolicy Bypass -File scripts\setup-extractor.ps1

# 开始提取（默认：完整语音 + 关键帧 + OCR）
backend\.venv\Scripts\python.exe extract_video.py "https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64"
```

也可以直接双击 **`extract-video.bat`**，在提示 `请输入视频链接（粘贴后回车）:` 后粘贴链接并回车。完成后会自动打开输出文件夹。

默认输出到 `outputs/<视频ID>/`；如果该文件夹已有内容，会自动创建 `_2`、`_3` 后缀，不会覆盖旧的提取包。也可以用 `--out 目录` 指定新目录（该目录必须不存在或为空）。

## 一个真实运行例子（本机，2026-12-21）

链接：`https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64`（某B站公开课程 01:16 的分P）

一次完整提取得到：

| 项目 | 结果 |
| --- | --- |
| 输出包大小 | 约 1.35 MB（18 个文件，不含原始音视频） |
| 语音 | 21 个原始语音段 → 29 条带时间的短字幕 |
| 语音覆盖 | 首句在 0 秒，末句结束于 01:15 / 全长 01:16（99.5%） |
| 低置信标记 | 5 个原始语音段被标出（存在词概率低于 0.2 的词，典型为专业词/同音词） |
| 关键帧 | 8 张代表画面（720p 视频流采样，1 秒间隔检测变化） |
| 屏幕文字 | RapidOCR 得到 3 个独立屏幕段（Typora 教程页面及中途弹出的截图工具） |
| 原始媒体 | 默认不保留；可加 `--keep-media` |

打开 `README.md` 能看到这次提取的覆盖范围；先读 `timeline.md` 即可按时间线同时看屏幕文字和语音。

## 输出包结构

```text
outputs/<视频ID>/
├── README.md              本包说明：阅读顺序、视频信息、提取范围与缺失项
├── timeline.md            ⭐ 同步时间线：屏幕文字与语音按时间排列
├── screen-text.md         只含独立屏幕段：OCR 文字 + 对应关键帧图片
├── transcript.md          完整语音转写：逐句带时间；低置信标 ⚠
├── transcript.srt         标准字幕（SRT）
├── transcript.vtt         标准字幕（WebVTT）
├── metadata.json          视频元数据（标题、作者、简介、标签等）
├── manifest.json          参数、覆盖率、低置信段、文件清单与 SHA-256
├── frames/
│   ├── frame_0001_0000.02s.jpg ...
│   └── contact_sheet.jpg  所有关键帧的带时间总览图
└── raw/
    ├── transcript.json    原始语音段、逐词时间/概率、avgLogprob、短句
    └── ocr_frames.json    每张关键帧的 OCR 文本框/分数、屏幕分段结果
```

`--keep-media` 时还会多出 `media/audio.m4a`（或对应扩展名）与 `media/video.mp4`。

## 常用选项

```text
extract_video.py URL [选项]

--language zh|auto|en|ja|ko   语音识别语言，默认 zh
--no-visual                    只提取完整语音稿（不下载视频流、不抽帧、不 OCR）
--no-ocr                       仍保存关键帧，但跳过 OCR
--video-height 720             抽样视频流的最大高度；小字看不清可试 1080
--max-frames 60                最多保留多少张关键帧
--sample-interval 1.0          画面检测采样间隔（秒）
--max-gap 16                   画面无变化时，至少多久保存一帧（秒）
--scene-threshold 0.015        画面变化阈值；越小越敏感、帧越多
--keep-media                   在输出包 media/ 中保留原始音轨与视频流
--out 目录                     自定义输出目录
--open                         完成后打开输出文件夹（bat 默认加）
--model 路径或名称             换用其它本机 faster-whisper 模型
--threads N                    覆盖 CPU 线程数
```

例如，先只拿全文转写：

```powershell
backend\.venv\Scripts\python.exe extract_video.py "<视频链接>" --no-visual --language auto
```

如果这是长视频且只关心某个主题，可以先提取到内容包，再在 `timeline.md` / `transcript.md` 中按关键词搜索；记得任何后续摘要都只是衍生品，关键处应回到原视频和本包时间戳核对。

## 它是怎么工作的

1. **yt-dlp** 读取元数据并下载当前单个视频（或当前分P）的最佳音轨；画面提取时再下载一个 ≤ 设定高度的视频流（默认 720p）用于采样。
2. **faster-whisper** 在 CPU 上运行 `Whisper Small`，启用 VAD 与 word timestamps。结果按显示宽度拆成短句，同时保留原始语音段、词概率和 avg_logprob。
3. **PyAV** 解码视频流，每秒取样一次并与上一张保留画面比较：变化足够大就保存一帧，无变化时至少每 `--max-gap` 秒补一张覆盖锚点；帧数超过上限时保留变化最大的帧和首尾帧。
4. **RapidOCR（ONNX Runtime）** 在本地识别每张关键帧的屏幕文字，保留文本框与置信度；按阅读顺序聚成行。
5. **字幕合并与去重**：OCR 文本高度相似的连续帧合并为同一“屏幕段”；`timeline.md` 把屏幕文字与语音短句按时间穿插；`manifest.json` 记录覆盖率、每帧分数与生成参数。

全程不会上传音频、画面或字幕，不读取浏览器登录 Cookie；仅从用户提供的链接下载。受登录、付费、DRM 或地区限制的内容无法获取时会失败并说明原因。

## 环境与依赖

基础后端依赖见 `backend/requirements.txt`。全文提取所需的额外依赖固定在 `requirements-extract.txt`：

- `rapidocr-onnxruntime==1.4.4`（Apache-2.0，内置 OCR ONNX 模型）
- 及其依赖 `opencv-python`（Apache-2.0）、`Pillow`（MIT-CMU）、`Shapely`（BSD-3-Clause）、`pyclipper`（MIT）、`six`（MIT）等

`PyAV`、`numpy` 和 `yt-dlp` 已来自基础后端。它们都是本地库，运行时不联网（下载媒体/模型时除外）。若只需 `--no-visual`，完全可以不安装额外 OCR 依赖。

## 已验证与未覆盖

已验证：

- 上面的真实B站 01:16 分P 端到端运行成功：yt-dlp 获取音轨和 720p 视频流、faster-whisper 完整转写、8 张关键帧（覆盖 0–67 秒）、3 个 OCR 屏幕段、`timeline.md`/`transcript.md`/`screen-text.md`/SRT/VTT 及 `manifest.json` 均生成；相对链接全部有效。
- 代码中的解析、OCR 行聚组、屏幕去重、置信标记、元数据清洗与 Markdown 渲染有离线单元测试。

未覆盖 / 已知限制：

- **只适用单个视频链接**，不把播放列表展开成批量任务；Bilibili 分P用 URL 的 `?p=` 选择。
- **仅 Windows 脚本实测**；核心 Python 代码未在 macOS/Linux 验证。
- **其它站点仅走 yt-dlp 通用路径**，没有逐一验证；部分站点需要系统 ffmpeg 或只能取到较低清晰度。
- 未接入平台自带字幕导入（总是用本地 ASR）；视频若有自带字幕，可能比 ASR 更准，但本工具保持一致的本地转写与置信度输出。
- `Whisper Small` 对专业名词可能识别成同音错字。`--model` 可换用本机更大的 faster-whisper 模型；更大模型可能耗时明显增加。
- 屏幕 OCR 的行顺序按检测框位置行聚合；多栏排版会把不同列排在一起，复杂表格/公式可能读乱。关键帧图片始终保留，可信度以图为准。
- 不保留完整原视频；要完整保留音频/视频作为证据，请加 `--keep-media`。
- 抽取出的文字、音视频、截图可能受原视频版权约束；提取包仅供个人使用，公开分享前自行确认许可。

## 开发与测试

```powershell
# 单元测试（包含提取器的离线测试）
backend\.venv\Scripts\python.exe -m unittest discover -s backend\tests -q

# 查看参数
backend\.venv\Scripts\python.exe extract_video.py --help
```

真实B站端到端提取需要网络且耗时（取决于视频长度和 CPU），不属于 CI。代码位于：

```text
extract_video.py             根入口
extract-video.bat            Windows 双击入口
backend/videopack/
  source.py                  yt-dlp 探测、音轨/视频流下载、元数据清洗
  transcribe.py              完整 ASR、原始段/词级/置信度
  visuals.py                 PyAV 采样、RapidOCR、屏幕段、关键帧总览图
  report.py                  README/timeline/transcript/manifest 写入
  cli.py                     流程编排、进度、退出码
backend/tests/test_videopack.py
```
