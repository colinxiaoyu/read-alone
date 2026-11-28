#!/usr/bin/env python3
"""Read-only intake scan and deterministic rendering of the local study ledger."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/学习档案"
INBOXES = [ROOT / "docs/试卷", ROOT / "docs/照片"]

def read(name):
    return json.loads((ARCHIVE / name).read_text())

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def scan():
    sources = read("图片处理记录.json")["sources"]
    known = {s["sha256"]: s for s in sources}
    rows = []
    for path in sorted(p for inbox in INBOXES for p in inbox.rglob("*")):
        if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".heic", ".webp"} or not path.is_file():
            continue
        found = known.get(digest(path))
        rows.append({"file": str(path.relative_to(ROOT)), "status": "已归档的相同内容" if found else "新图片", "sourceId": found["id"] if found else None})
    print(json.dumps(rows, ensure_ascii=False, indent=2))

def render():
    data = read("题目档案.json")
    sources = {s["id"]: s for s in read("图片处理记录.json")["sources"]}
    labels = {"observed-error": "可辨的错误答案或过程", "observed-correct": "可见结果正确", "unverified-response": "原作答待核", "ambiguous-item": "题目条件待核", "marked-error-answer-illegible": "有判错痕迹，原答案不明", "process-error-sequence-unknown": "可见过程错误，订正先后不明", "marked-correct-unverified": "照片标为正确，条件不足以复核", "unmarked-discrepancy": "未判错但核对不符", "mark-unclear": "有圈画但含义待核"}
    lines = ["# 题目与证据档案", "", "数据源：题目档案.json。修改数据后运行 `python3 scripts/study_archive.py render` 更新本文件。", "", data["scope"], "", "本批材料的作答日期、帮助情况和独立首答顺序未知；下列正确结果不等同于已掌握。", ""]
    for r in data["records"]:
        s = sources[r["sourceId"]]
        lines += [f'## {r["id"]} · {r["subject"]} · {labels[r["evidenceType"]]}', "", f'来源：{r["sourceId"]} / {s["filename"]} / {r["sourceQuestion"]}。知识点：{r["skill"]}。', "", f'题目：{r["prompt"]}', "", f'照片中的作答：{r["observedAnswer"]}', "", f'核对结果：{r["answer"]}', "", f'记录与后续检查：{r["explanation"]}', ""]
        if r.get("printedPrompt"):
            lines += [f'印刷题干逐字记录：{r["printedPrompt"]}', ""]
        if r.get("evidenceScope"):
            lines += [f'证据范围：{r["evidenceScope"]}', ""]
        if r.get("diagram"):
            lines += ["图形结构记录：", "", "```json", json.dumps(r["diagram"], ensure_ascii=False, indent=2), "```", ""]
    (ARCHIVE / "题目档案.md").write_text("\n".join(lines))

def check():
    data = read("题目档案.json")
    sources = read("图片处理记录.json")["sources"]
    records = {r["id"]: r for r in data["records"]}
    by_source = {s["id"]: s for s in sources}
    assert len(records) == len(data["records"]), "题目编号重复"
    assert len(by_source) == len(sources), "图片编号重复"
    assert len({s["sha256"] for s in sources}) == len(sources), "图片内容重复"
    for r in records.values():
        assert r["sourceId"] in by_source and r["id"] in by_source[r["sourceId"]]["recordIds"], r["id"]
        assert all(r.get(k) for k in ["prompt", "observedAnswer", "answer", "explanation"]), r["id"]
        if "asset" in r.get("diagram", {}):
            assert (ARCHIVE / r["diagram"]["asset"]).is_file(), r["id"]
    for s in sources:
        assert set(s["recordIds"]) == {r["id"] for r in records.values() if r["sourceId"] == s["id"]}, s["id"]
        found = [inbox / s["filename"] for inbox in INBOXES if (inbox / s["filename"]).exists()]
        if found:
            path = found[0]
            assert digest(path) == s["sha256"], f'图片内容已变化：{s["filename"]}'
        else:
            assert s["fileStatus"] == "deleted-after-review", f'图片意外缺失：{s["filename"]}'
        if s["fileStatus"] == "deleted-after-review":
            assert s["reviewStatus"] == "approved-after-corrections" and s["deletedOn"], s["id"]
            assert (ARCHIVE / s["reviewRecord"]).is_file(), s["id"]
    for path in (ARCHIVE / "试卷记录").glob("*.json"):
        paper = json.loads(path.read_text())
        assert len({q["id"] for q in paper["questions"]}) == len(paper["questions"])
        for q in paper["questions"]:
            assert q["sourceIds"] and all(i in records for i in q["sourceIds"]), q["id"]
            assert all(records[i]["evidenceType"] != "ambiguous-item" for i in q["sourceIds"]), q["id"]
            assert q["answer"] and q["working"] and q["diagnosis"], q["id"]
    print(f'归档核对通过：{len(sources)} 张来源，{len(records)} 条证据。')

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["scan", "render", "check"])
    args = parser.parse_args()
    {"scan": scan, "render": render, "check": check}[args.command]()
