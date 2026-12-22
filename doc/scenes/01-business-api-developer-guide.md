# 场景 1 开发接入手册：业务系统通过 API 调用 Octop 企业专家

本文面向业务系统开发人员。目标是让开发人员只阅读本文和接口契约即可完成接入，不需要通过阅读本仓库的 `app.py`、前端 JavaScript 或 CSS 来反推调用方式。

本文区分三类信息：

- **Demo 已实现**：当前仓库代码实际采用的方式。
- **生产建议**：正式系统接入时应采用的工程设计。
- **待按部署版本确认**：依赖 Octop 版本、部署配置或具体专家能力，不能仅凭 Demo 推断为稳定公共契约。

## 1. 接入前先确定职责边界

场景 1 的调用链是：

1. 业务系统查询数据、校验用户权限、准备本次任务所需的数据和附件。
2. 业务系统后台调用指定的 Octop 企业专家。
3. 专家对已提供的数据进行理解、分析、归纳和汇总。
4. 专家按约定格式返回结果。
5. 业务系统校验结果、保存记录、展示结果，并决定是否进入后续流程。

**系统专家是业务系统的智能处理组件，不是业务流程执行引擎。**

系统专家适合：
- 对业务系统已准备好的数据进行分析、判断、归纳和汇总。
- 对已提供的合同、发票、图片等材料进行内容分析。
- 生成摘要、风险列表、建议和结构化结果。

不应把以下工作整体交给系统专家：
- 自行查询业务数据库或遍历业务系统接口，收集完成任务所需的全部数据。
- 自行编排几十个业务步骤，替代业务系统维护完整流程状态。
- 负责业务权限判断、审批、最终业务决策或官方记录写入。
- 将原本需要几十分钟的完整业务流程包装成一次专家调用。

如果完整业务处理较复杂，应由业务系统先拆分流程，准备好每个独立分析任务的输入，再分别调用专家。专家可以在单项分析内部进行必要推理和有限工具调用，但任务目标、输入范围和输出契约必须明确。

## 2. 接入前准备

业务系统开发前需要从 Octop 管理员取得：

| 配置项 | 含义 | 说明 |
|---|---|---|
| Octop 服务地址 | Octop 对外 API 地址 | 例如 `https://octop.example.com`，不要带末尾多余路径 |
| 服务调用账号 | 后台调用 Octop 的专用账号 | 不使用员工个人账号和密码 |
| 服务调用密码 | 对应服务账号密码 | 只保存在后端密钥配置中 |
| 企业专家 ID | 目标专家的 ID | 由管理员提供，不能依赖前端传入任意 ID |
| 专家输入约定 | 专家需要哪些字段、文件和上下文 | 与专家配置负责人共同确认 |
| 输出 Schema | 专家返回的 JSON 字段、类型和枚举 | 作为业务系统校验依据 |
| 工具权限范围 | 专家允许使用的 Skill、MCP 和工具 | 仅开放本任务需要的能力 |

### Demo 环境变量

仓库提供 `.env.example`：

| 环境变量 | 必填 | 用途 |
|---|---|---|
| `OCTOP_BASE_URL` | 实际调用 Octop 时必填 | Octop 服务地址 |
| `OCTOP_USERNAME` | 实际调用 Octop 时必填 | 服务账号 |
| `OCTOP_PASSWORD` | 实际调用 Octop 时必填 | 服务账号密码 |
| `OCTOP_AGENT_ID` | 实际调用 Octop 时必填 | 企业专家 ID |
| `OCTOP_ATTACHMENTS_DIR` | 否 | Demo 从该本机目录读取附件 |

本地启动：

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
# 复制 .env.example 为 .env，并填写配置
python -m uvicorn app:app --host 127.0.0.1 --port 18781
```

演示页面（场景 1 两个案例都在首页「场景 1」下面）：
- 首页：`http://127.0.0.1:18781/`
- 场景 1 案例 A 访客报销：`http://127.0.0.1:18781/scenes/visitor-bx/`
- 场景 1 案例 B 客户分析（多一份 HTML 附件）：`http://127.0.0.1:18781/scenes/customer-analysis/`

未配置 Octop 地址、账号或专家 ID 时，Demo 会走本地模拟逻辑；页面显示模拟结果不代表 Octop 调用成功。

## 3. Demo 对外提供的业务后台接口

注意：以下是**本仓库 Demo 自己提供给浏览器的接口**，不是 Octop 的 API。正式业务系统可以采用不同的路由名称，但建议保留相同的职责分层。

### 3.1 查询 Demo 运行状态

`GET /api/status`

响应示例：

```json
{
  "octop_live": true,
  "octop_base": "https://octop.example.com",
  "agent_id": "system-oa",
  "attachments": ["invoice-001.pdf", "invoice-002.png"],
  "attachments_dir": "D:/octop-demo/attachments"
}
```

字段说明：

| 字段 | 含义 |
|---|---|
| `octop_live` | Demo 是否具备调用 Octop 的基础配置；不是 Octop 健康检查 |
| `octop_base` | 配置的 Octop 地址 |
| `agent_id` | 配置的专家 ID |
| `attachments` | Demo 附件目录中识别到的文件名 |
| `attachments_dir` | Demo 本机附件目录 |

### 3.2 发起单据分析

`POST /api/analyze`

请求头：

```http
Content-Type: application/json
```

请求示例：

```json
{
  "scene": "visitor-bx",
  "document": {
    "bill_no": "SMCBX2026100014",
    "title": "访客报销单",
    "applicant": "员工A",
    "company": "示例公司",
    "cost_center": "研发部",
    "currency": "人民币",
    "total": 13.0,
    "lines": [
      {
        "date": "2026-10-22",
        "item": "交通费",
        "amount": 13.0,
        "approved": 13.0,
        "tax": 0,
        "net": 13.0,
        "product_line": "产品线A",
        "usage": "客户拜访",
        "report_no": "BX-001",
        "cost_center": "研发部",
        "invoice": "有"
      }
    ]
  }
}
```

字段说明：

| 字段 | 类型 | 说明 |
|---|---|---|
| `scene` | string，可选 | Demo 场景标识，当前示例为 `visitor-bx` |
| `document` | object，可选 | 本次待分析的业务数据，优先使用 |
| `bill` | object，可选 | 兼容字段；未提供 `document` 时使用 |
 
当前 Demo 的实际行为：
- `document` 和 `bill` 都未提供时，使用代码内置的演示单据。
- 配置完整时，后台登录 Octop、创建 Thread、上传附件（如有）、发送一个 `user_turn`，等待执行结束并解析结果。
- 未配置 Octop 基础信息时，返回本地模拟结果。
- 当前接口是同步接口：HTTP 请求会一直等待专家执行结束后才返回。它没有返回任务 ID，也没有实现后台队列、回调或断线恢复。

### 3.3 成功响应示例

```json
{
  "source": "octop",
  "parse_ok": true,
  "thread_id": "thread-id-returned-by-octop",
  "agent_id": "system-oa",
  "summary": "员工A提交交通费用报销，金额13元。",
  "risks": [],
  "suggestion": "pass",
  "suggestion_label": "建议通过",
  "reason": "单据金额、费用明细和已提供材料未发现明显异常。",
  "attachments": ["invoice-001.pdf"]
}
```

字段说明：

| 字段 | 类型 | 含义 |
|---|---|---|
| `source` | string | `octop` 表示真实调用；`mock` 表示本地模拟 |
| `parse_ok` | boolean | 是否解析出结构化结果 |
| `thread_id` | string 或 null | 本次 Octop Thread ID |
| `agent_id` | string 或 null | 本次调用的专家 ID |
| `summary` | string | 分析摘要 |
| `risks` | string[] | 风险列表 |
| `suggestion` | enum | `pass`、`review`、`reject` |
| `suggestion_label` | string | 对应中文展示文案 |
| `reason` | string | 判断理由 |
| `attachments` | string[] | 本次 Demo 上传的附件名称 |

如果专家回复无法解析为 JSON，Demo 仍可能返回 HTTP 成功，但 `parse_ok=false`、`suggestion=review`。业务系统不能只根据 HTTP 200 判断分析成功，必须检查 `source` 和 `parse_ok`，并对字段做 Schema 校验。

### 3.5 场景 1 案例 B：专家产出 HTML 后如何取文件

与 3.2 的访客报销是**同一个场景**：业务后台一次调用专家，员工不进 Octop。差别只是专家除 JSON 外还会把 HTML（或 Markdown）写到工作区。**取文件用的是 Octop 接口，不是 Demo 的 `/api/artifacts`。**

**回合里必须能拿到具体文件路径。** Octop 不会在 `done` 后单独返回「附件列表」REST；业务系统依赖：

1. **专家 JSON 里的 `files[]`**（与专家设计方写入 Schema / 提示词，见下例）。
2. **同一轮 WebSocket** 里 `send_file_to_user` 等事件中的 `workspace_path`（协议细节以目标版本联调为准）。

完整可拷贝示例：[场景 1 带 files 的回合结果](examples/scene1-result-with-files.md)。

专家正文 JSON 示例（客户分析）：

```json
{
  "summary": "……",
  "risks": ["……"],
  "suggestion": "review",
  "reason": "……",
  "files": [
    {
      "path": "outbound/C-2024-0088-analysis.html",
      "filename": "C-2024-0088-analysis.html",
      "title": "客户分析报告"
    }
  ]
}
```

业务后台应：

1. 在 `user_turn` 里约定输出路径，并要求 `send_file_to_user`；同时让 JSON 带上 `files[].path`（上表）。
2. 回合结束后收集工作区相对路径，例如 `outbound/C-2024-0088-analysis.html`。
3. 用服务账号 Token 下载字节：

```http
GET {OCTOP_BASE_URL}/api/agents/{agent_id}/workspace/download?path=outbound/C-2024-0088-analysis.html
Authorization: Bearer <access_token>
```

响应体就是文件内容。路径不确定时可先：

```http
GET {OCTOP_BASE_URL}/api/agents/{agent_id}/workspace/tree?path=outbound
Authorization: Bearer <access_token>
```

4. 把字节写入**业务系统自己的**附件库，再给员工业务系统自己的查看地址。不要把 Octop 的 `workspace/download` 或 Token 交给浏览器。

本仓库假 OA 在完成第 4 步之后，页面上会出现 `/api/artifacts/{id}/....html`。那是 Demo 自己的转存地址，**不是 Octop API，不要写进生产对接契约**。Postman 请用集合「1.7 / 1.8」。

### 3.4 错误响应

Demo 使用 FastAPI 的 HTTP 错误响应。常见情况：

| HTTP 状态 | 含义 | 处理建议 |
|---|---|---|
| 400 | 缺少必要配置，例如未配置服务密码 | 检查后端配置 |
| 502 | Octop 登录、创建 Thread、上传附件、WebSocket 执行或网络访问失败 | 记录错误并按可重试性分类 |
| 500 | Demo 或运行环境未处理的异常 | 检查服务日志 |

Demo 当前把部分 Octop 错误信息放入响应 detail，仅适合本地联调。生产系统应返回稳定的业务错误码和简短提示，详细错误保留在受控服务端日志中；不得向浏览器返回凭证、Token 或敏感上游响应正文。

## 4. Demo 实际调用的 Octop 链路

当前 Demo 的后台调用顺序如下。此处列出是为了让开发人员理解链路和定位问题，不代表这些接口的所有参数在不同 Octop 版本中都已保证兼容。

| 顺序 | 请求 | 作用 |
|---|---|---|
| 1 | `POST /api/auth/login` | 使用服务账号登录，取得 `access_token` |
| 2 | `POST /api/agents/{agent_id}/threads?rebind=false` | 为本次任务创建新 Thread |
| 3 | `POST /api/agents/{agent_id}/upload` | 有附件时上传文件，取得工作区文件引用 |
| 4 | `WS(S) /api/agents/{agent_id}/chat/ws?token=...` | 发送 `user_turn`，接收专家执行消息 |
| 5 | 接收 `done` / `error` | 判断本轮结束或执行错误，提取文本；同时收集 `workspace_path` |
| 6 | `GET /api/agents/{agent_id}/workspace/download?path=...` | 专家写了 HTML/Markdown 时，按工作区路径下载文件字节 |

### 4.1 登录

请求：

```http
POST {OCTOP_BASE_URL}/api/auth/login
Content-Type: application/json

{
  "username": "<service-account>",
  "password": "<service-password>"
}
```

Demo 从响应 JSON 的 `access_token` 字段读取 Token，后续 HTTP 请求通过：

```http
Authorization: Bearer <access_token>
```

传递。Token 只允许保存在业务系统后台内存或安全凭证管理设施中。

### 4.2 创建独立 Thread

请求：

```http
POST {OCTOP_BASE_URL}/api/agents/{agent_id}/threads?rebind=false
Authorization: Bearer <access_token>
Content-Type: application/json

{}
```

Demo 从响应的 `thread_id` 字段取得 Thread ID。建议每个独立业务任务创建独立 Thread，并在业务系统保存 `task_id`、`business_id`、`agent_id`、`thread_id` 的关联。

独立 Thread 只隔离对话上下文，不自动证明专家记忆、工作区文件、外部工具数据或其他共享资源完全隔离。

### 4.3 上传附件

Demo 使用 multipart/form-data：

```http
POST {OCTOP_BASE_URL}/api/agents/{agent_id}/upload
Authorization: Bearer <access_token>
Content-Type: multipart/form-data

file=<binary>
```

Demo 识别的扩展名为：
- PDF：`.pdf`
- 图片：`.png`、`.jpg`、`.jpeg`、`.webp`、`.gif`

Demo 读取响应中的 `workspace_path`（兼容 `path`）以及 `filename`、`media_type`、`url`，然后将文件引用放入本轮消息。

上传接口响应字段、文件大小限制、工作区路径权限和文件生命周期，需按实际部署的 Octop 版本确认。

### 4.4 发送 user_turn

Demo 连接：

```text
wss://{host}/api/agents/{agent_id}/chat/ws?token=<access_token>
```

HTTP 使用 HTTPS 时采用 WSS；HTTP 时采用 WS。Demo 发送的核心消息结构：

```json
{
  "type": "user_turn",
  "text": "本次任务指令和业务数据",
  "thread_id": "本次创建的 thread id",
  "hitl_policy": {
    "mode": "allow_all"
  },
  "messages": [
    {
      "role": "user",
      "content": "本次任务文本"
    }
  ]
}
```

有附件时，`messages[0].content` 使用内容块数组：先放文本块，再放文件块或图片块。Demo 对图片使用 `type=image`，对其他附件使用 `type=file`，并传入上传得到的 `workspace_path` 等引用字段。

Demo 通过接收 WebSocket 消息累积文本，遇到 `done` 结束；遇到 `error` 视为执行失败。消息类型和附件内容结构属于需要按 Octop 目标版本联调确认的协议细节。

**安全提醒：** 当前 Demo 把 Token 放在 WebSocket URL 查询参数中，并使用 `allow_all`，且关闭 TLS 证书验证。这些是 Demo 当前实现，不应直接复制为生产安全配置。生产环境必须验证 TLS 证书；应避免 Token 出现在代理访问日志、错误日志和链路追踪中；HITL 策略应按任务风险配置，不应默认放开全部工具确认。

### 4.5 下载专家写出的文件

Octop 不返回给浏览器点的公开 URL。专家把 HTML/Markdown 写在工作区后，业务后台用同一服务账号下载：

```http
GET {OCTOP_BASE_URL}/api/agents/{agent_id}/workspace/download?path={workspace_path}
Authorization: Bearer <access_token>
```

`workspace_path` 来源（按实际回合取第一个有效值）：

- 提示词里约定的路径，例如 `outbound/{业务单号}-analysis.html`
- 专家 JSON 里的 `files[].path`
- WebSocket 帧中 `send_file_to_user` / `type=file` 的 `workspace_path`、`path`、`file_path`

路径不明时可先 `GET /api/agents/{agent_id}/workspace/tree?path=outbound`。Postman 对应「1.7」「1.8」，基址是 `{{octop_base}}`（例如实验室 `https://copilot.superic.com:8088`），不是 `http://127.0.0.1:18781`。

## 5. 附件接入说明

### 5.1 当前 Demo 的附件行为

当前 Demo 通过环境变量 `OCTOP_ATTACHMENTS_DIR` 指定**业务后台所在机器上的本地目录**。后台扫描该目录第一层中符合扩展名白名单的文件，并在每次点击“智能分析”时：

1. 读取目录内所有符合类型的文件。
2. 逐个调用 Octop 上传接口。
3. 将上传返回的文件引用与本轮单据文本一起发送给专家。
4. 在分析提示词中附上附件文件名，要求专家核对附件与单据内容。

浏览器没有直接上传文件给 Octop；文件由业务后台读取和上传。

### 5.2 当前 Demo 的重要限制

当前附件目录是全局配置，不是按业务单据或任务选择：
- 目录内所有匹配文件会随每次分析一起上传。
- 当前请求体没有附件 ID、附件列表或单独的文件上传接口。
- 目录内文件名会通过 `/api/status` 暴露给 Demo 页面。
- 多个不同业务单据共用一个附件目录时，存在把不相关附件一并发送给专家的风险。
- 上传后的工作区文件是否自动清理，当前 Demo 没有实现清理逻辑。

因此，**不要将当前全局目录方式直接用于生产 OA 或多用户并发环境**。

### 5.3 生产系统推荐方式

生产接入应由 OA 自己的附件服务管理文件和权限：

1. 员工上传附件到 OA，OA 先完成文件类型、大小、病毒扫描和业务权限校验。
2. OA 数据库保存附件 ID、业务单据 ID、存储位置、文件名、MIME 类型、大小和访问权限。
3. 创建分析任务时，OA 后台根据当前用户和业务单据权限，明确选出本任务允许使用的附件 ID 列表。
4. 后台只读取本任务附件，并逐个上传到 Octop。
5. 记录 Octop 返回的文件引用与本次任务 ID 的对应关系。
6. 只把本任务附件引用放入本次 Thread 的消息。
7. 按保留策略清理临时文件，并处理 Octop 工作区中的文件生命周期。

建议生产接口把附件显式放入请求，例如：

```json
{
  "task_id": "OA-2026-000123",
  "business_id": "BX-000123",
  "document": {
    "bill_no": "BX-000123",
    "applicant": "员工A",
    "total": 1200
  },
  "attachments": [
    {
      "attachment_id": "file-001",
      "filename": "invoice.pdf"
    },
    {
      "attachment_id": "file-002",
      "filename": "receipt.png"
    }
  ]
}
```

以上是**建议的业务系统接口契约示例**，不是当前 Demo 已实现的请求格式，也不是 Octop 上传接口的原生请求格式。

生产环境还必须验证：同一专家多个 Thread 并发上传文件时，工作区路径是否冲突、其他 Thread 是否可能访问该文件、文件引用是否具备访问控制，以及任务结束后如何清理。不能仅凭 Thread 独立就认定文件隔离已经完成。

## 6. 同步调用与生产异步任务

### 6.1 当前 Demo：同步调用

当前 `POST /api/analyze` 会一直等待 Octop 完成本轮执行后才返回。这便于联调和展示最小调用链，但存在以下限制：

- 浏览器 HTTP 请求需要保持等待。
- 专家执行时间越长，请求占用时间越长。
- 浏览器关闭、反向代理超时或网络中断时，前端可能拿不到结果。
- 当前没有任务队列、任务状态查询、后台 worker、完成回调和可靠恢复机制。

因此该 Demo 不代表生产环境应该同步等待专家完成。

### 6.2 生产建议：业务任务异步化

生产 OA 建议由业务系统先创建任务并立即返回任务 ID：

```text
OA 创建任务
  → 返回 task_id 和 queued 状态
  → 后台 worker 获取任务
  → 准备本任务数据和附件
  → 调用 Octop 专家
  → 保存 thread_id 和执行状态
  → 获取专家结果
  → 校验并保存结果
  → OA 页面查询任务状态或接收业务系统内部通知
```

建议业务系统至少提供以下接口（路由名称可按现有系统规范调整）：

| 业务系统接口 | 用途 |
|---|---|
| `POST /api/ai/tasks` | 创建分析任务，返回 `task_id` |
| `GET /api/ai/tasks/{task_id}` | 查询排队、执行、成功、失败等状态 |
| `GET /api/ai/tasks/{task_id}/result` | 获取已完成的结构化结果 |
| `POST /api/ai/tasks/{task_id}/cancel` | 请求取消尚未完成的任务（需确认底层执行是否真正停止） |

建议任务状态至少包括：`queued`、`running`、`succeeded`、`failed`、`timeout`、`cancel_requested`、`cancelled`。

每个任务记录唯一 `task_id`，并保存业务单据 ID、发起人、专家 ID、Thread ID、附件引用、创建时间、开始时间、结束时间、尝试次数和错误码。

超时只代表业务系统不再等待或将任务标记为超时，不代表 Octop 后台执行一定已经停止。重试前需要确认上一次执行状态，避免重复执行或重复回写。

## 7. 结果校验与业务安全

业务系统必须将专家输出视为**待校验的分析结果**，不是可信的业务指令。

- 校验 JSON 是否可解析、必填字段是否存在、字段类型和枚举是否合法。
- 对 `suggestion` 等字段做白名单校验；未知值按人工复核处理。
- 结果必须关联到原始 `task_id` 和业务单据 ID，不能依赖员工姓名或 Thread 标题。
- 写入业务库、推进流程、发送通知或执行审批前，重新执行业务权限和业务规则校验。
- 专家不能替代审批人，也不能自行决定最终业务状态。
- 失败、超时、结构化结果解析失败时，明确展示待处理状态，不得伪装成成功。

建议结果契约版本化，例如增加 `schema_version`，便于专家提示词或模型升级后兼容旧业务系统。

## 8. 并发、超时与资源治理

多个独立 Thread 可以使用同一个企业专家，但不能据此推断 Octop、模型服务和 MCP 已具备任意并发能力。

生产系统应由业务系统调度层控制：
- 全局并发上限和排队长度。
- 不同任务类型的并发配额。
- 单任务执行超时、工具调用上限和最大重试次数。
- 模型服务和 MCP 的限流、超时与熔断。
- 任务幂等，避免员工重复点击或业务事件重复投递导致重复执行。

系统专家应优先承担短时、边界明确的数据分析和汇总任务。业务系统应预先准备好数据，不要让专家连续调用大量工具去完成原本属于业务系统的查询和流程编排。确实需要长时间处理的任务，应拆分业务步骤，或明确作为长任务单独设计异步执行、进度监控和恢复机制。

## 9. 生产上线检查清单

- [ ] 使用专用服务账号或已验证的应用级凭证，不使用员工个人密码。
- [ ] Octop 凭证只保存在后端安全配置中。
- [ ] 恢复 TLS 证书校验，检查代理和网关日志是否会记录 Token。
- [ ] 专家 ID 由后端配置，不接受浏览器任意指定。
- [ ] 每个独立任务使用独立 Thread，并保存任务关联。
- [ ] 确认专家长期记忆、工作区、附件和 MCP 数据访问隔离边界。
- [ ] 生产附件按任务显式选择，禁止使用共享全局附件目录。
- [ ] 确认附件大小、类型、病毒扫描、授权和清理策略。
- [ ] 采用异步任务机制处理较长任务，不让浏览器连接承担长任务生命周期。
- [ ] 校验结构化输出，不把模型自然语言直接当作业务指令。
- [ ] 对写入、审批和通知设置业务系统人工确认与权限校验。
- [ ] 配置并发、超时、重试、幂等、监控和审计。
- [ ] 使用不同员工、不同单据和不同附件做并发隔离测试。

## 10. 与 Demo 代码的对应关系

开发人员不需要先读代码才能接入。若需要排查 Demo 实现，代码位置如下：

| 文件 | 用途 |
|---|---|
| `app.py` | Demo 后台接口、Octop 登录、Thread 创建、附件上传、WebSocket 调用和结果解析（场景 1 案例 A） |
| `scene1_customer.py` | 场景 1 案例 B：客户分析、转存 HTML、`view_url` |
| `scenes/visitor-bx/` | 场景 1 案例 A 访客报销页 |
| `scenes/customer-analysis/` | 场景 1 案例 B 客户分析页 |
| `.env.example` | Demo 环境变量模板 |
| `requirements.txt` | Python 依赖 |

代码用于验证和辅助理解；接口字段、生产安全要求和双方职责以场景文档及双方确认的接口契约为准。

---

**接入原则总结：业务系统准备数据、控制流程和权限；Octop 系统专家对已提供的数据进行智能分析、汇总并返回结构化结果。不要把完整、长时间的业务流程直接交给专家执行。**
