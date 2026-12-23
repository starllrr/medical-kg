# -*- coding: utf-8 -*-
"""
作业3 第2步（上）：医疗原始数据清洗 + 抽取融合 + 导出标准化 CSV
输入：data/medical_raw.json（JSON Lines，每行一条疾病记录，源自公开医疗百科数据集）
输出（data/）：
  diseases.csv    疾病实体（属性：名称/简介/病因/预防/疗程/治愈概率/易感人群/传染方式/参考费用/医保）
  symptoms.csv    症状实体
  drugs.csv       药品实体
  checks.csv      检查项目实体
  departments.csv 科室实体
  relations.csv   三元组（head, head_type, relation, tail, tail_type）
  clean_report.txt 清洗与融合统计报告
清洗规则：去首尾空白/折叠空白/全半角空格归一/空值过滤；实体按 (类型,名称) 融合去重；关系幂等去重。
运行：D:\\anaconda\\python.exe 02_clean_to_csv.py
"""
import json
import re
import csv
import os
from collections import defaultdict, OrderedDict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
RAW = os.path.join(DATA, "medical_raw.json")


def clean_text(x):
    if x is None:
        return ""
    s = str(x).strip()
    s = s.replace("\u3000", " ").replace("\n", " ").replace("\r", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


# 关系字段 -> (关系名, 尾实体类型)
RELATION_MAP = {
    "symptom": ("has_symptom", "Symptom"),
    "common_drug": ("common_drug", "Drug"),
    "recommand_drug": ("recommand_drug", "Drug"),
    "check": ("need_check", "Check"),
    "cure_department": ("belongs_to", "Department"),
    "acompany": ("acompany_with", "Symptom"),
}


def main():
    diseases = OrderedDict()
    symptom_set, drug_set, check_set, dept_set = set(), set(), set(), set()
    relations = set()
    dropped_empty_name = 0

    with open(RAW, "r", encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip()]

    for ln in lines:
        rec = json.loads(ln)
        name = clean_text(rec.get("name", ""))
        if not name:
            dropped_empty_name += 1
            continue

        diseases[name] = {
            "name": name,
            "desc": clean_text(rec.get("desc", "")),
            "cause": clean_text(rec.get("cause", "")),
            "prevent": clean_text(rec.get("prevent", "")),
            "cure_lasttime": clean_text(rec.get("cure_lasttime", "")),
            "cured_prob": clean_text(rec.get("cured_prob", "")),
            "easy_get": clean_text(rec.get("easy_get", "") or rec.get("get_prob", "")),
            "get_way": clean_text(rec.get("get_way", "")),
            "cost_money": clean_text(rec.get("cost_money", "")),
            "yibao_status": clean_text(rec.get("yibao_status", "")),
        }

        for field, (rel_name, tail_type) in RELATION_MAP.items():
            for v in as_list(rec.get(field, [])):
                v = clean_text(v)
                if not v:
                    continue
                if tail_type == "Symptom":
                    symptom_set.add(v)
                elif tail_type == "Drug":
                    drug_set.add(v)
                elif tail_type == "Check":
                    check_set.add(v)
                elif tail_type == "Department":
                    dept_set.add(v)
                relations.add((name, "Disease", rel_name, v, tail_type))

    def write_csv(path, header, rows):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)

    write_csv(os.path.join(DATA, "diseases.csv"),
              ["name", "desc", "cause", "prevent", "cure_lasttime", "cured_prob",
               "easy_get", "get_way", "cost_money", "yibao_status"],
              [[v["name"], v["desc"], v["cause"], v["prevent"], v["cure_lasttime"],
                v["cured_prob"], v["easy_get"], v["get_way"], v["cost_money"], v["yibao_status"]]
               for v in diseases.values()])

    write_csv(os.path.join(DATA, "symptoms.csv"), ["name"], sorted([[x] for x in symptom_set]))
    write_csv(os.path.join(DATA, "drugs.csv"), ["name"], sorted([[x] for x in drug_set]))
    write_csv(os.path.join(DATA, "checks.csv"), ["name"], sorted([[x] for x in check_set]))
    write_csv(os.path.join(DATA, "departments.csv"), ["name"], sorted([[x] for x in dept_set]))

    rel_rows = sorted(relations)
    write_csv(os.path.join(DATA, "relations.csv"),
              ["head", "head_type", "relation", "tail", "tail_type"], rel_rows)

    rel_count = defaultdict(int)
    for _, _, r, _, _ in rel_rows:
        rel_count[r] += 1

    stats = {
        "raw_records": len(lines),
        "disease": len(diseases),
        "symptom": len(symptom_set),
        "drug": len(drug_set),
        "check": len(check_set),
        "department": len(dept_set),
        "relation_triples": len(relations),
        "dropped_empty_name": dropped_empty_name,
        "relation_by_type": dict(sorted(rel_count.items())),
    }
    with open(os.path.join(DATA, "clean_report.txt"), "w", encoding="utf-8") as f:
        f.write("医疗数据清洗与融合统计报告\n" + "=" * 30 + "\n")
        for k, v in stats.items():
            f.write(f"{k}: {v}\n")

    print("清洗完成：")
    for k, v in stats.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
