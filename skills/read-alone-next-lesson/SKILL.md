---
name: read-alone-next-lesson
description: 复用固定音色，生成新概念第一、二册单词跟读视频；只保留最终 MP4 和有效配置。
---

# 课程视频生成

项目根目录为本技能 `skills/` 的父目录。只处理用户指定课号；册号未给出时先根据上下文确认。每课一个 1920×1080、25 fps、H.264 / yuv420p、AAC 48 kHz 的 MP4。

## 环境与入口

- Debian：`/home/colin/read-alone`；Mac：`/Volumes/SSD/Projects/project/read-alone`，SSH `easydish-mac`。
- Mac 声音工具：`/Volumes/SSD/Projects/.tools/read-alone-voice/`，`venv` 合成，`review-venv` 做 ASR / 音素检查，`models/` 保存 Qwen3、Whisper 和音素模型。
- 视频工具：`/Volumes/SSD/Projects/.tools/read-alone-video/`；配置在 `record_book_video.sh`。
- Mac 命令及 SSH 远端设置 `TMPDIR`、`TMP`、`TEMP` 为 `/Volumes/SSD/Developer/tmp/`，任务目录用 `mktemp -d` 创建。
- 固定音色由 `voices/selection.json` 选择，直接加载 `voice-prompt.npz`。模型、运行时、缓存哈希须匹配；不重新提取音色。

```bash
npm ci
npm run video -- --book 1 --lessons 1-5
npm run video -- --book 2 --lessons 61-70
```

入口会复制必要文件到独立临时工作区，批量生成音频、验证、录制视频。成功后清理工作区。正式输出仅在 Mac `/Volumes/SSD/视屏/新概念第一册/第NNN课.mp4` 或 `新概念第二册/第NNN课.mp4`；不复制到 Debian。

## 生成与修正

1. 从 `words/nce_words.json` 读取完整词表，核对词性、释义和音标；`recipes/` 保存最终有效文字、seed 和发音规则。课名缺少已核对的原文时使用 `Lesson N`。
2. 合成与候选筛选由 `batch_lesson_audio.py` 执行。判不过的词在本任务临时目录处理：改上下文、分语言 seed 或静音截点，再用 `rework_lesson.py` / `generate_cloned_audio.py` 重做。两档英文和中文都要检查；不要以识别出拼写代替发音检查。
3. 英文按 0.72、0.86 两档慢读，中文为 1.0，单词 WAV 为 24 kHz 单声道 PCM16。顺序：第一遍英文、中文、2.2 秒跟读、第二遍英文、2.2 秒跟读。
4. 运行 `validate_lesson_audio.py`、`review_cloned_audio.py`、`review_phonemes.py` 核对词表、音素、中文拼音、起音、词尾、哈希和播放顺序。固定校准输入在 `calibration/`，读取时核对音频与音色缓存哈希。
5. `record_book_video.sh` 构建跟读页面，通过 `record-lesson.mjs` 捕获实际播放，再由 `assemble-video.py` 对齐源音频。检查完整一轮、每词 3 段、课尾留白、首中末画面可读，音画误差不超过 80 ms。
6. 最终视频通过检查后，删除任务目录中的所有音频、截图、日志和检查报告。项目只更新必要的最终配方；不保存 review、Claude 对话或审核历史。

## 判定要求

同音词只按声明的音标与来源处理；复合词需连续发音。目标音素通常须领先易混音至少 1 nat，中文带调拼音逐音节一致。保留完整首尾，不接受多读、漏读或明显非语音杂音。固定声学校准和已批准的 CTC 失效方向由脚本核验；改变这些输入时需重新验证，不能直接放宽阈值。

代码检查：`npm test`、`npm run build`。Python 测试使用声音工具的检查环境；模型依赖测试设置 `PHONEME_MODEL`、`ASR_MODEL` 和 `READ_ALONE_FFMPEG`，所有测试数据与输出放临时目录。
