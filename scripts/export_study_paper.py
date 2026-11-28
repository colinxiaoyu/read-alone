#!/usr/bin/env python3
"""Export separate student and teacher HTML from an immutable paper definition."""
import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; color: #171717; background: #eee; font-family: Arial, "Droid Sans Fallback", "Microsoft YaHei", sans-serif; font-size: 11.5pt; line-height: 1.65; }
.page { width: 210mm; height: 297mm; padding: 13mm 16mm 12mm; background: white; margin: 6mm auto; display: flex; flex-direction: column; break-after: page; }
.page:last-child { break-after: auto; }
h1 { font-size: 20pt; line-height: 1.3; margin: 0 0 4mm; letter-spacing: .3mm; }
h2 { font-size: 12pt; margin: 0; }
.meta, .guide { font-size: 10pt; margin: 1mm 0; }
.top { border-bottom: 1.5px solid #222; padding-bottom: 4mm; margin-bottom: 4mm; }
.continued { font-size: 15pt; }
.question { break-inside: avoid; margin-bottom: 3mm; }
.prompt { margin: 0; white-space: pre-line; }
.number { font-weight: bold; margin-right: 2mm; }
.work { border-bottom: 1px solid #ddd; }
.footer { margin-top: auto; padding-top: 3mm; font-size: 9pt; color: #444; }
.page-no { display: flex; justify-content: space-between; border-top: 1px solid #aaa; padding-top: 2mm; }
.teacher { font-size: 10pt; line-height: 1.5; }
.footer p { margin: 1mm 0; line-height: 1.5; }
.teacher .question { margin-bottom: 5mm; }
.teacher p { margin: 1mm 0; }
.teacher .answer { font-weight: bold; font-size: 11pt; }
.teacher .diagnosis { color: #333; }
.teacher .refs { font-size: 9pt; color: #555; }
@media print { body { background: white; } .page { margin: 0; } }
"""
def esc(text):
    return html.escape(str(text))

def export(paper):
    ident = paper["id"]
    out = ROOT / "docs/试卷/导出"
    out.mkdir(parents=True, exist_ok=True)
    student_guide = paper.get("studentGuide", ['先自己做，用笔作答，不用橡皮。改答案时划一道线，保留原答案；不会的先跳过。', '继续完成下面的题目，保留你的列式和想法。'])
    teacher_guide = paper.get("teacherGuide", ['先独立作答；提示过的题单独记录，保留首次答案。原题或同日变式答对仅记当次表现。', '按过程分析错误；空题、猜对、提示后答对分别记录。不要仅凭本卷升级为稳定掌握。'])
    time_note = paper.get("studentTimeNote", "约 20～25 分钟（不限时）")
    for guide in (student_guide, teacher_guide):
        if not (isinstance(guide, list) and len(guide) == 2 and all(isinstance(g, str) for g in guide)):
            raise ValueError(f"{ident}: studentGuide/teacherGuide 必须是两项字符串数组")
    if not isinstance(time_note, str):
        raise ValueError(f"{ident}: studentTimeNote 必须是字符串")
    reading_key = paper.get("readingKey")
    if reading_key is not None and not (isinstance(reading_key, list) and all(isinstance(k, str) for k in reading_key)):
        raise ValueError(f"{ident}: readingKey 必须是字符串数组")
    student_page_of = {q["id"]: q["page"] for q in paper["questions"]}
    teacher_page_of = {q["id"]: q.get("teacherPage", q["page"]) for q in paper["questions"]}
    if set(student_page_of.values()) != {1, 2}:
        raise ValueError(f"{ident}: 学生卷题目 page 只能且必须覆盖 1、2")
    teacher_pages = max(teacher_page_of.values())
    if set(teacher_page_of.values()) != set(range(1, teacher_pages + 1)):
        raise ValueError(f"{ident}: 教师用 teacherPage 必须从 1 连续编号")
    for teacher, suffix in [(False, "学生卷"), (True, "教师用")]:
        page_of = teacher_page_of if teacher else student_page_of
        total = teacher_pages if teacher else 2
        pages = []
        for page in range(1, total + 1):
            header = f'<h1 class="{"" if page == 1 else "continued"}">{esc(paper["title"])}{" · 教师用" if teacher else ""}</h1>'
            if teacher:
                if page <= 2:
                    header += f'<p class="guide">{esc(teacher_guide[page - 1])}</p>'
            elif page == 1:
                header += f'<p class="meta">姓名：____________　日期：____________　{esc(time_note)}</p><p class="guide">{esc(student_guide[0])}</p>'
            else:
                header += f'<p class="guide">{esc(student_guide[1])}</p>'
            questions = []
            for q in paper["questions"]:
                if page_of[q["id"]] != page:
                    continue
                number = q["id"][1:]
                prompt = esc(q["prompt"].replace("\\n", "\n"))
                if teacher:
                    body = f'<h2>第 {number} 题</h2><p class="answer">{esc(q["answer"])}</p><p>{esc(q["working"])}</p><p class="diagnosis">观察：{esc(q["diagnosis"])}</p><p class="refs">来源：{esc("、".join(q["sourceIds"]))}；{esc(q["form"])}。</p>'
                    if q.get("nextAction"):
                        body += f'<p>后续：{esc(q["nextAction"])}</p>'
                else:
                    body = f'<p class="prompt"><span class="number">{number}.</span>{prompt}</p><div class="work" style="height:{q["space"]}mm" aria-label="演算与作答区"></div>'
                questions.append(f'<article class="question" data-question="{q["id"]}">{body}</article>')
            if teacher and page == total and reading_key:
                items = "".join(f"<li>{esc(k)}</li>" for k in reading_key)
                questions.append(f'<article class="question reading-key"><h2>读卷要点</h2><ul style="margin:1mm 0;padding-left:5mm">{items}</ul></article>')
            note = ''
            if page == total:
                note = '<p>开始：________　结束：________　实际用时：_____ 分钟<br>家长记录（如有）：帮助过的题号与内容：________________________________<br>________________________________________________________________</p>' if not teacher else '<p>反馈保留每个小问的首次答案、修改、演算与帮助内容。可记录开始、结束和实际用时；家长提供作答照片即可，助手负责结构化。下一轮按最先出错的步骤安排少量补习与延迟复测。</p>'
            footer = f'<footer class="footer">{note}<div class="page-no"><span>{esc(ident)} · v{paper["version"]} · {suffix}</span><span>{page} / {total}</span></div></footer>'
            pages.append(f'<section class="page{" teacher" if teacher else ""}"><header class="top">{header}</header><main>{"".join(questions)}</main>{footer}</section>')
        doc = f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{esc(ident)} · {suffix}</title><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'
        (out / f"{ident}-{suffix}.html").write_text(doc)
        print(out / f"{ident}-{suffix}.html")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper_id")
    args = parser.parse_args()
    path = ROOT / "docs/学习档案/试卷记录" / f"{args.paper_id}.json"
    if path.parent.resolve() != (ROOT / "docs/学习档案/试卷记录").resolve():
        parser.error("paper_id 必须是试卷编号")
    export(json.loads(path.read_text()))
