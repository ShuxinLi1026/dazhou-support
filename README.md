# 答舟智能客服

面向电商咨询的多 Agent 客服应用。它先判断用户在问什么，再检索知识库、查询订单和物流，或生成投诉工单，最后整理成一条回复。支持网页、HTTP API、SSE 和命令行。

**技术栈** · Next.js · FastAPI · LangGraph · Chat Completions

| 试着问 | 能看到什么 |
| --- | --- |
| 智能蓝牙耳机 Pro 续航多久？ | 从演示知识库检索商品信息 |
| 查询订单 ORD-001 | 查看发货状态和订单金额 |
| ORD-001 到哪里了？ | 查看承运方和运单号 |
| 我要投诉 | 生成带编号、类别和摘要的工单 |

## 快速开始

以下命令使用 Windows PowerShell，需要 Git、Python 3.13、Node.js 22 和 npm。

### 1. 安装依赖

```powershell
git clone https://github.com/ShuxinLi1026/dazhou-support.git
Set-Location dazhou-support
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -c backend/constraints.txt
npm.cmd --prefix frontend ci
```

### 2. 选择模型

使用真实模型时，复制 [配置示例](backend/.env.example) 到 `backend/.env`，填写 `LLM_API_KEY`、`LLM_BASE_URL` 和 `LLM_MODEL`。模型服务需要兼容 Chat Completions，并支持 JSON 输出和工具调用。`LLM_BASE_URL` 填接口基址，由程序追加 `/chat/completions`。

<details>
<summary>没有 API Key 时，使用本地演示模型</summary>

在一个终端从项目根目录启动演示模型，并保持终端运行。

```powershell
.\.venv\Scripts\python.exe scripts/fixed_model.py --port 18080
```

在另一个终端设置以下变量，再在同一个终端启动后端。本地演示模型为内置场景提供固定回包。

```powershell
$env:LLM_BASE_URL = 'http://127.0.0.1:18080/v1'
$env:LLM_MODEL = 'local-test-model'
$env:LLM_API_KEY = 'local-test-only'
$env:NO_PROXY = '127.0.0.1,localhost,::1'
```

</details>

### 3. 启动前后端

从项目根目录进入 `backend`，启动 API。使用本地演示模型时，请在上一步已设置变量的终端运行。

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

在新终端回到项目根目录，启动网页。

```powershell
$env:NEXT_PUBLIC_API_BASE = 'http://127.0.0.1:8000'
npm.cmd --prefix frontend run dev
```

打开 [客服页面](http://localhost:3000)，输入 `查询订单 ORD-001`。演示订单已发货，金额为 299 元。点击 **Agent 处理过程** 可以查看该轮咨询经过的节点。API 启动后也可以打开 [接口文档](http://127.0.0.1:8000/docs)。

## API 与命令行

| 方法与路径 | 用途 |
| --- | --- |
| `GET /api/health` | 检查服务状态，返回 `{"status":"ok"}` |
| `POST /api/chat` | 接收 `message`（1–2000 字符），返回 `reply`、`intent`、`thought_chain` 和 `escalation_ticket` |
| `POST /api/chat/stream` | 接收相同的请求体，通过 SSE 返回处理步骤、完整回复和结束事件，生成工单时也会推送工单事件 |

用 PowerShell 发送一条订单查询。

```powershell
$body = @{ message = '查询订单 ORD-001' } | ConvertTo-Json -Compress
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/chat' `
  -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

若只想在终端对话，在 `backend` 目录运行 `..\.venv\Scripts\python.exe -X utf8 -m app.cli`。输入 `/help` 查看命令，输入 `/quit` 退出。本地演示模式下，CLI 所在终端也需要设置上面的模型变量。

## 工作流程

```mermaid
flowchart LR
    A[接收问题] --> B[识别咨询意图]
    B --> C[检索知识库]
    B --> D[调用业务工具]
    B --> E[生成投诉工单]
    C --> F[汇总回复]
    D --> F
    E --> F
```

项目默认使用 `DATA_PROVIDER=demo`，内置演示商品、订单、物流和售后知识。接入自己的数据时，提供一个可导入的无参类，实现 [ECommerceDataProvider 接口](backend/app/data/base.py)，再把 `backend/.env` 中的 `DATA_PROVIDER` 设为 `module.path:ClassName`。

## 本地检查

以下命令从项目根目录运行。集成检查会临时启动本地演示模型，验证聊天接口、SSE 和 CLI。

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
Pop-Location
.\.venv\Scripts\python.exe scripts/replay.py
npm.cmd --prefix frontend run lint
```
