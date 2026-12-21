# 视频内容提取器

> 给一个视频链接，在本机生成一份**尽量少丢信息的原始内容档案**：完整语音转写（词级时间/置信度） + 关键屏幕画面 + 屏幕 OCR + **B站接口返回的全部弹幕原文与原始 protobuf** + 元数据 + 默认保留原始音视频流。
>
> 它**不做摘要**。摘要会压缩掉细节和语境；这个工具先把“原材料”尽量完整地留下来，把“总结”留给你或后续步骤单独做。

## 为什么不是“一键总结”

摘要通常只保留一条主线，容易丢掉例子、限定条件、语气里的犹豫、说话者临时插入的小提醒、画面里悄悄变化的一张图，以及弹幕里成片的现场反应。这些细节在只读总结时看不见，就像从简介里了解一本书和真正翻开书是两回事。

这个工具的设计原则是 **“原始层不加工；加工层可追溯，并如实标注损失”**：

| 层 | 内容 | 是否压缩/筛选 |
| --- | --- | --- |
| **原始证据** | `media/` 下载到的原始音轨与视频流；`raw/danmaku/seg_*.bin` 原始 protobuf；`raw/transcript.json` 原始语音段/逐词概率；`raw/ocr_frames.json` OCR 原始框与分数；`raw/bilibili_view.json` | 不重新编码、不按关键词/热度筛选、不省略词 |
| **可读整理** | `transcript.md` 把词级结果排成短句；`timeline.md` 并排显示语音与屏幕文字；`danmaku.md` 按出现时间展示全部已取得弹幕；`screen-text.md` 把相似屏幕合并展示 | 只调整排版与阅读顺序；原始数据仍可回查；低置信词标 ⚠ |
| **可交付衍生** | `manifest.json` 的参数、覆盖率、数量差、文件哈希 | 记录来源与范围，不隐藏缺口 |
| **刻意不生成** | 自动摘要、观点结论、情绪提炼、鸡汤化解读 | 不替用户做。需要时再在原始包上另行生成 |

### 关于“全部弹幕”

- 对B站普通视频，本工具会按 6 分钟一个分段请求 B站播放器同款的 protobuf 弹幕接口，**保存接口返回的每一条**；不按热度排序、不采样、不筛关键词。每条都保留 `progress`（毫秒）、显示模式、颜色、字号、发送时间、权重、`dmid`、原文等字段。
- `raw/danmaku/seg_*.bin` 保存接口原始字节（可复核），`danmaku.jsonl` 是逐条解析后的完整字段，`danmaku.md` 是便于阅读的全文列表。
- **重要边界**：B站对未登录请求的热门视频可能只返回当前弹幕池的一部分（文档也说明这一点）。工具不会假装拿到全部：`manifest.json → danmaku` 会同时记录 `uniqueCount`（实际保存）、`apiReportedCount`（当前分P接口声明数）、`apiCountShortfall`（差额）、`videoStatDanmakuAllParts`（整条稿件的统计数，可能合计所有分P）以及分段请求是否全部成功。若存在差额，说明还有未取得的历史/受限弹幕，而不是本工具主动省略。
- 可选的 `BILI_SESSDATA` 环境变量可尝试提高覆盖（仅读环境变量，不写入内容包或日志；登录态效果本工具未实测，且仍受接口上限影响）；本工具不做按日期回溯历史快照，也不保证能拿到已被删除或超出接口上限的全部历史弹幕。真要做“历史全弹幕考古”，需要专门的历史回溯爬取。
- 不按字段过滤的另一个结果：空文本、重复文本、表情弹幕等只要在接口返回中出现也会保留；只对完全相同的 `dmid` 去重并记录重复数。

## 快速开始

在仓库根目录运行：

```powershell
# 后端依赖和语音模型（已有字幕环境的可跳过）
powershell -ExecutionPolicy Bypass -File scripts\setup-backend.ps1

# 选装：关键帧抽取 + OCR 的依赖
powershell -ExecutionPolicy Bypass -File scripts\setup-extractor.ps1

# 开始提取（默认：全量语音 + 关键帧/OCR + 全部弹幕 + 保留原始音视频流）
backend\.venv\Scripts\python.exe extract_video.py "https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64"
```

也可以直接双击 **`extract-video.bat`**，在提示 `请输入视频链接（粘贴后回车）:` 后粘贴链接并回车。完成后会自动打开输出文件夹。使用提取器**不需要**先启动字幕后端服务。

默认输出到 `outputs/<视频ID>/`；如果该文件夹已有内容，会自动创建 `_2`、`_3` 后缀，不会覆盖旧的提取包。也可以用 `--out 目录` 指定新目录（该目录必须不存在或为空）。

### 常用选项

```text
extract_video.py URL [选项]

--language zh|auto|en|ja|ko   语音识别语言，默认 zh
--no-visual                    只提取语音/弹幕/元数据（不下载视频流用于抽帧与 OCR）
--no-ocr                       仍保存关键帧，但跳过 OCR
--no-danmaku                   不获取弹幕（默认获取全部接口返回条目）
--no-media                     不在输出包中保留原始音视频流（省空间；默认保留）
--keep-media                   兼容旧命令：显式保留原始音视频（现在默认已保留）
--video-height 720             下载的视频流最大高度；也是保留的视频流高度上限，小字可试 1080
--max-frames 60                最多保留多少张关键帧
--sample-interval 1.0          画面检测采样间隔（秒）
--max-gap 16                   画面无变化时，至少多久保存一帧（秒）
--scene-threshold 0.015        画面变化阈值；越小越敏感、帧越多
--out 目录                     自定义输出目录
--open                         完成后打开输出文件夹（bat 默认加）
--model 路径或名称             换用其它本机 faster-whisper 模型
--threads N                    覆盖 CPU 线程数
```

只想要全文转写、不下载画面：`--no-visual`（弹幕和音频仍会保存）。只想快速看文字、不存大文件：再加 `--no-media`。要从热门视频尝试多拿弹幕：在启动命令的同一个终端先设置 `set BILI_SESSDATA=你的SESSDATA` 再运行；不要把该值发到公开仓库或截图里。

## 一个真实运行例子（本机，2026-12-21）

链接：`https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64`（某B站公开课程 01:16 的分P），默认参数：

| 项目 | 结果 |
| --- | --- |
| 输出包 | 25 个文件，约 4.09 MB（其中保留的音频 1.27 MB、720p 视频流 1.56 MB） |
| 语音 | 21 个原始语音段 → 29 条带时间的短字幕 |
| 语音覆盖 | 首句在 0 秒，末句结束于 01:15 / 全长 01:16（99.5%） |
| 低置信标记 | 5 个原始语音段被标出（avg_logprob < -0.8，或存在词概率 < 0.2；例如把 load balancer 识别成 loadable 的片段） |
| 关键帧 | 8 张代表画面（720p 视频流采样，1 秒间隔检测变化） |
| 屏幕文字 | RapidOCR 得到 3 个独立屏幕段（Typora 教程页面及中途弹出的截图工具） |
| B站弹幕 | 接口返回 4 条，去重后保存 4 条；当前分P接口声明 4 条（覆盖 100%）。原始 protobuf 585 字节；整条稿件统计 2017 条（含所有分P） |
| 原始媒体 | `media/audio.m4a`、`media/video.mp4`（下载流不重编码；视频为默认 ≤720p 档，不是高码率母带） |
| 摘要 | 没有生成 |

同一接口对非常热门的视频会有数量上限：例如另一个测试视频的稿件统计弹幕为 153,384 条，匿名请求中当前分P接口声明 2,000 条、实际分段返回 1,405 条——这个差额会如实写进 `manifest.json`，不会用抽样或摘要冒充全部。

## 输出包结构

```text
outputs/<视频ID>/
├── README.md              本包说明：阅读顺序、视频信息、提取范围与缺失项
├── timeline.md            ⭐ 同步时间线：屏幕文字与语音按时间排列
├── danmaku.md             接口返回的全部弹幕，按出现时间排列的原文
├── danmaku.jsonl          全部弹幕完整字段（每行一条，含颜色/模式/发送时间/权重等）
├── screen-text.md         独立屏幕段：OCR 文字 + 对应关键帧图片
├── transcript.md          完整语音转写：逐句带时间；低置信标 ⚠
├── transcript.srt/.vtt    标准字幕（SRT / WebVTT）
├── metadata.json          视频元数据（标题、作者、简介、标签等）
├── manifest.json          参数、覆盖率、弹幕数量差、文件清单与 SHA-256
├── media/                 默认保留：audio.m4a、video.mp4（下载到的原始流，不重编码）
├── frames/
│   ├── frame_0001_0000.02s.jpg ...
│   └── contact_sheet.jpg  所有关键帧的带时间总览图
└── raw/
    ├── transcript.json    原始语音段、逐词时间/概率、avgLogprob、短句
    ├── ocr_frames.json    每张关键帧的 OCR 文本框/分数、屏幕分段结果
    ├── bilibili_view.json B站稿件/分P/统计元数据原样 JSON
    └── danmaku/
        ├── view.bin       DmWebViewReply 原始 protobuf（分段配置/接口声明计数）
        ├── seg_0001.bin   DmSegMobileReply 原始 protobuf 分段原字节
        └── special_*.bin  若视频有代码/BAS 特殊弹幕包则原样保留
```

`--no-media` 时不生成 `media/`；`--no-visual` 时不生成关键帧和 OCR；`--no-danmaku` 时不请求弹幕接口（包内会记录已跳过）。

## 它是怎么工作的

1. **元数据 + 弹幕**：先请求B站稿件信息并解析当前分P的 cid；然后请求 `x/v2/dm/web/view`（拿分段配置/接口声明数量/特殊弹幕包）并按每 6 分钟一段请求 `x/v2/dm/web/seg.so`，保存每段原始 protobuf 字节，解析每条 `DanmakuElem`。对非B站链接只跳过弹幕。
2. **音轨/视频流**：`yt-dlp` 下载当前单个视频（或当前分P）的最佳音轨；画面提取时下载一个 ≤ `--video-height` 的视频流。默认两份流都原样保留到 `media/`（不做格式转换/重编码，临时目录随后清理）。
3. **语音**：本机 `faster-whisper`（CPU int8）启用 VAD 与 word timestamps；每个原始语音段、逐词时间和概率都保存到 `raw/transcript.json`，短句由 `captioner.py` 排版而来。
4. **画面**：`PyAV` 解码视频流，每秒取样一次并与上一张保留画面比较；变化超过阈值或达到 `--max-gap` 时保存一张 JPEG，超过上限时保留变化最大的帧和首尾帧；并生成带时间标签的 `contact_sheet.jpg`。
5. **OCR**：本机 `RapidOCR` 对每张关键帧做文字识别，保存每个文本框/分数；按行聚合，类似的连续屏幕合并展示，但所有帧的原始 OCR 结果都在 `raw/ocr_frames.json`。
6. **报告与校验**：`manifest.json` 汇总设置、覆盖率、低置信段、弹幕数量差、接口错误和每个文件的 SHA-256；`README.md` 明确列出“未提取/无法保证”的部分。

## 它是怎么保证透明的

- 所有短句都能追溯到 `raw/transcript.json` 的原始段和词级时间；低置信会标 `⚠`。
- 所有屏幕文字都能追溯到 `raw/ocr_frames.json` 和 `frames/*.jpg`；图像永远保留原貌。
- 所有弹幕都保存在 `danmaku.jsonl`，并保留 `raw/danmaku/seg_*.bin` 的原始 protobuf 字节作为最终证据。
- 如果 B站接口失败、分段缺失、OCR 失败、无法获取某些视频流，`warnings` / `ocrError` / `failedSegments` 里会明说，而不是悄悄省略。
- 全量转写/弹幕/OCR 都是原始数据层；后续如果把这些文本交给大模型做摘要，请保留本包时间戳并回到原视频核对关键片段。

## 它仍然不是视频本身

- 语音是机器转写，不是人工逐字校对；专业术语、同音词可能出错。
- 关键帧是**抽样**不是逐帧视频；连续动画、表情、动作过程、音乐与现场感不在文本或这 8 张图里。要保留全部画面请直接保留原视频（`media/video.mp4` 只是默认 ≤720p 的下载流；更高码率需自行设置/获取）。
- OCR 是机器识别，多栏排版可能把左右栏混在一行，复杂公式/图表可能读乱；以原图为准。
- 弹幕受B站接口上限/登录态影响；工具保存“接口返回的全部”并如实标差额，不保证历史全量。真实历史回溯抓取不在本工具范围内。
- 元数据/统计可能随时间变化，生成时间写在 `manifest.json`。
- 仅 Windows 脚本实测；yt-dlp 支持的其它站点只走通用路径，未逐一验证（弹幕只支持B站普通视频）。
- 输出包包含原视频的完整转写、弹幕原文、截图与默认媒体，可能受原视频版权、平台条款和隐私约束；公开分享前请确认许可。`outputs/` 与 `backend/data/` 都被 `.gitignore` 排除，不会随仓库上传。

## 环境与依赖

基础后端依赖见 `backend/requirements.txt`。提取器的额外依赖固定于 `requirements-extract.txt`：

- `rapidocr-onnxruntime==1.4.4`（Apache-2.0，自带 OCR ONNX 模型）
- 传递依赖 `opencv-python`（Apache-2.0）、`Pillow`（MIT-CMU）、`Shapely`（BSD-3-Clause）、`pyclipper`（MIT）、`six`（MIT）等

`PyAV`、`numpy`、`yt-dlp` 已来自基础后端；弹幕解析只用 Python 标准库，不依赖第三方 protobuf 包。`--no-visual` 时可以不安装 OCR 依赖。

## 开发与测试

```powershell
# 全部离线测试 + 弹幕解码/渲染测试（24 项，需要后端用于 7 项 Origin 检查时才全部通过）
backend\.venv\Scripts\python.exe -m unittest discover -s backend\tests -q

# 查看参数
backend\.venv\Scripts\python.exe extract_video.py --help
```

真实B站端到端提取需要网络且耗时（取决于长度/CPU），不属于 CI。代码位于：

```text
extract_video.py             根入口
extract-video.bat            Windows 双击入口
backend/videopack/
  source.py                  yt-dlp 探测、音轨/视频流下载、元数据清洗
  transcribe.py              完整 ASR、原始段/词级置信度
  visuals.py                 PyAV 采样、RapidOCR、屏幕段、关键帧总览图
  danmaku.py                 B站弹幕 protobuf 解析、分段拉取、原样保存、JSONL/MD
  report.py                  README/timeline/transcript/manifest 写入
  cli.py                     流程编排、进度、退出码
backend/tests/test_videopack.py
```
