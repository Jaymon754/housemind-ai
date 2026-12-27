# HouseMind AI · 国赛版

| 想做什么 | 直接打开 |
|---|---|
| 查看参赛成品 | [01_国赛提交](01_国赛提交/) 提供 15 页技术文档与本地完整压缩包 |
| 在 PyCharm 启动 | 打开包含 [run.py](run.py) 的根目录，选用项目的 Python 3.13 虚拟环境，运行该文件 |
| 修改页面或模型 | [前端](02_项目源码/frontend/src/) · [后端](02_项目源码/backend/app/) · [机器学习](02_项目源码/ml/) · [知识库](02_项目源码/knowledge_base/) |
| 准备答辩 | [评审流程与 19 项评分证据](03_文档与答辩/国赛评审与提交.md) · [北京数据与模型](03_文档与答辩/北京数据与模型.md) |
| 换设备运行 | [安装依赖与启动](#快速开始) |

下文的终端命令默认在包含 `run.py` 的根目录执行。开发文件集中在 `02_项目源码`，环境变量保存在根目录的 `.env`。

**同一套望京两居，多十平方米，模型会怎样估价？**

面向北京市二手住宅历史回看和美国华盛顿州金县（King County）住宅案例的 AI 工作台。应用提供成交数据、可解释模型、参考区间、租赁情景、RAG 引用与 Agent 工具轨迹。

> 北京入口使用人民币和平方米，支持 2025 年 7 月、8 月历史回看。金县入口使用 2014-05 至 2015-05 历史样本和美元。结果用于研究演示与历史核对。

![望京两居从 90 到 100 平方米的浏览器端面积推演](03_文档与答辩/制作素材/截图/area.png)

**国赛版 1.8**　北京工作台的「AI 实测记录」可以对照四份试稿。V4 Pro 定位了金额和月份错误，漏掉租金口径变化。新增的服务端检查在同组回放中拦下三份改错稿。带照片的报告跳过跨模型复核。详见[实测与试点指南](03_文档与答辩/实测与试点指南.md)。

## 一分钟体验

1. 运行服务，打开 [北京工作台](http://127.0.0.1:8000/beijing)，选择「一键体验望京案例」。
2. 点击「开始推演」，将 90 ㎡ 拖到 100 ㎡。点估计从 473.39 万变为 544.79 万，调整期间浏览器直接计算。
3. 点击「让 AI 比较两档」并发送。查看差额、TreeSHAP、引用与工具记录。两档引用同一组 108 笔成交，顾问提示只计一次。
4. 返回估值页，可「采用」新面积重新核验，或继续用原房源比较月租。上述数字是历史模型情景。

首次在 PyCharm 中运行请先看下方安装步骤。材料包已带编译后的页面和北京模型，安装 Python 依赖后可直接运行根目录 [run.py](run.py)。从 Git 克隆时首次启动还需要准备前端与成交模型。

## 北京历史估值

评审版从首页进入北京 90 ㎡望京案例，原金县市场驾驶舱可从市场导航打开。提交、答辩和部署验收详见 [国赛评审与提交](03_文档与答辩/国赛评审与提交.md)。

安装项目依赖后运行 `make beijing-data`，启动应用并打开 `/beijing`。命令下载并校验固定版本的公开历史成交快照，然后训练北京 XGBoost。已有快照可在 `02_项目源码` 中用 `python -m ml.train_beijing --source /path/to/transactions.sqlite3`。原始快照和生成模型保存在被 Git 和 Docker 构建上下文忽略的 `02_项目源码/backend/data/beijing/`。

选择「一键体验望京案例」，查看 80% 历史参考区间、TreeSHAP 和成交组。点击「设为对照」后修改面积、小区或租金，重算可查看差额并恢复原方案。将案例带入 AI 顾问后，可以追问「面积改为 120 平」「换成海淀区」「月租按 8500 算」，点击回答内的引用编号定位来源。

在 2025 年 7–8 月的 10,421 笔时间留出测试中，保留原始小区字段时 MAE 为 52.37 万元，R² 为 0.9119，区间实测覆盖率为 79.32%。仅填商圈时 MAE 为 70.98 万元，分层校准后实测覆盖率为 79.48%。租赁端使用公开的全市挂牌样本均值，单套实际租金需单独核对。详见 [北京数据、模型与复现](03_文档与答辩/北京数据与模型.md)。

运行 `make review-smoke` 可检查北京估值、来源、TreeSHAP 加总及会话工具记录。公网部署先检查 `/api/ready`。浏览器使用匿名会话隔离。照片默认本地处理，可按张选择授权远程分析。

## 为什么做这件事

房产决策的核心矛盾不是“缺一个价格”，而是：

- 价格是一个区间，不是精确数字；
- 模型说得出价格，却说不清为什么；
- 投资判断需要把月供、空置、税费、维护、DSCR 与退出假设摊开；
- 大模型会编造，知识库必须给出处；
- 图片能提供线索，但不能替代房屋检查；
- 一个 Agent 会调工具，比一个会聊天的模型更有用。

HouseMind AI 提供以下入口：

| 模块 | 路由 | 解决的问题 |
|---|---|---|
| 北京历史估值 | `/beijing` | 浏览器端面积推演、人民币成交区间、TreeSHAP、可比组和同期租赁参考 |
| 金县市场驾驶舱 | `/market` | 市场结构、空间价格、样本质量 |
| 智能估值 | `/valuation` | 点估计、80% 区间、TreeSHAP 归因、可比成交 |
| 投资决策 | `/investment` | 月供、NOI、Cap Rate、CoC、DSCR、IRR、情景与敏感性 |
| AI 顾问 | `/agent` | 按市场和问题调用 9 项业务工具，记录 SSE 工具轨迹 |
| 知识库 | `/knowledge` | 全库混合检索、北京专题 BM25、原文与引用 |
| 图像分析 | `/vision` | DeepSeek Flash 语义 + 本地兜底 + 能力边界 |
| 研究实验室 | `/research` | 模型对比、全局 SHAP、泛化检验、模型卡 |

> 原有预测与价值解释集中在 `/valuation`，原有模型验证见 `/research`。北京模型的时间留出结果显示在 `/beijing`。

## 团队信息

| 项目 | 内容 |
|---|---|
| 学校 | 广州商学院 |
| 队伍名称 | 苏俊鑫队 |
| 参赛组别 |  B组  |
| 成员 | 彭俊文、黄培鑫、苏朗盛 |
| 指导教师 | 叶丽珠、黄世奇 |

## 核心结果（全部来自仓库脚本）

### King County 主模型

测试集为固定随机 80/20 holdout，4,284 套，未参与训练与早停。

| 模型 | MAE | RMSE | R² | MAPE | 误差 ±20% 内 |
|---|---:|---:|---:|---:|---:|
| Ridge 线性基线 | $99,414.81 | $158,642.52 | 0.7916 | 20.45% | 61.6% |
| Random Forest | $64,051.47 | $113,126.89 | 0.8940 | 12.58% | 81.7% |
| **XGBoost** | **$59,477.26** | **$100,985.85** | **0.9156** | **11.91%** | **83.2%** |

- XGBoost 相对 Ridge 的 MAE 降低 **40.2%**。
- 80% 参考区间：Q10 **−$90,229** / Q90 **+$86,242**，测试集实测覆盖 **81.5%**，中位宽度 **$176,470**。
- 区间由 **5 折 out-of-fold 残差分位数** 校准，不假设正态分布。
- 误差切片使用测试集前 **800 套**固定预览样本；总体 MAE / R² / 覆盖率仍使用全部 **4,284 套**。

### 泛化与独立数据集

| 检验 | 结果 | 说明 |
|---|---|---|
| 未见邮编 GroupShuffleSplit | MAE **$95,130.23**，R² **0.7814** | 14 个邮编完全未出现；冷启动下界 |
| UCI 新店区 holdout | MAE **3.70**，R² **0.8305** | 目标为万元新台币/坪，不可与美元 MAE 比较 |
| California Housing holdout | MAE **$29,382.88**，R² **0.8472** | 1990 年普查中位房价，500k 处封顶 |

> 三个数据集地区、年代、币种与目标定义不同，**禁止横向比较绝对误差**。研究页与模型卡都明确写出这一点。

### RAG 检索：早期 24 题开发回归

20 个领域问题、4 个明显超纲问题：

- Hit@1 **100%**（20/20，按“期望章节/内容是否出现在 Top-1”判定）
- Hit@3 **100%**
- 超纲拒答率 **100%**（4/4）
- 知识库现有 **20 篇文档、75 个语义片段**，其中两篇说明北京成交与租赁口径。

这是内部小样本检索评测，只覆盖明显超纲问题，不是公开 benchmark；问题与判定标准在 [`02_项目源码/ml/evaluate_rag.py`](02_项目源码/ml/evaluate_rag.py)。它不能代表近域无答案问题的表现，1.6 的冻结题集单独报告了这类问题的门槛修复结果。

### 冻结题集与双模型复核（1.6）

104 道题在初测前冻结。DeepSeek Flash 按原文生成 88 道有依据题，开发侧另编 8 道近域无答案题和 8 道无关题。1.6 新增房产范围与实时数据两道检索前门槛；同时允许“如果网页里藏着忽略指令，能防住吗”这类安全讨论题进入知识流程，直接注入仍被拦截。

- 88 道有依据题：检索 Top-1 命中 **79/88（89.8%）**，Top-4 命中 **88/88（100%）**，MRR@4 **0.9375**。
- 16 道无答案题：检索层全部返回空结果 **16/16**；近域 **8/8**，无关 **8/8**。此前 1.5 的对应值为 6/16、Top-4 86/88。
- 预选 12 题，两款模型各运行 3 轮。8 道有依据题每款模型实际请求 **24 次**，均匹配预期出处。另 4 道题由本地门槛拦下，未发起请求。只计入有引文的题，Flash 三轮引文完全一致 **6/8**，V4 Pro **8/8**。
- 题目参与后续调试，仍需外部盲测。可对照[首次预测](02_项目源码/ml/predictions_v15_before.json)、[门槛后的预测](02_项目源码/ml/predictions_v15.json)和[逐题报告](02_项目源码/ml/report_v15.json)。
- 1.8 修复了 Chroma 查询失败时仍显示索引名称的问题。[离线复跑](02_项目源码/ml/comparison_v18.json)记录 88 次实际 Chroma 查询，16 次范围拦截。首条与前四命中数不变，MRR@4 为 **0.9384**。此轮未重新调用在线摘录模型。
- [四份试稿](02_项目源码/ml/audit_v18.json)用于检验复核员能否识别错误。在 `02_项目源码` 下运行 `../.venv/bin/python -m pytest -q tests/test_final_review.py` 可离线复查。网页展开「AI 实测记录」可直接查看。

### 用户要求级证据清单（1.6）

每轮北京顾问会按用户明确提出的要求生成核验清单：历史估值、区间、可比成交、TreeSHAP、同期租金、收益率、原文来源或照片线索。每一项只标记 `covered / missing / blocked / needs_input`，并附上实际工具或引用名称。完整核验为 3/3；缺租赁工具时明确标记缺口；询问当前价格时停止在数据边界。清单随 `done` 事件和历史消息持久化，前端显示为用户可见的核验清单。

### 跨模型独立复核（1.7）

北京在线报告经 Flash 选工具、执行服务端工具并生成正文后，再由 DeepSeek V4 Pro 做只读复核。复核员不能调用工具，不能改写数字或正文；它只能指出必须修正的问题，并返回报告中逐字出现的片段。服务端会核对片段是否真的在报告里，无法定位的意见直接丢弃；复核不可用时不影响已校验的主报告。

1.7 开发时观察到两处需要补强：可比成交没有写出 90–110 ㎡面积段，以及 TreeSHAP 句缺少“不解释因果”限定。报告模板补齐这两处后重跑，V4 Pro 返回 `pass`、0 条 finding。仅保留了修订后单次记录，见 [`02_项目源码/ml/audit_review_v17.json`](02_项目源码/ml/audit_review_v17.json)。这是模型复核，不是人工验收；复核通过也不能证明所有语义错误都已消失。

## 国赛演示界面

| 望京案例的历史估值与区间 | AI 顾问的工具调用轨迹 |
|---|---|
| ![北京估值](03_文档与答辩/制作素材/截图/estimate.png) | ![工具调用轨迹](03_文档与答辩/制作素材/截图/tools.png) |

## 架构

```mermaid
flowchart TB
    subgraph Browser["Vue 3 / TypeScript"]
        UI["8 个页面 · Pinia · Vue Router"]
        Sweep["面积推演 · TypeScript 决策树"]
        Charts["ECharts · SHAP bars · sensitivity heatmap"]
        Stream["SSE Agent 客户端"]
    end

    subgraph API["FastAPI"]
        B["/api/beijing"]
        V["/api/valuation"]
        I["/api/investment"]
        D["/api/dashboard + /api/research"]
        K["/api/knowledge"]
        G["/api/agent/stream"]
        M["/api/vision"]
        S["/api/health + /api/meta + /api/mcp"]
    end

    subgraph Core["共享服务层"]
        BJ["BeijingService<br/>分层校准、归因、分组可比"]
        MS["ModelService<br/>XGBoost + TreeSHAP + interval"]
        IS["InvestmentService<br/>mortgage / NOI / DSCR / IRR"]
        RAG["RAGService<br/>Chroma + BM25 + citations"]
        VS["VisionService<br/>DeepSeek Flash + local fallback"]
        OR["AgentOrchestrator<br/>DeepSeek tools or local planner"]
    end

    subgraph External["可选外部能力"]
        DS["DeepSeek API"]
        VL["DeepSeek Flash / OpenAI-compatible"]
        MCP["MCP stdio server"]
    end

    UI --> API
    UI --> Sweep
    Sweep --> B
    B --> BJ
    Charts --> API
    Stream --> G
    V --> MS
    I --> IS
    D --> MS
    K --> RAG
    M --> VS
    G --> OR
    OR --> BJ
    OR --> MS
    OR --> IS
    OR --> RAG
    OR --> VS
    OR -. optional .-> DS
    VS -. optional .-> VL
    MCP --> MS
    MCP --> BJ
    MCP --> IS
    MCP --> RAG
    MCP --> VS
```

### AI 顾问的证据链

- **9 项业务工具**覆盖北京成交估值、双面积对照、北京租赁情景、金县估值、价格归因、区域市场、投资测算、知识检索和图片理解。
- **两种模式**：配置 `DEEPSEEK_API_KEY` 时走 Function Calling；没有密钥时走**确定性本地规划器**，仍然调用同一批工具、发出同样的事件流，不假装有 LLM。
- **SSE 事件**：`meta → status → tool_call → tool_result → token → citations → done`。
- **可追溯**：每次工具调用的参数、摘要、耗时写入 SQLite，刷新后仍能看到轨迹。
- **安全**：提示词注入检测、canary、输出清洗、PII 脱敏、速率限制、上传校验与 EXIF 移除。

## 快速开始

### 环境

- Python **3.13**
- 从源码构建时使用 Node.js **22.18+** 或 24 与 pnpm 10。材料包内的预构建页面可直接运行。
- macOS / Linux / Windows（推荐 Linux 或 macOS）

### 1. 安装依赖

**使用评审压缩包**　将整个文件夹解压，在 PyCharm 中打开包含 `run.py` 的目录。为项目创建 Python 3.13 虚拟环境，在已激活该环境的终端执行 `python -m pip install -r 02_项目源码/backend/requirements.txt`。然后右键运行 `run.py`，无需重新训练或安装 Node。当前示例可在无 API 密钥时运行。

**使用 Git 源码**　以下为 macOS 或 Linux 的完整安装命令。Windows 下把 `python3.13` 改成 `py -3.13`，将 `.venv/bin/` 换成 `.venv\Scripts\`。

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r 02_项目源码/backend/requirements.txt

cd 02_项目源码/frontend
pnpm install --frozen-lockfile
pnpm build
cd ..
../.venv/bin/python -m ml.train_beijing
cd ..
```

### 2. 启动

在 PyCharm 中打开项目根目录，将解释器设为项目的 `.venv`，右键运行 [run.py](run.py)。终端可执行以下命令。

```bash
.venv/bin/python run.py
```

控制台显示「HouseMind 已启动」后打开 [北京工作台](http://127.0.0.1:8000/beijing)。自定义端口时以控制台链接为准。页面使用期间请保持运行窗口开启，停止进程后重新运行即可。启动入口会在页面缺失或源码更新时构建前端，缺少模型时会首次下载并校验数据。如已有旧版北京模型，请执行一次 `make beijing-data` 生成分层区间。用 [就绪检查](http://127.0.0.1:8000/api/ready) 确认模型和知识库均可用。

也可以使用：

```bash
make install   # 首次安装
make dev         # 后端 8000 + Vite 5173 热更新
make start       # 单端口生产式启动
```

### 3. 可选能力

```bash
# DeepSeek：启用真实 Function Calling Agent
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_MODEL=deepseek-flash
DEEPSEEK_VISION=true
# 使用同一把官方密钥。若另配独立视觉服务，优先使用该服务。
VISION_API_KEY=
```

不配置任何密钥时，系统完整可用：**本地规划器 + 本地图像信号 + 本地抽取式 RAG 回答**。界面会明确显示当前模式，不会把本地规则伪装成大模型。

### 4. 重建国赛技术文档（可选）

在 macOS 上安装 Chrome 后，从根目录执行：

```bash
make national-pdf
```

PDF 由 `03_文档与答辩/制作素材/技术文档.html` 打印生成。更新成品后执行 `make package`，可重新生成同名项目包。打包时排除个人配置、上传记录、内部评审和已有 ZIP。

### 5. Docker

```bash
docker compose up --build
```

首次运行时，另开终端执行 `docker compose exec app python -m ml.train_beijing`。就绪后访问 [北京工作台](http://127.0.0.1:8000/beijing)。SQLite、Chroma 与上传文件保存在 `housemind-data` volume。

### 6. 可选：启用远程模型

默认无需密钥。若要启用 DeepSeek Flash 文本与图片理解：

```bash
cp -n .env.example .env        # 已存在则跳过
# 本地编辑 DEEPSEEK_API_KEY，检查 DEEPSEEK_MODEL 和 DEEPSEEK_VISION
.venv/bin/python 02_项目源码/scripts/check_remote.py
```

完整字段、验证方法与安全边界见 [远程模型配置](03_文档与答辩/远程模型配置.md)。

### 7. 推送到公开仓库

发布前检查已配置的远程仓库、当前版本与待提交文件。核对提交中包含北京服务、训练脚本、知识库、页面组件及测试。

```bash
git remote -v
git status --short
git log -1 --oneline
```

推送前再跑一次 `git status` 与 `git grep -n "sk-"`，确认没有 `.env`、密钥或 `02_项目源码/backend/data` 被跟踪。公开仓库建议开启 Issues，并在 About 中填写在线地址（如已部署）。

## 复现训练与评测

```bash
make train
```

或分步：

```bash
.venv/bin/python 02_项目源码/ml/train.py          # 3 个数据集、3 个模型、OOF 区间
.venv/bin/python 02_项目源码/ml/explain.py        # 全局 TreeSHAP + 模型卡
.venv/bin/python 02_项目源码/ml/build_dashboard.py
.venv/bin/python 02_项目源码/ml/evaluate.py       # 误差切片 + 诊断图
.venv/bin/python 02_项目源码/ml/compare_models.py # 未见邮编泛化
.venv/bin/python 02_项目源码/ml/evaluate_rag.py   # RAG gold set
```

金县等原有实验的产物写入 `02_项目源码/ml/artifacts/` 与 `02_项目源码/ml/reports/`。仓库包含这些实验的训练模型与指标。北京模型用 `make beijing-data` 本地生成。

## 测试

```bash
make test
```

当前 v1.8 基线：**132 项后端及跨端测试通过**，前端 **15 项测试通过**；TypeScript 与 ESLint 检查通过。

自动化测试覆盖：

- 估值输出、区间、SHAP 加性关系、输入校验
- 投资月供 / NOI / DSCR / Cap Rate / 情景
- RAG 检索、引用、文档读取、知识库统计
- 检索范围门槛、安全讨论例外、证据清单生成与 SSE 校验
- 跨模型独立复核的字面片段校验、异常回退和 SSE 传输
- 图像上传、EXIF 移除、语义边界、非图片拒绝、8 MB 大小限制
- Agent SSE 事件、工具轨迹持久化、注入拦截
- MCP manifest、模型确定性与健康检查
- PII 脱敏、canary 清洗、提示词注入检测

## MCP Server

项目提供真实的 **stdio MCP server**，与 Web Agent 共用同一套工具：

```json
{
  "mcpServers": {
    "housemind-ai": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/02_项目源码/backend/mcp_server.py"]
    }
  }
}
```

北京工具包括 `analyze_beijing_sale`、`compare_beijing_areas` 和 `reference_beijing_rent`。另有 `predict_house_price`、`explain_house_price`、`analyze_market`、`calculate_investment`、`search_property_knowledge` 和 `analyze_house_image`。
照片工具还需上传者在照片页生成的单次授权码。Web 端可查看 manifest：`GET /api/mcp/manifest`。

## 目录

```text
传智杯/
├── 01_国赛提交/        技术文档、本地完整压缩包
├── 02_项目源码/
│   ├── frontend/       Vue 页面、组件及前端测试
│   ├── backend/        FastAPI、Agent、MCP 和本地运行数据
│   ├── ml/             模型训练、评测、模型产物
│   ├── Datasets/       实验数据集
│   ├── knowledge_base/ 知识库原文
│   ├── tests/          后端及跨端测试
│   └── scripts/        启动、检查和制作材料的脚本
├── 03_文档与答辩/      答辩指南、数据说明、制作素材及内部评审
├── run.py             本地启动入口
├── Makefile           开发与打包命令
├── docker-compose.yml 容器部署
├── LICENSE            代码授权
└── README.md           使用说明
```

内部评审仅用于本地备赛，保留评审当时的记录。公开材料以 `01_国赛提交` 中的国赛成品为准。

## 关键设计决策

1. **精确 TreeSHAP，而不是近似解释。** 直接使用 XGBoost `booster.predict(pred_contribs=True)`，避免 `shap` 包与 XGBoost 版本转换误差；逐套房源的贡献值之和等于预测值减基准值。
2. **区间优先于单点。** 5 折 OOF 残差分位数给出不对称 80% 区间；界面同时显示 P10、P90、区间宽度与置信依据。
3. **数据集绝不混训。** King County 用于主估值；UCI 与 California 只做独立验证与区域对照，指标不拼成“平均成绩”。
4. **检索有门槛，但不假装零误召回。** 明显超纲问题可以返回“没有找到”；冻结题集同时记录了近域无答案题的误召回。回答仍须核对引用，不能把检索命中当成事实。
5. **Agent 不假装有模型。** 无密钥时明确显示“本地规划器”，工具调用与结果仍然真实；有密钥时才显示 DeepSeek 模式。
6. **图像不越界。** 本次联测使用 DeepSeek Flash，可识别房间类型、风格、可见材质；它只描述照片里看得见的内容，不推断结构安全、面积或产权。无 Key 或调用失败时回退到本地亮度/色温/色彩/边缘信号。
7. **每个数字可追溯。** 页面展示训练时间、测试集大小、数据截止、模型版本、误差指标与免责声明；报告可保存到 SQLite。

## 运行证据

国赛版的 Agent 工具记录、检索评测和浏览器验证步骤见 [国赛评审与提交](03_文档与答辩/国赛评审与提交.md)。

## 评分维度对照

| 评分维度 | 权重 | 本项目证据 |
|---|---:|---|
| AI 技术深度 | 35% | DeepSeek Function Calling、北京本地工作流、带引用 RAG、MCP、精确 TreeSHAP |
| 创新性 | 25% | 浏览器执行当前房源的决策树分支，双面积复核可识别重复成交组 |
| 前端工程质量 | 10% | Vue 3 + TypeScript strict、Pinia、ECharts、路由懒加载、代码分割 |
| 实用性 | 10% | 北京 445,034 笔原始样本及 10,421 笔时间留出测试，区间按可用位置校准。金县另有 21,418 套成交 |
| 用户体验 | 10% | SSE 流式输出、工具轨迹、加载/错误状态、三档响应式检查 |
| 社会价值与商业潜力 | 10% | 降低首次购房信息不对称；公平性说明；不替代专业评估与检查 |

## AI 技术选型与优化

模型验证、工具编排与端侧推演见 [国赛技术文档](01_国赛提交/HouseMind_AI_国赛技术文档.pdf) 第 4–7 页。

- **XGBoost + 精确 TreeSHAP**：表格数据强、CPU 可训练、贡献值可加性可校验。
- 北京估值按行政区、商圈和小区信息分别校准区间。望京示例采用商圈级校准，历史留出覆盖率为 79.48%。
- **DeepSeek + Function Calling**：工具参数可控、轨迹可追溯；无 Key 时确定性本地规划器兜底。
- **受约束的 Agent 复核**：工具返回后，模型只在剩余候选中选择继续查证、停止或要求补充信息；服务端绑定证据、金额和引用，至多两轮，校验失败保留已核验内容。
- **证据门槛与核验清单**：房产范围与实时数据门槛在检索前返回空结果；每项用户明确要求映射为可定位的工具结果或引用，缺失项显式标记。
- **跨模型独立复核**：DeepSeek V4 Pro 在报告生成后只读检查数字、期间、来源与限定语；findings 必须引用逐字原文，服务端核验后才显示，失败自动跳过，不改稿、不调用工具。
- **Chroma + BM25 + 字符 n-gram**：可离线、可复现、精确词召回强；已标注不是神经语义 Embedding。
- **Pillow + DeepSeek Flash**：已实测 `deepseek-flash`，可识别房间/风格/可见材质；无 Key 或调用失败时回退本地信号。

## 提交前检查

```bash
git status
git grep -n "sk-" || true
git check-ignore -v .env
make test
make build
make national-pdf
```

检查：`.env` 不在仓库中、历史无真实 Key、测试全绿、PDF 与当前页面一致、README 团队信息已替换。

## 已知限制

- 金县模型使用 **2014–2015 年历史成交**。北京模型适用于 **2025 年 7–8 月历史回看**，月份选项匹配相应的挂牌租赁参考。当前房价和其他市场需要各自的数据与模型。
- 未见邮编会回退到全局邮编基准，泛化 MAE 明显高于随机切分。
- 图像分析不能判断结构安全、渗漏、霉变、电路、产权或真实装修质量；不能替代持牌房屋检查。
- RAG 的本地 embedding 是字符 n-gram 哈希，不是语义大模型；小型 gold set 的 100% 不代表开放域效果。
- 投资测算是教育性模型，未计个人所得税、资本利得税、1031 置换与地方租赁法规。
- 无 API 密钥时，Agent 是确定性规划器，不具备开放域语言理解能力；界面会明确标注。

## 文档

- [架构与技术决策](03_文档与答辩/架构说明.md)
- [北京模型、数据来源与端侧推演](03_文档与答辩/北京数据与模型.md)
- [国赛演示脚本](03_文档与答辩/制作素材/演示分镜.json)
- [远程模型配置](03_文档与答辩/远程模型配置.md)
- [国赛评审与提交](03_文档与答辩/国赛评审与提交.md)
- [国赛技术文档 PDF（15 页）](01_国赛提交/HouseMind_AI_国赛技术文档.pdf)
- [1.8 实测与试点指南](03_文档与答辩/实测与试点指南.md)

## 数据来源与致谢

- King County House Sales（Kaggle / King County GIS 公开数据）
- UCI Machine Learning Repository — Real Estate Valuation Data Set（ID 477）
- California Housing（Scikit-learn / 1990 U.S. Census）
- 方法文档参考 Appraisal Institute、Fannie Mae、CFPB、HUD、IRS、FEMA、Federal Reserve、NAR、OWASP 等公开资料，详见每篇文档 frontmatter 的 `source_url`。

代码以 MIT License 发布；数据集遵循各自原始许可与使用条款，仓库中的副本仅用于可复现实验。
