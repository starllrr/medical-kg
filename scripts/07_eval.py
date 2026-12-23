# -*- coding: utf-8 -*-
"""
作业3 第4步：功能测试与对比 / 消融实验
评测指标：
  - executable_rate  : 生成的 Cypher 能否在 TuGraph 成功执行（语法/可执行率）
  - relation_acc     : 预测关系标签与金标准是否一致
  - entity_hit       : 头实体是否命中（抽取到正确疾病/症状）
  - answer_recall    : 结果召回率（预测结果中命中金标准尾实体的比例）
对比与消融：
  - rule_baseline   : 规则模板基线（无大模型）
  - llm_full        : 大模型 + Schema 感知 + Few-shot（配置 Key 后启用）
  - llm_no_schema   : 消融-去掉 Schema 感知 Prompt
  - llm_no_fewshot  : 消融-去掉 Few-shot 示例
输出：data/eval_report.csv（逐条）与 data/eval_summary.txt（汇总）。
运行：D:\\anaconda\\python.exe 07_eval.py
"""
import csv
import os
import re
import json
from text2cypher import Text2Cypher
from kg_schema import KGSchema

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))

REL_IN_CYPHER = ["has_symptom", "common_drug", "recommand_drug", "need_check",
                 "belongs_to", "acompany_with"]


def load_testset():
    with open(os.path.join(DATA, "testset.csv"), encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def extract_rel(cypher):
    if not cypher:
        return None
    for rel in REL_IN_CYPHER:
        if f":{rel}" in cypher:
            return rel
    # 反向 has_symptom
    if ":has_symptom" in cypher:
        return "has_symptom"
    return None


def extract_head(cypher):
    m = re.search(r"WHERE \w+\.name='([^']+)'", cypher or "")
    return m.group(1) if m else None


def _cell_to_set(cell):
    """把一个结果单元格拆成实体集合（兼容 list 与字符串化列表 '[a,b]'）。"""
    out = set()
    if isinstance(cell, list):
        out.update(str(x) for x in cell if x)
    elif cell is not None:
        s = str(cell).strip()
        if s.startswith("[") and s.endswith("]"):
            s = s[1:-1]
            out.update(x.strip() for x in s.split(",") if x.strip())
        else:
            out.add(s)
    return out


def run_cypher(bot, cypher):
    """执行 Cypher，返回 (ok, tails:set)。"""
    if not cypher:
        return False, set()
    try:
        res = bot.schema.client.call_cypher(cypher)
        tails = set()
        for row in res.get("result", []):
            for cell in row:
                tails.update(_cell_to_set(cell))
        return True, tails
    except Exception:
        return False, set()


def evaluate(bot, testset, mode):
    """mode: rule / llm_full / llm_no_schema / llm_no_fewshot"""
    rows = []
    agg = {"n": len(testset), "exec": 0, "rel_ok": 0, "ent_ok": 0, "recall_sum": 0.0}
    for t in testset:
        q = t["question"]
        gold_rel = t["relation"]
        gold_head = t["head"]
        gold_tails = set(x for x in t["gold_tails"].split("；") if x)

        # 生成 Cypher
        if mode == "rule":
            gen = bot.generate(q, use_llm=False)
            cypher = gen["cypher"]
            source = "rule"
        else:
            # 大模型模式（消融通过临时调整 Prompt 开关实现）
            prev_schema = bot.use_schema
            prev_fewshot = bot.use_fewshot
            bot.use_schema = (mode != "llm_no_schema")
            bot.use_fewshot = (mode != "llm_no_fewshot")
            gen = bot.generate(q, use_llm=True)
            bot.use_schema, bot.use_fewshot = prev_schema, prev_fewshot
            cypher = gen["cypher"]
            source = gen["source"]

        ok, pred_tails = run_cypher(bot, cypher)
        pred_rel = extract_rel(cypher)
        pred_head = extract_head(cypher)

        rel_ok = (pred_rel == gold_rel) or (gold_rel == "has_symptom_reverse" and pred_rel == "has_symptom")
        ent_ok = (pred_head == gold_head)
        recall = 0.0
        if gold_tails:
            hit = len(gold_tails & pred_tails)
            recall = hit / len(gold_tails)

        agg["exec"] += int(ok)
        agg["rel_ok"] += int(rel_ok)
        agg["ent_ok"] += int(ent_ok)
        agg["recall_sum"] += recall

        rows.append({
            "mode": mode, "question": q, "gold_rel": gold_rel, "pred_rel": pred_rel,
            "rel_ok": int(rel_ok), "gold_head": gold_head, "pred_head": pred_head,
            "ent_ok": int(ent_ok), "executable": int(ok),
            "recall": round(recall, 3), "source": source,
            "cypher": cypher or "", "gold_tails": t["gold_tails"],
        })

    n = agg["n"]
    summary = {
        "mode": mode,
        "executable_rate": round(agg["exec"] / n, 4),
        "relation_acc": round(agg["rel_ok"] / n, 4),
        "entity_hit": round(agg["ent_ok"] / n, 4),
        "answer_recall": round(agg["recall_sum"] / n, 4),
    }
    return rows, summary


def main():
    testset = load_testset()
    bot = Text2Cypher(CFG)
    bot.use_schema = True
    bot.use_fewshot = True

    modes = ["rule_baseline"]
    if bot.llm.enabled:
        modes += ["llm_full", "llm_no_schema", "llm_no_fewshot"]
    else:
        print("[提示] 未配置 LLM Key，仅运行规则基线；大模型/消融指标待配置 Key 后复跑。")

    all_rows, summaries = [], []
    for mode in modes:
        m = {"rule_baseline": "rule", "llm_full": "llm_full",
             "llm_no_schema": "llm_no_schema", "llm_no_fewshot": "llm_no_fewshot"}[mode]
        rows, summary = evaluate(bot, testset, m)
        all_rows += rows
        summaries.append(summary)
        print(json.dumps(summary, ensure_ascii=False))

    with open(os.path.join(DATA, "eval_report.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader(); w.writerows(all_rows)

    with open(os.path.join(DATA, "eval_summary.txt"), "w", encoding="utf-8") as f:
        f.write("Text2Cypher 评测 / 对比 / 消融汇总\n" + "=" * 36 + "\n")
        for s in summaries:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    print("已写入 data/eval_report.csv, data/eval_summary.txt")


if __name__ == "__main__":
    main()
