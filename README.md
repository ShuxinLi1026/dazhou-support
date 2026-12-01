# 答舟智能客服

输入一个问题，客服会先判断类型，再查知识、查业务数据或生成投诉工单，最后给出回复。网页、普通 HTTP、SSE 和 CLI 共用同一套 LangGraph 流程。

本项目按 [完整复现计划](../ai-customer-service-agent/docs/REA项目分析与完整复现计划.md) 独立实现。原版基线提交为 `9a7888023b5bc64b9bf0ca78ce9e94dc750aec42`。本机验收见 [复现记录](docs/复现记录.md)。

## 本机运行

以下命令使用 Windows PowerShell，需安装 Python 3.13、Node 22 和 npm。先在仓库根目录安装依赖。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -c backend/constraints.txt
npm.cmd --prefix frontend ci
```

三个终端各自从仓库根目录运行。第一个终端运行固定模型服务，无需联网或凭据。它只响应这套演示的固定规则。

```powershell
.\.venv\Scripts\python.exe scripts/fixed_model.py --port 18080
```

第二个终端运行后端。

```powershell
$env:LLM_API_KEY = 'local-test-only'
$env:LLM_MODEL = 'local-test-model'
$env:LLM_BASE_URL = 'http://127.0.0.1:18080/v1'
$env:NO_PROXY = '127.0.0.1,localhost,::1'
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

第三个终端运行前端。

```powershell
$env:NEXT_PUBLIC_API_BASE = 'http://localhost:8000'
npm.cmd --prefix frontend run dev
```

打开 [聊天页](http://localhost:3000)。可以试试“你们有什么产品？”、“查询订单 ORD-001”、“ORD-001 到哪里了？”、“怎么退货？”、“我要投诉”和“你好”。展开 **Agent 处理过程** 可以查看本轮走过的节点。

若要使用真实模型，在 `backend/.env` 配置 `LLM_API_KEY`、`LLM_BASE_URL` 和 `LLM_MODEL`，格式见 [配置示例](backend/.env.example)。模型需要支持 Chat Completions 的 JSON 输出和工具调用。从新终端启动后端，服务会读取该文件。`DATA_PROVIDER` 默认是 `demo`，也支持 `module.path:ClassName` 指定实现 [数据接口](backend/app/data/base.py) 的无参类。

## 其他入口

- `GET /api/health` 检查服务是否可达。`POST /api/chat` 输入 `{"message":"查询订单 ORD-001"}`，返回回复、意图、处理步骤和可选工单。
- `POST /api/chat/stream` 接受同一请求体，先发分流开始事件，再发完成步骤、完整回复、可选工单和结束事件。
- CLI 在 `backend` 中执行 `..\.venv\Scripts\python.exe -X utf8 -m app.cli`。固定模型模式下，在 CLI 终端设置对应的 `LLM_*` 变量。进入后用 `/help` 查看命令，输入 `/quit` 退出。

## 重放验收

固定模式会自动启动临时的本机模型服务和后端。可只验复现版，也可传入原版 `backend` 路径和独立 Python 环境逐项对照。

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
Pop-Location
.\.venv\Scripts\python.exe scripts/replay.py

# 路径可指向固定提交的原版归档或干净检出
.\.venv\Scripts\python.exe scripts/replay.py --reference-backend .local/reference-source/backend --reference-python .local/reference-venv/Scripts/python.exe
```

配好真实模型后，运行以下命令对照原版与复现版的六个问题。脚本读取当前环境或 `backend/.env`，报告写入 `.local/replay-real/report.json`。

```powershell
.\.venv\Scripts\python.exe scripts/compare_real_model.py --reference-backend .local/reference-source/backend --reference-python .local/reference-venv/Scripts/python.exe
```

某一题遇到模型连接故障时，可在同一命令末尾加 `--question '怎么退货？'` 只重跑这一题。单题报告默认保存在 `.local/replay-real` 的独立子目录。

## 部署

使用 Docker Compose 时，在仓库根目录执行 `docker compose --env-file backend/.env up --build`。前端默认对浏览器使用 `http://localhost:8000`。跨机器部署时，在构建前设置 `NEXT_PUBLIC_API_BASE` 为用户浏览器可达的后端地址。Render 使用仓库根目录的 `render.yaml`，Vercel 以 `backend` 为项目根目录。
