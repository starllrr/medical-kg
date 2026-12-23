# -*- coding: utf-8 -*-
"""
作业3 第3步：交互式医疗知识图谱问答系统（Text2Cypher）
运行：D:\\anaconda\\python.exe 05_chatbot.py
输入中文问题 -> 生成/执行 Cypher -> 输出答案；输入 q/exit 退出。
"""
import os
import json
from text2cypher import Text2Cypher

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))


def main():
    bot = Text2Cypher(CFG)
    print("=" * 56)
    print("医疗知识图谱问答系统（TuGraph / medical_kg）")
    print("模型来源：", "大模型" if bot.llm.enabled else "规则基线（未配置 LLM Key）")
    print("示例：高血压有哪些症状？ / 糖尿病常用什么药？ / 胸痛可能是哪些病？")
    print("输入 q 退出。")
    print("=" * 56)

    while True:
        try:
            q = input("\n请输入问题：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            continue
        if q.lower() in ("q", "exit", "quit", "退出"):
            break

        result = bot.run(q)
        print(f"\n[识别实体] {json.dumps(result['entities'], ensure_ascii=False)}")
        print(f"[生成Cypher] ({result['source']}) {result['cypher']}")
        if result["reason"]:
            print(f"[提示] {result['reason']}")
        print(f"[答案] {result['answer']}")


if __name__ == "__main__":
    main()
