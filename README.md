# Octop Integration Hub

面向需要接入 Octop 的业务系统开发人员，提供**集成场景、接入方式、接口调用示例和可运行 Demo**。

本项目不是 Octop 的产品说明，也不是某一个业务系统的定制项目。它解决的是：当 OA、CRM、ERP、招聘等系统希望使用 Octop 企业专家时，应该选择哪种集成场景，以及如何按对应方式完成对接。

## 从这里开始

1. **先选场景**：阅读 [场景目录](doc/README.md)，根据员工与 AI 的交互方式、结果交付位置，选择匹配的接入方式。
2. **再看接入说明**：进入对应场景文档，了解适用条件、双方职责、调用链、数据约定和边界。
3. **运行 Demo**：当前仓库提供三个场景的假 OA。场景 1 有两个案例（访客报销返回结构化结果；客户分析在同一调用链上多返回一份可查看的 HTML 附件）。

## 当前场景

| 场景 | 说明 | 状态 |
|---|---|---|
| [场景 1：业务系统通过 API 调用企业专家](doc/scenes/01-business-api.md) | 业务系统后台组织任务并调用指定专家，结果返回业务系统 | 已有 Demo |
| [场景 2：业务系统集成 AI 对话助手](doc/scenes/02-embedded-ai-assistant.md) | 业务系统自建聊天界面，绑定固定企业专家；初始化简短业务上下文，支持员工多轮对话 | 已有 Demo |
| [场景 3：业务系统 AI 快速录单](doc/scenes/03-ai-form-filling.md) | 员工用自然语言描述业务，专家返回结构化字段，业务系统校验并填充原生表单 | 已有 Demo |

场景按**交互方式和 AI 结果如何进入业务流程**划分，不按 OA、CRM、ERP 等系统名称或人工/事件/定时等任务触发来源划分。同一种场景可以复用于多个业务系统。

## 当前 Demo

仓库中的假 OA 提供三个场景；场景 1 含两个案例，差别只在结果是否带文件：

- 入口：http://127.0.0.1:18781/
- 场景 1（后台一次调用专家，员工不进 Octop）
  - 案例 A 访客报销（结构化 JSON）：http://127.0.0.1:18781/scenes/visitor-bx/
  - 案例 B 客户分析（同样一次调用，多一份 HTML 附件，系统内查看）：http://127.0.0.1:18781/scenes/customer-analysis/
- 场景 2（合同审批 + 嵌入式聊天）：http://127.0.0.1:18781/scenes/contract-approval/
- 场景 3（请假申请 + AI 快速录单）：http://127.0.0.1:18781/scenes/leave-request/
- 业务后台：`app.py`（场景 1 案例 A）+ `scene1_customer.py`（场景 1 案例 B）+ `scene2_chat.py`（场景 2）+ `scene3_form.py`（场景 3）
- Octop 服务账号配置：本地 `.env`，禁止提交到 Git

启动方式：安装 requirements.txt 中的依赖，复制 `.env.example` 为 `.env`，配置 Octop 地址与同一服务账号密码；场景 1 用 `OCTOP_AGENT_ID`（如 `system-oa`），场景 2 合同聊天用 `OCTOP_CHAT_AGENT_ID`（联调默认 `oa-riskLegal`，[8088 上的法务风险专家](https://copilot.superic.com:8088/chat/oa-riskLegal)），场景 3 请假录单用 `OCTOP_FORM_AGENT_ID`（联调默认 `oa-hr`，[8088 上的人事专家](https://copilot.superic.com:8088/chat/oa-hr)）；可选 `OCTOP_ATTACHMENTS_DIR`。然后执行：

    python -m uvicorn app:app --host 127.0.0.1 --port 18781

开发人员请根据交互方式选择场景文档：场景 1 的[开发接入手册](doc/scenes/01-business-api-developer-guide.md)包含业务 API 契约、Octop 调用步骤、附件传递和生产接入要求；场景 2 的[文档](doc/scenes/02-embedded-ai-assistant.md)定义业务系统原生聊天组件、多轮对话、精简上下文初始化、按需业务数据和权限边界；场景 3 的[文档](doc/scenes/03-ai-form-filling.md)定义自然语言录单、表单 Schema、结构化字段输出、缺失信息澄清、OA 校验和人工确认。场景 2 Demo 对外 API 为 `POST /api/chat/sessions`、 `POST /api/chat/sessions/{id}/messages` 与 `POST /api/chat/sessions/{id}/messages/stream`（SSE 流式）。场景 3 Demo 对外 API 为 `GET /api/ai/form-drafts/schema`、`POST /api/ai/form-drafts/interpret` 与 `POST /api/ai/form-drafts/submit`。文档中的 Octop 协议与身份能力仍需在目标版本验证。

联调接口可导入 [postman/](postman/README.md) 中的 Collection 与 Environment：先看「Octop 直连」如何 login / 建 Thread / WebSocket `user_turn`，再用「Demo 业务 API」对照三个场景。

## 公共架构规范

- [业务系统多账号、多专家接入与路由设计](doc/architecture/multi-account-multi-expert.md)：明确业务系统可按管理责任、业务调用量和运行维护需要，自主决定 Octop 账号与专家数量，并在业务功能调用时按服务端配置路由到目标账号和专家。账号和专家均不限制为一个。

## 文档原则

- 面向第一次接触 Octop 的业务系统开发人员，先解释场景和交互方式，再解释接口细节。
- 明确区分已验证的 Demo 行为、建议采用的设计和仍待确认的 Octop 能力。
- 业务系统负责业务数据、用户权限和业务流程；Octop 负责企业专家的 AI 任务执行。
- 不把某个 Demo 的临时实现直接当作所有生产系统的强制规范。
