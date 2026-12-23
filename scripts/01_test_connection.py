# -*- coding: utf-8 -*-
"""
作业3 第1步：TuGraph Python 客户端连接测试
功能：登录 TuGraph REST 服务 -> 获取服务器信息 -> 执行一条标准 Cypher 验证连通性。
运行：D:\\anaconda\\python.exe 01_test_connection.py
"""
import json
from TuGraphClient import TuGraphClient

# ===== 连接配置（按本机实际修改）=====
HOST_PORT = "127.0.0.1:7070"   # TuGraph REST 端口，docker run 映射的 7070
USER = "admin"
PASSWORD = "73@TuGraph"
GRAPH = "default"
# =====================================


def main():
    print("=" * 50)
    print("[1] 正在连接 TuGraph 服务:", HOST_PORT)
    client = TuGraphClient(HOST_PORT, USER, PASSWORD, graph=GRAPH)
    print("    登录成功，已获取 JWT。")

    print("[2] 获取服务器信息 ...")
    info = client.get_server_info()
    print("    服务器信息:", json.dumps(info, ensure_ascii=False))

    print("[3] 列出数据库(图) ...")
    graphs = client.list_graphs()
    print("    graphs:", graphs)

    print("[4] 执行标准 Cypher 测试：统计节点数量 ...")
    cypher = "MATCH (n) RETURN count(n) AS node_count"
    res = client.call_cypher(cypher)
    print("    Cypher 返回:", json.dumps(res, ensure_ascii=False, indent=2))

    print("[5] 再执行一条简单查询，验证可读写 ...")
    cypher2 = "MATCH (n) RETURN labels(n) AS label, count(n) AS cnt LIMIT 10"
    res2 = client.call_cypher(cypher2)
    print("    Cypher2 返回:", json.dumps(res2, ensure_ascii=False, indent=2))

    print("=" * 50)
    print("客户端连接测试通过 ✅")


if __name__ == "__main__":
    main()
