# 第 62–66 课单词音频复核

> **定稿（2026-11-27）**：colin 不做试听裁定，下列待试听 / 待裁定条目一律按当前网页成品定稿，候选不再替换；未选用的候选、改前音频和一次性测量脚本已删除，文中相应路径不再存在。

## 口径

- ASR 用 faster-whisper small（int8、CPU、单线程、beam 3、不开 VAD），在 Mac 临时 venv 里跑，产品依赖没动。英文 slow、normal 两档都查：去掉大小写和标点后要和目标词完全一致，并且不能带 `?`。中文 meaning 看词性和释义，同音字不算错。
- 波形：10 ms / 5 ms 帧 RMS、3.5 kHz 以上的高频能量、Praat f0。逐词核对 raw 里 trim 起点前后有没有静音间隙，以及成品首尾的分段情况。
- 全部识别结果（改动前，62–66 课）：`voices/lesson-57-teacher/lessons/book2-66/pronunciation-review/audit-asr-62-66-before-2026-11-26.json`。66 课改完后的结果在同目录 `final-asr-2026-11-26.json`，脚本是同目录的 `audit_asr.py`。

## 第 66 课

### 已纠正（只改 trims，raw 和 seed 都不变）

| 词 | trim 旧 → 新 | 原因 | 复查 |
|---|---|---|---|
| damage | `[0.975, 1.84]` → `[1.21, 1.84]` | raw 1.14–1.19 s 有一小段和词分开的浊音杂音（f0 166→141 Hz，约 −20 dB），接着 1.20–1.245 s 是静音，1.25 s 才是 /d/ 除阻。成品 slow 开头因此先有约 80 ms 的「嗯」，再空 70 ms 才进词。新起点落在这段静音里 | slow `Damage`、normal `Damage.`；首段只剩 /d/ 除阻 |
| beeswax | `[0.9, 2.0]` → `[1.0, 2.0]` | 「noun: beeswax」之间没停顿。raw 0.90–0.96 s 是 noun 的鼻音尾巴，f0 223→195 Hz，和 noun 连着；旧成品 slow 开头有约 0.27 s 的浊音哼声（−11 dB）。新起点切掉了 noun 的尾巴，保留 1.00–1.075 s 的 /b/ 前浊音 | slow、normal 都识别成 `beeswax.`（旧 normal 是 `Bees Wax.`）；slow 开头的哼声从约 0.27 s 缩到约 0.14 s |

- seed 都没换：damage en 6608，beeswax en 6638。配方 `book2-66.json` 不变。
- 重新 finalize 了整课，只有 damage、beeswax 的 slow / normal 4 段，以及整课 WAV 和 `generation.json` 变了；其余 56 段和旧成品逐字节一致，课程 JSON 也一样。
- beeswax 我还试过单独一句 `beeswax.` 重新合成，seed 6638、1066–8066 共 8 版，候选放在 `book2-66/pronunciation-review/candidates/beeswax-<seed>/`。这几版 raw 都没有前浊音，但过完 finalize 后基本被识别成 `Peace Wax` / `Beast Wax` / `Be Swax`。只有 2066 两档都对上，可它本身也带一段分离的前浊音。所以最后没换输入。另外，beeswax 起点要是切到 1.075（把前浊音全去掉），slow 会被识别成 `These Wax`。

### 复核结论（未改）

- 英文精确匹配：slow 19/20，normal 18/20，没有 `?`。没对上的有三处，都不算问题：bee 两档都识别成 `B`（同音 /biː/）；Lancaster 的 normal 被拆成 `Lang Caster`（slow 是完整的 `Lancaster`，三个音节都在）。原 summary 里写的「normal 18/20」是 bee 加 beeswax 两处，那份是在 Linux 上识别的。Mac 上识别，旧 Lancaster normal 就是 `Lang Caster`，旧 beeswax normal 是 `Bees Wax.`。
- survey：名词，重音在第一音节。第一个元音比第二个响（slow RMS 0.23 对 0.17）、更长（约 0.22 s 对 0.07 s），音高也更高（185→158 Hz 对 150→103 Hz），句末是降调。
- Pacific：起音是 /p/ 送气，前面是静音，干净。词尾 /k/ 闭塞约 180 ms 后有除阻。末音节「-fic」又短又弱（比重读音节低约 8 dB），f0 自动测出来是 300 Hz 左右、比重读音节还高，但谐波很乱，判断不了是真上扬还是倍频误判。见下表。
- enthusiast：起音干净，重音在第二音节（-thu- 最响，185→204 Hz），词尾 s 和 t 除阻都在。
- Lancaster：词尾 -ter 完整。/l/ 前 15 ms 有一个 10 ms 的低频小凸起（约 −14 dB），没改，见下表。
- 中文：20 条 meaning 的文本都是按 `words/nce_words.json` 的词性和释义生成的，ASR 结果和文字一致，或者只差同音字（烘炸雞、禅海、封、封房、瘋辣）。package「把…打包」读成「把」、停约 0.3 s、再「打包」，省略号没有被念出来，也没有漏字，不过「打」偏弱。
- beeswax 成品的峰值只有 0.53，比其他词低约 3.8 dB：raw 本身就小，增益被 profile 的 `max_gain` 5.0 封顶了。改 trim 前就是这样。

## 第 62–65 课

### 62 课

| 词 | 异常 | 和已有记录的关系 |
|---|---|---|
| smoke | slow 识别成 `SMALL`；中文「名词」识别成「鸣死」 | 已在 2026-11-05 文档的待裁定清单（/k/ 没除阻） |
| blacken | slow 识别成 `Blacken?`；词首 0.08–0.13 s 有杂音点，后面跟着空白 | 已在待裁定清单 |
| threaten、grass-seed、quantity | 词首有杂音点，后面跟着 0.2–0.7 s 空白 | 已在待裁定清单（建议的新 trim 起点见那份文档） |
| authority | 中文念的是「名词，常用复数，当局」，括号里的用法说明被念出来了 | 新发现。文本来自词表，脚本不支持改中文文本 |
| grass-seed、root、blacken | 中文识别成「曹子」「跟」「發案」 | 同音字，不算错 |

### 63 课

英文 12 段全部对上，中文 6 条也都对。admire 的 trim 起点 0.66 落在「verb」的尾巴里：raw 0.66–0.77 s 是 verb 的浊音尾，0.78–0.94 s 静音，0.95 s 才进 admire。所以成品 slow 开头先有一段约 −5 dB 的「-erb」，空约 0.23 s，再出词。这条已经在 2026-11-05 文档的待裁定清单里（admire）；只改 trims 的话，可以把起点放到 0.90 前后的静音里，这次没改。

### 64 课

英文 26 段全部对上。中文：ventilate、connect 的「动词」识别成「冻死」（已在 2026-11-06 的待裁定清单）；officially 的「副词」识别成「復辞」、chimney 识别成「烟葱」，都是同音。

### 65 课

ought 两档都是 `art`，weigh 两档都是 `way`，都在 2026-11-06 的待裁定清单里，没有新的异常。中文 versus 的「介词」识别成「戒詞」，同音。

### ought 补充证据（没替换成品）

候选在 `book2-65/pronunciation-review/candidates/ought-<提示>-<seed>/`，每个目录里有 raw、`recipe.json`、`raw-generation.json`、`review-raw.json`，还有一段按词级时间戳粗切的 `preview-ought.wav`，供试听，没走 finalize。汇总在 `candidates/ought-context-check.json`。

| 提示 | seed | 整句 ASR | 单独切出 ought 后 ASR | ought 降幅 |
|---|---|---|---|---|
| `The modal verb: ought.` | 6512 | The modal verb ought. | art. | 6.3 st |
| 同上 | 1065 | The modal verb ought. | odd. | 9.0 st |
| 同上 | 2065 | the modal verb ought. | I | 1.1 st |
| `ought, ought.`（取第二个） | 6512 | Aught, ought | out. | 0.1 st |
| 同上 | 1065 | art, art. | odd | 5.3 st |
| 同上 | 2065 | art, ought. | art. | 3.0 st |
| `You ought to.` | 6512 / 1065 / 2065 | You ought to. | I / 空 / I | 都 < 0.5 st |

只要有上下文，ASR 都能认出 ought；单独切出来以后一个都认不出。`You ought to.` 里的 ought 只有 0.3 s 左右，又跟后面的 to 连读、往上扬，不适合截取。比较值得听的是 `The modal verb: ought.` 的 1065 和 6512 两版，都是降调。

## 等 colin 试听拍板

| 课 | 词 | 问题 | 现状 | 可试听 |
|---|---|---|---|---|
| 66 | beeswax | 新成品 slow 开头还有约 0.14 s 的 /b/ 前浊音（−12 dB），去掉的话 ASR 就听成 These / Peace | 已换成 trim `[1.0, 2.0]` | 成品；`candidates/beeswax-1066`（没有前浊音，ASR 识别成 Peace Wax）、`beeswax-2066` |
| 66 | Pacific | 末音节「-fic」又短又弱，f0 是不是上扬测不准 | 没改 | 成品 slow / normal |
| 66 | Lancaster | /l/ 前有个 10 ms 的低频小凸起 | 没改；要去掉的话，trim 起点从 1.125 改到 1.17 | 成品 slow |
| 66 | package 中文 | 「把…打包」读成「把 / 停 0.3 s / 打包」，「打」偏弱 | 没改；脚本不支持改中文文本 | 成品 meaning |
| 62 | authority 中文 | 「(常用复数)」被念了出来 | 没改；同上 | 成品 meaning |
| 63 | admire | 开头带了「verb」的尾巴 | 没改（已在 11-05 清单）；只改 trim 的话可以改成 `[0.90, 1.68]` | 成品 slow |
| 65 | ought | 见上节 | 没改 | `candidates/ought-*` |

## 脚本问题（没改脚本）

- `review_cloned_audio.py` 的 final 模式只查 slow，不查 normal，也不查 `?`（11-06 文档已经记过，现在还是这样）。raw 模式给出的建议截取区间，终点一律取到 raw 结尾，目标词不在句末时（比如 `You ought to.`）会把后面的词也带进来。
- `generate_cloned_audio.py` finalize 的时候会把临时文件 `processed.wav` 写进 `--raw-dir`，直接指向归档目录会弄脏归档。这次是复制到临时目录里跑的。
- `--synthesize-only --only` 写出的 `raw-generation.json` 只有部分请求，这个目录没法直接拿去 finalize。要在一个放齐全部 raw 的目录里，不加 `--only` 再跑一次 synthesize-only，生成完整清单（已有的文件会复用）。流程文档里没写这一步。
- 中文文本固定由 `词性，释义。` 拼出来，配方只能改 seed，改不了文本。所以 package、authority 这类没法单独调。
- 同一个音频在 Linux 和 Mac 上用 faster-whisper int8 识别，结果会不一样（66 课的 Lancaster normal、bomber 和 wreck 的中文）。验收数字要注明是在哪台机器上跑的。
- Mac 的 `~/.cache/read-alone/whisper` 现在已经有 small 模型了，但生成用的 venv 里没装 faster-whisper，这次是在任务临时 venv 里装的。

## 测试

- Mac：`npm test` 20/20 通过，`npm run build` 通过。
- `validate_lesson_audio.py`：public 和 Mac 上的 `dist/` 都校验通过，dist 和新的 `generation.json` 一致，整课 177.25 s。
- 浏览器：Playwright Chromium 153 headless，用静态服务挂 dist 的副本，第 66 课 61 个文件（60 段加整课 WAV）全部解码成功，都是 24 kHz，页面没有报错。结果在 `book2-66/browser-decode-2026-11-26.json`。这次没有重测切课停止旧声音和选课记忆，播放逻辑没有改。
