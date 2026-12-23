# 作业3：基于 TuGraph 的医疗知识图谱与 Text2Cypher 问答系统

> 环境：Windows 11 / Python 3.13（Anaconda `D:\anaconda\python.exe`）/ TuGraph 4.5.2（Docker 容器 `tugraph_demo`，REST 端口 7070，RPC 7687，RPC 端口 9090）
> 子图：`medical_kg`；数据源：公开中文医疗百科数据集（疾病-症状-药品-检查-科室），共清洗 8807 条疾病记录。

## 目录结构

```
medical_tugraph_kb/
├── config.json                 # TuGraph 连接与大模型(LLM)配置
├── README.md                   # 本报告
├── data/
│   ├── medical_raw.json        # 原始数据（JSON Lines，不入库 Git）
│   ├── diseases.csv / symptoms.csv / drugs.csv / checks.csv / departments.csv
│   ├── relations.csv            # 清洗后的三元组（头,头类型,关系,尾,尾类型）
│   ├── testset.csv              # Text2Cypher 测试集（84 条）
│   ├── clean_report.txt         # 清洗与融合统计
│   ├── import_report.txt        # 图谱导入统计
│   ├── kg_quality_report.txt    # 图谱质量评估报告
│   ├── eval_report.csv / eval_summary.txt   # 逐条评测与汇总
│   └── demo_qa_output.txt       # 交互式问答演示输出
├── scripts/
│   ├── 01_test_connection.py    # 第1步：Python 客户端连接测试
│   ├── 02_clean_to_csv.py      # 第2步：原始数据清洗、抽取融合、导出 CSV
│   ├── 03_build_graph.py        # 第2步：建模(Schema) + 批量导入 TuGraph
│   ├── 04_validate_kg.py         # 第2步：标准 Cypher 验证 + 质量评估
│   ├── kg_schema.py             # 第3步：Schema 感知模块（动态读取标签/关系）
│   ├── llm_client.py             # 第3步：大模型 API 调用（OpenAI 兼容，httpx）
│   ├── text2cypher.py           # 第3步：Prompt 构造 + NL→Cypher + 规则兜底
│   ├── 05_chatbot.py            # 第3步：交互式问答系统入口
│   ├── 06_build_testset.py      # 第4步：构建测试集
│   ├── 07_eval.py               # 第4步：评测 / 基线对比 / 消融实验
│   ├── 08_demo_qa.py            # 演示：批量问答输出
│   ├── kg_retriever.py          # 作业4：图谱检索（实体/关系/多跳路径/子图/证据）
│   ├── graphrag_answer.py        # 作业4：GraphRAG 上下文组织 + 大模型生成 + 证据溯源
│   ├── client_patch.py           # 作业4：客户端线程事件循环补丁（供 Web 多线程调用）
│   ├── app_web.py                # 作业4：Flask 一体化应用（问答 + 图谱可视化 + 证据）
│   └── 09_graphrag_demo.py       # 作业4：GraphRAG 批量演示输出
├── static/                      # 离线 vis-network 可视化静态资源（JS/CSS）
└── images/                      # 报告截图
```

---

## 1. 环境部署

### 1.1 部署 TuGraph 并登录管理界面

使用 Docker 启动 TuGraph 容器（已在本机运行）：

```bash
docker run -d -p 7070:7070 -p 7687:7687 -p 9090:9090 --name tugraph_demo \
  tugraph/tugraph-runtime-centos7 lgraph_server
```

浏览器访问 `http://localhost:7070`，使用默认账号 `admin` / `73@TuGraph` 登录管理界面（TuGraph Browser）。登录后"图项目"主页可看到各子图的点/边规模：

![图项目主页](images/01_home_graphs.png)

### 1.2 测试 TuGraph Python 客户端连接

安装 REST 客户端 `TuGraphClient`（OpenAI 风格的 REST 封装，依赖 httpx）：

```powershell
pip install TuGraphClient httpx
```

运行 `scripts/01_test_connection.py`：登录获取 JWT → 获取服务器信息（TuGraph 4.5.2）→ 列出子图 → 执行标准 Cypher 统计节点数，验证连通性。

```powershell
D:\anaconda\python.exe scripts\01_test_connection.py
```

关键代码：

```python
from TuGraphClient import TuGraphClient
client = TuGraphClient("127.0.0.1:7070", "admin", "73@TuGraph", graph="medical_kg")
res = client.call_cypher("MATCH (n) RETURN count(n) AS node_count")
```

> 说明：本机 `python` 命令默认指向沙箱运行时，依赖安装在 Anaconda，因此脚本统一用 `D:\anaconda\python.exe` 运行。

---

## 2. 图谱构建

### 2.1 数据准备与清洗

运行 `scripts/02_clean_to_csv.py` 读取原始 JSON Lines，完成清洗与融合：

- 文本清洗：去首尾/全角空白、折叠内部空白、空串归一；
- 实体抽取：疾病、症状、药品、检查、科室 5 类实体；
- 关系抽取：症状、常用药、推荐药、检查、科室归属、并发伴随 6 类关系；
- 实体按 `(类型, 名称)` 融合去重，三元组幂等去重。

清洗结果（详见 `data/clean_report.txt`）：

| 实体/关系 | 数量 |
|---|---|
| 疾病 Disease | 8807 |
| 症状 Symptom | 7924 |
| 药品 Drug | 3828 |
| 检查 Check | 3353 |
| 科室 Department | 54 |
| 三元组合计 | 197045 |

### 2.2 知识建模与导入

运行 `scripts/03_build_graph.py`：

1. 通过 `/db/{graph}/schema/text` 写入 Schema：5 类顶点标签 + 6 类边标签（含起止约束）；
2. 顶点走 REST 批量接口 `/db/{graph}/node` 导入；
3. 边按疾病分组，用 Cypher 按名称 `MERGE` 批量建立（避免名称→数值 vid 的二次映射）；
4. 导入统计写入 `data/import_report.txt`，**边导入失败 0 组**。

图谱 Schema（顶点主键均为 `name`）：

| 顶点标签 | 主要属性 |
|---|---|
| Disease | name, desc, cause, prevent, cure_lasttime, cured_prob, easy_get, get_way, cost_money, yibao_status |
| Symptom | name |
| Drug | name |
| Check | name |
| Department | name |

| 关系标签 | 起点 → 终点 |
|---|---|
| has_symptom | Disease → Symptom |
| common_drug | Disease → Drug |
| recommand_drug | Disease → Drug |
| need_check | Disease → Check |
| belongs_to | Disease → Department |
| acompany_with | Disease → Symptom |

模型定义界面（点类型 5、边类型 6）：

![图谱模型定义](images/02_schema_model.png)

### 2.3 标准 Cypher 验证与质量评估

运行 `scripts/04_validate_kg.py`，执行标准 Cypher 计数、抽样多跳查询，并计算质量指标（报告见 `data/kg_quality_report.txt`）：

| 指标 | 数值 |
|---|---|
| 顶点总数 | 23966 |
| 边总数 | 197045 |
| 重复名称组 | 0 |
| 孤立节点 | 1（占比 ≈0） |
| 疾病平均出度 | 22.38 |
| 有症状关联的疾病占比 | 99.51%（8764/8807） |

抽样验证（胃炎 → 症状）在管理界面语句查询中执行，返回上腹不适、厌食、反酸、恶心与呕吐、消瘦等症状：

![语句查询结果](images/03_query_result.png)

典型查询示例：

```cypher
// 某病的症状
MATCH (d:Disease)-[:has_symptom]->(s:Symptom) WHERE d.name='胃炎' RETURN s.name
// 某病的常用药 / 推荐药
MATCH (d:Disease)-[:common_drug|recommand_drug]->(drug:Drug) WHERE d.name='糖尿病' RETURN DISTINCT drug.name
// 某症状反向对应哪些疾病
MATCH (s:Symptom)<-[:has_symptom]-(d:Disease) WHERE s.name='胸痛' RETURN DISTINCT d.name
```

---

## 3. 基础 Text2Cypher

### 3.1 大模型 API 配置

`config.json` 的 `llm` 段采用 **OpenAI 兼容接口**（httpx 直连 `/chat/completions`，不依赖官方 SDK），当前配置 DeepSeek：

```json
"llm": {
  "provider": "openai_compatible",
  "base_url": "https://api.deepseek.com",
  "api_key": "",
  "model": "deepseek-flash",
  "temperature": 0.0,
  "timeout": 30
}
```

`api_key` 留空时从环境变量 `LLM_API_KEY` 读取；切换豆包/通义/智谱等只需替换 `base_url` 与 `model`。未配置 Key 时自动降级到规则模板基线，保证问答链路可演示。本次评测使用 DeepSeek `deepseek-flash`（高速低价版），OpenAI 兼容接口，路径 `/chat/completions`。

### 3.2 Prompt 构造与生成模块

- **Schema 感知**（`kg_schema.py`）：动态从 TuGraph 读取顶点标签、属性、关系约束，注入 Prompt，避免模型杜撰标签；
- **Few-shot 示例**（`text2cypher.py`）：内置 4 条"自然语言 → Cypher"示例；
- **输出约束**：只输出一条 OpenCypher、实体名用单引号、无法映射时返回 `{"cypher": null}`；
- **解析清洗**：兼容 ```cypher 代码块与纯 JSON 输出，抽取语句。

### 3.3 自然语言到 Cypher 转换 + 交互式问答

运行交互式问答系统：

```powershell
D:\anaconda\python.exe scripts\05_chatbot.py
```

系统流程：问题 → 实体抽取（按标签优先级、长名优先、去短词包含）→ 生成/兜底 Cypher → 执行 Cypher → 结果整理为自然语言答案。演示输出见 `data/demo_qa_output.txt`：

| 问题 | 生成 Cypher（关系） | 答案（摘选） |
|---|---|---|
| 高血压有哪些症状？ | has_symptom | 乏力；头晕；头晕目眩；眼花… |
| 糖尿病常用什么药？ | common_drug | 盐酸二甲双胍片；降糖宁胶囊 |
| 胃炎属于哪个科室？ | belongs_to | 内科；消化内科 |
| 胸痛可能是哪些疾病引起的？ | has_symptom（反向） | 大叶性肺炎；急性心肌梗死；心绞痛…（共 242 项） |
| 感冒需要做哪些检查？ | need_check | 内科检查；尿常规；血常规；肺和胸膜听诊… |

---

## 4. 功能测试与对比

### 4.1 Schema 感知与测试集构建

运行 `scripts/06_build_testset.py`，从图谱按 6 类关系 + 反向问法各抽样 12 条，共 **84 条**测试集（`data/testset.csv`），每条含问题、金标准 Cypher、关系类型、头实体、金标准尾实体。

### 4.2 评测指标

`scripts/07_eval.py` 计算以下指标：

- **可执行率 executable_rate**：生成 Cypher 能否在 TuGraph 成功执行；
- **关系准确率 relation_acc**：预测关系标签与金标准是否一致；
- **实体命中率 entity_hit**：头实体是否命中；
- **结果召回率 answer_recall**：预测结果命中金标准尾实体的比例。

### 4.3 基线对比与消融

评测模式：

| 模式 | 说明 |
|---|---|
| rule_baseline | 规则模板基线（无大模型） |
| llm_full | 大模型 + Schema 感知 + Few-shot（配置 Key 后启用） |
| llm_no_schema | 消融：去掉 Schema 感知 Prompt |
| llm_no_fewshot | 消融：去掉 Few-shot 示例 |

四组模式评测结果（`data/eval_summary.txt`，84 条，DeepSeek `deepseek-flash`）：

| 模式 | 可执行率 | 关系准确率 | 实体命中率 | 结果召回率 |
|---|---|---|---|---|
| rule_baseline（规则基线） | 1.0000 | 0.9881 | 1.0000 | 0.9833 |
| llm_full（Schema + Few-shot） | 1.0000 | 0.9881 | 1.0000 | 0.9833 |
| llm_no_schema（去 Schema 感知） | 1.0000 | 0.8810 | 1.0000 | 0.8524 |
| llm_no_fewshot（去 Few-shot） | 1.0000 | 1.0000 | 1.0000 | 0.9952 |

**对比与消融分析：**

- **规则基线 vs 大模型全量**：两者指标基本持平，说明在本数据集的封闭关系集合上，规则模板已能覆盖绝大多数问法；大模型的价值主要体现在自然语言表述更灵活、可扩展到规则未覆盖的问法。
- **去掉 Schema 感知（llm_no_schema）下降最明显**：关系准确率 0.9881→0.8810，召回率 0.9833→0.8524。10 条"并发伴随（acompany_with，如'容易和哪些症状并发'）"被模型误判为"症状（has_symptom）"——缺少标签与关系约束注入时，模型无法区分语义相近的两类关系，印证了 Schema 感知对关系判别起关键作用。
- **去掉 Few-shot（llm_no_fewshot）**：关系准确率反而为 1.0000，仅 1 条检查类问题召回 0.6（高钙血症需要做哪些检查）。说明在 Flash 模型能力较强、关系集合封闭的前提下，示例主要起到稳定输出格式的作用，对最终判别增益有限；该结果也提示 Few-shot 数量/质量可进一步优化。
- **可执行率四组均为 1.0000**：生成的 Cypher 语法均可在 TuGraph 成功执行，输出格式约束有效。

> 复跑：在 `config.json` 填入 DeepSeek `api_key`（或设置环境变量 `LLM_API_KEY`）后运行 `D:\anaconda\python.exe scripts\07_eval.py`，脚本自动输出上述四组指标；逐条明细见 `data/eval_report.csv`。

---

## 作业4：GraphRAG 检索增强生成 + 一体化 Web 应用

> 作业4 为综合分（15 分），在作业3 的图谱与 Text2Cypher 基础上，补齐**图谱检索（路径/子图/证据）**、**GraphRAG 答案生成与溯源**、**前后端一体化应用（交互问答 + 图谱可视化）**。

### 5.1 领域知识图谱构建与检索（对应要求 2）

在已建 `medical_kg`（5 类顶点、6 类边、23966 点 / 197045 边）之上，`kg_retriever.py` 提供面向问题的图谱检索：

- **实体识别**：复用 Text2Cypher 的标签优先级 + 长名优先匹配；
- **单跳关系检索**：疾病 → 症状 / 常用药 / 推荐药 / 检查 / 科室 / 并发伴随；
- **多跳路径 / 子图检索**：与该病共享同一症状的其他疾病（两步邻居）；以症状反向检索相关疾病；
- **证据三元组**：把命中事实整理为 `(头实体, 关系, 尾实体)`，作为答案溯源依据；
- 输出结构化上下文文本与前端可视化所需的节点/边结构。

### 5.2 GraphRAG 检索增强生成与证据溯源（对应要求 3）

`graphrag_answer.py` 流程：

1. Text2Cypher 生成并执行 Cypher，拿到图谱事实；
2. 检索模块组织结构化上下文（实体、关系、多跳路径、证据三元组）；
3. 把检索上下文作为依据交给 DeepSeek `deepseek-flash`，约束其**只能使用上下文内事实、不得编造**，生成分点自然语言答案；
4. 答案附带来源标注（如"依据：胃炎-症状-反酸"），并在页面证据表中列出支撑三元组；
5. 未配置 Key 或大模型失败时，回退到规则拼接答案，保证链路可演示。

演示输出见 `data/graphrag_demo.txt`。示例：

| 问题 | 检索关系 | GraphRAG 答案（摘选） |
|---|---|---|
| 胃炎有哪些症状？ | has_symptom | 上腹不适、反酸、恶心与呕吐、厌食、胃肠道胀气…（依据：胃炎-症状） |
| 糖尿病常用什么药？ | common_drug / recommand_drug | 常用药：盐酸二甲双胍片、降糖宁胶囊；推荐药：伏格列波糖片、米格列醇片… |
| 胃炎属于哪个科室？ | belongs_to | 内科、消化内科 |
| 胸痛可能是哪些疾病？ | has_symptom（反向） | 大叶性肺炎、肺栓塞、矽肺、放射性肺炎…（共若干相关疾病） |

### 5.3 前后端一体化应用（对应要求 4）

`scripts/app_web.py` 基于 Flask 起一体化 Web 应用，前端内嵌离线 `vis-network` 可视化（无需联网 CDN）：

- **交互问答**：输入中文问题 → 生成 Cypher → 检索图谱 → GraphRAG 生成答案；
- **过程展示**：标签区分大模型/规则来源、展示生成的 Cypher 语句；
- **图谱可视化**：右侧绘制本次问题相关子图，按实体类型着色（疾病蓝、症状橙、药品绿、检查紫、科室红），边标注关系；
- **证据溯源表**：底部列出支撑答案的三元组；
- **业务场景约束**：页面顶部明示——仅作图谱科普与信息检索，不构成诊疗建议；答案严格依据图谱事实，不编造药品/疾病；症状严重请线下就医。

运行：

```powershell
# 先配置 LLM Key（环境变量或 config.json）
$env:LLM_API_KEY="sk-xxxx"
D:\anaconda\python.exe scripts\app_web.py
# 浏览器访问 http://127.0.0.1:5000
```

Web 界面截图：

![Web 问答与图谱可视化（症状）](images/04_web_qa_graph.png)

![Web 问答与药品关系可视化](images/05_web_drug_qa.png)

### 5.4 领域数据资源与提交（对应要求 1、5）

- **数据资源**：公开中文医疗百科数据集（疾病-症状-药品-检查-科室），清洗 8807 条疾病记录；
- **提交**：全部代码、数据产物、报告与截图已推送到 GitHub 仓库，链接回填学习通。

---

## 6. 提交方式

1. 本仓库（含 `scripts/`、`data/` 中的 CSV/报告、`images/` 截图）整理后上传到 GitHub 仓库；
2. 报告中每张截图均以 `images/xxx.png` 相对路径引用；
3. 将 GitHub 仓库链接提交到学习通对应作业。

### 复现步骤

```powershell
# 1. 连接测试
D:\anaconda\python.exe scripts\01_test_connection.py
# 2. 清洗 -> 建图导入 -> 质量评估
D:\anaconda\python.exe scripts\02_clean_to_csv.py
D:\anaconda\python.exe scripts\03_build_graph.py
D:\anaconda\python.exe scripts\04_validate_kg.py
# 3. 交互式问答（先在 config.json 填 LLM Key 或设环境变量 LLM_API_KEY）
D:\anaconda\python.exe scripts\05_chatbot.py
# 4. 构建测试集并评测/对比/消融
D:\anaconda\python.exe scripts\06_build_testset.py
D:\anaconda\python.exe scripts\07_eval.py
# 5. 作业4：GraphRAG 批量演示 / 启动一体化 Web 应用
D:\anaconda\python.exe scripts\09_graphrag_demo.py
D:\anaconda\python.exe scripts\app_web.py   # 访问 http://127.0.0.1:5000
```

### 已知说明

- 原始数据中部分症状名被源数据截断到约 10 字符并以 `...` 结尾，属源数据限制，导入时如实保留；
- 图谱中少数疾病名与症状名存在重叠（源数据所致），实体抽取按 Disease 优先、长名优先处理；
- TuGraph 4.5 Cypher 子集不支持 `NOT 关系模式`、`EXISTS{}` 子查询、聚合嵌套，评估脚本已改为兼容写法（Python 侧求差集/求平均）。
