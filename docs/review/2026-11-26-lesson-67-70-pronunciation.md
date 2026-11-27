# 第 67–70 课单词音频待确认项

> **定稿（2026-11-27）**：colin 不做试听裁定，下列待试听 / 待裁定条目一律按当前网页成品定稿，候选不再替换；未选用的候选、改前音频和一次性测量脚本已删除，文中相应路径不再存在。

英文严格 ASR（slow、normal 两档）的口径：去掉大小写和标点后和目标词一致，且不带 `?`。原始片段先截出目标词再识别，截点要落在 ≥0.1 s 的静音里；截点前没有停顿、或者识别出多余音的，换 seed 或改成单词单独一句重新合成。normal 档用临时脚本另外识别（`review_cloned_audio.py --mode final` 只查 slow），结果在各课 `raw/review-normal.json`。识别在 Linux 的 review 环境里跑，Mac 上没有装 faster-whisper。

- 67 课 Volcanoes：12 词。slow 12/12，normal 11/12（Kivu 的 normal 档识别成 `Kīvū`，同一个词带长音符号，正则只认 ASCII 字母才判了不通过）。
- 68 课 Persistent：3 词。slow、normal 都是 3/3。
- 69 课 But not murder!：11 词。slow、normal 都是 10/11，brake 见下表。
- 70 课 Red for danger：16 词。slow、normal 都是 16/16。bow 的读音还要试听确认，见下表。

## 换过 seed 或上下文的词

| 课 | 词 | 英文 | 中文 |
|---|---|---|---|
| 67 | volcano | seed 1067 | — |
| 67 | Kivu | `Kivu.` seed 6702，trim 从 0.70 开始，跳过 0.00–0.04 s 的杂音点（`Lake Kivu.` 4 个 seed 都识别不出来） | — |
| 67 | Congo | `Congo.` seed 5067（`The Congo.` 里 the 和 Congo 之间没有停顿） | seed 2067（覆盖文本，见下一节） |
| 67 | Kituro | `Kituro.` seed 1068（`The volcano: Kituro.` 识别成 Kitturo / Keturo） | — |
| 67 | erupt | seed 3067（默认 seed 识别成 erupts） | — |
| 67 | manage | seed 2067 | seed 1067（默认 seed 识别成「凍死」） |
| 67 | escape | seed 3067 | — |
| 68 | avoid | `avoid.` seed 5068 | — |
| 68 | insist | `insist.` seed 5068（`The verb: insist.` 4 个 seed 都识别成 insists） | — |
| 69 | acquire、confidence | seed 1069 | — |
| 69 | react | `react.` seed 4069 | — |
| 69 | examiner、mournful | — | seed 1069（默认 seed 识别成「名死」「请用词」） |
| 70 | bullfight | `bullfight.` seed 5070 | — |
| 70 | ring | `ring.` seed 5070，trim 从 0.15 开始，跳过 0.00–0.02 s 的杂音点（默认识别成 rings） | — |
| 70 | drunk、bull、apparently、charge、safety | seed 3070 | apparently：seed 1070 |
| 70 | wander | seed 2070 | — |
| 70 | unaware | seed 3070（1070 的 normal 档识别成 `Un-A-W-A-R`，5070 的 slow 档识别成 `Un-Aware`） | 默认 seed，词表错字改正后朗读（见下一节） |
| 70 | bow | `Take a bow: bow.`，默认 seed | — |

所有候选版本和落选原因都记在各课 `pronunciation-review/summary.json` 的 `candidates` 里。

## 中文朗读文本覆盖

配方新加了 `chinese_text` 字段。网页显示的 meaning 仍然是词表原文，下面只改了念出来的文字：

| 课 | 词 | 词表原文（默认朗读） | 实际朗读 |
|---|---|---|---|
| 67 | Congo | 名词，(the～)刚果。 | 名词，刚果。 |
| 67 | erupt | 动词，(火山)喷发。 | 动词，火山喷发。 |
| 62 | authority | 名词，(常用复数)当局。 | 名词，常用复数，当局。 |

70 课 unaware 没有用覆盖，而是直接改了词表：`words/nce_words.json` 和 `words/nce_book2_words.html` 中的「不知道的，示觉察的」改成「不知道的，未觉察的」。按 colin 的裁定，「示觉察」不成词，课文原文是「未觉察」。网页显示的释义和朗读的文字都用改正后的词表，识别结果为「形容詞不知道的未覺察的」。

62 课 authority 只重新合成了这一条中文，seed 沿用原来的 6215，raw 放在新目录里合成。合成后 finalize，过了 validate 和识别（`名詞常用複數當局`），再替换成品；其他 44 段音频的哈希都没变。旧的 raw 移到了 `voices/lesson-57-teacher/lessons/book2-62/pronunciation-review/candidates/authority-zh-6215-before-override/`，新旧哈希记在同目录的 `authority-chinese-override.json`。`raw/review-raw.json` 里 authority 的中文条目，旧版本也挪到了这个目录的 `review-raw-entry.json`，附旧 raw 的哈希；新条目是对新 raw 跑 raw 模式得到的结果，其他条目没动。`book2-62/reproduction-check.json` 是以前的复现记录，没有改。

## 待 colin 试听裁定

| 课 | 词 | 问题 | 现选版本 |
|---|---|---|---|
| 69 | brake | brake 和 break 同音，所有 seed 都识别成 break | 默认 seed 6916，trim [0.995, 1.6]，截点在 0.92–1.07 s 的停顿里 |
| 70 | bow | 要读 /baʊ/（鞠躬），ASR 区分不了 /baʊ/ 和 /bəʊ/ | `Take a bow: bow.` 默认 seed 7026，只截了最后一个 bow |
| 67 | Kivu | slow 档识别正常（kivu）；normal 档识别成 `Kīvū`，是同一个名字 | `Kivu.` seed 6702 |
| 67 | Congo 中文 | 默认 seed 识别成「甘果」，换 seed 后 2067 识别成「剛果」 | 2067 |

中文 ASR 出来的同音字（Kivu「雞五湖」、violently「父辞…巨烈地」、suppose「洞瓷」、react「反映」、brake「殺車」），都算对。

## 70 课

unaware 的中文按改正后的词表合成以后，70 课和其他几课一样走完 finalize、validate、slow/normal 识别和接入。归档的 raw 复现出来字节一致，dist 和 public 也一致。浏览器解码了 70 课全部 49 个新文件（48 段单词音频加整课 WAV）。首词按 slow → meaning → normal 播放，新浏览器默认进入第 70 课，切课会停掉旧声音，刷新后保留选择。中文识别里 drunk「罪悍」、wander「溜打」、matador「鬥牛室」、clumsily 和 sympathetically「父辞」、bow「凍瓷」都是同音字，算对。

## 脚本改动和复现

按 colin 定的方案改了 `scripts/generate_cloned_audio.py` 和 `scripts/validate_lesson_audio.py`：

- 配方可以用 `chinese_text` 覆盖中文朗读文本。被覆盖的请求在 `raw-generation.json` 和 `generation.json` 里带 `chinese_text_override: true` 和 `default_text`。
- `english_text`、`chinese_text` 里写了本课没有的词，直接报错。
- `--recipe` 指向的文件不存在时直接报错。
- validate 会先确认配方的 book、lesson 和本课一致，再按 word+language 逐条核对 `generation.json` 里 `requests` 的 `text`、`chinese_text_override`、`default_text`，同时核对 slow/normal/meaning 片段的文字：有覆盖的按覆盖值，没覆盖的按默认拼法。默认拼法和 generate 用的是同一个函数 `request_texts`。课程 JSON 的 meaning 仍然要和词表逐字一致。

改完后用归档 raw 重新 finalize 了 62–66 课，`validate --compare-approved` 全部字节一致，课程 JSON 和 `generation.json` 也和工作区当前文件完全相同（66 课用的是审核 agent 改过的 trims）。按 codex review 补上 requests 核对后，又在 Mac 上用归档 raw 把 62–70 课全部重新 finalize 了一遍。`validate --compare-approved` 全部通过，`generation.json` 和课程 JSON 也都和工作区文件一致。

## 另外看到的

- `review_cloned_audio.py --mode final` 只查 slow 一档，也不检查 `?`，这次照旧另外补跑（64–65 那份文档提过）。
- 62 课全课 final 识别里，smoke 的 slow 档识别成 `SMALL`。这次没有改 62 课的英文，这个问题在 `2026-11-26-lesson-62-66-audio-audit.md` 的范围里。
