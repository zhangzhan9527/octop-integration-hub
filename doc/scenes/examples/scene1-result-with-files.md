# 场景 1 案例 B：专家回合如何带上「结果文件」路径

业务系统后台拿文件前，必须先知道**工作区相对路径**（如 `outbound/C-2024-0088-analysis.html`）。Octop 不会在回合结束时单独再调一个「列出本次附件」的 REST；路径来自**专家结构化 JSON** 与/或 **WebSocket 流里的工具事件**。正式项目应在与专家设计方确认的 Schema 里写明 `files[]`，并在提示词里要求 `send_file_to_user`。

## 1. 业务系统与专家约定的 JSON（回合正文）

客户分析 Demo 在提示词里要求专家在写完 HTML 后，**只再输出**如下形状的一个 JSON（字段名与专家配置一致后，BFF 可直接校验）：

```json
{
  "summary": "绍兴中科通信设备有限公司 YTD 312 万，完成率 65%，建议跟进回款与目标缺口。",
  "risks": ["年度目标缺口较大", "部分回款账龄拉长"],
  "suggestion": "review",
  "reason": "趋势尚可但现金与目标承压，需客户经理核实。",
  "files": [
    {
      "path": "outbound/C-2024-0088-analysis.html",
      "filename": "C-2024-0088-analysis.html",
      "title": "客户分析报告"
    }
  ]
}
```

| 字段 | 含义 |
|---|---|
| `files` | 可选；有产出文件时**必须**给出，便于无人解析 WS 时仍能下载 |
| `files[].path` | 专家工作区相对路径，下载时作为 `workspace/download?path=` 的参数 |
| `files[].filename` | 建议展示文件名 |
| `files[].title` | 业务系统展示标题（可选） |

`path` 与 `workspace_path` 二选一即可；本仓库 BFF 两种都认。

## 2. 专家执行过程中：send_file_to_user（WebSocket）

除 JSON 外，应在提示词里要求专家调用 `send_file_to_user`，`file_path` 与写入路径一致。业务后台在 **同一轮 WebSocket** 里扫描各帧，工具名或内容里会出现路径，例如（形状因 Octop 版本可能略有差异，以联调为准）：

```json
{
  "type": "tool_end",
  "name": "send_file_to_user",
  "content": {
    "workspace_path": "outbound/C-2024-0088-analysis.html",
    "filename": "C-2024-0088-analysis.html"
  }
}
```

本仓库 `app.py` 的 `run_octop_turn` 会递归收集帧中的 `workspace_path` / `path` / `file_path`（跳过 `inbound/`），与 JSON `files[]` 合并去重后再调 `GET /api/agents/{id}/workspace/download`。

## 3. 后台推荐顺序

```text
user_turn 结束（收到 type=done）
  → 从累积的正文解析 JSON，读取 files[].path
  → 从本轮 WS 消息补充 send_file / file 块里的 workspace_path
  → 对每个 path：GET .../workspace/download?path=...
  → 写入业务附件库，返回给员工本系统查看地址
```

若 JSON 无 `files` 且 WS 也未扫到路径，只能退回提示词约定路径或 `GET workspace/tree?path=outbound` 人工核对——**不作为生产默认**。

## 4. 与本仓库 Demo 的对应

| 步骤 | 代码位置 |
|---|---|
| 提示词要求 JSON + send_file | `scene1_customer.py` → `_prompt()` |
| 解析 JSON `files[]` | `scene1_customer.py` → `_files_from_parsed()` |
| WS 收集路径 | `app.py` → `_collect_file_refs()` / `run_octop_turn()` |
| Octop 下载 | `app.py` → `octop_download()` |
| 假 OA 给员工看的副本 | `scene1_customer.py` → `_write_artifact()`（非 Octop API） |

Postman：**1.6c** 发任务 → 看 WS 里的 JSON 与工具帧 → **1.7** 用 `workspace_path` 下载。