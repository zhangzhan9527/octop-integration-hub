# Postman：业务系统如何调用 Octop 企业专家

给业务系统开发人员导入后按顺序执行。目标是看清**后台如何调专家**，不是给浏览器直连 Octop。

## 导入

1. Postman → Import → 选 `Octop-Expert-Integration.postman_collection.json`。环境文件可选。
2. 点集合名 **Octop 企业专家接入（业务系统）** → **Variables**，填：
   - `octop_username` / `octop_password`（Octop 服务账号，不要用员工个人账号）
   - `octop_base` 已预填 `https://copilot.superic.com:8088`，按实际改
3. 实验室自签证书：Settings → General → **SSL certificate verification = OFF**。
4. 先跑「1.1 登录取 Token」。账号空会直接报错，提醒你去 Variables 填。

登录请求自己没有单独的 Params 页，账号就是集合变量。不要在 Body 里写死密码。

## 怎么用

生产代码应走集合里的 **「1. Octop 直连」**：登录 → 按业务功能选专家 ID → 建 Thread →（可选）上传附件 → WebSocket 发送 `user_turn`。

三个场景共用同一套 Octop 协议，区别只是：

| 场景 | 专家 ID 变量 | 业务系统做什么 |
|---|---|---|
| 1 后台分析 | `agent_scene1`（如 `system-oa`） | 组好单据 JSON，一次 Turn，解析结构化结果 |
| 2 嵌入式对话 | `agent_scene2`（如 `oa-riskLegal`） | 同一 `thread_id` 多轮 `user_turn` |
| 3 AI 录单 | `agent_scene3`（如 `oa-hr`） | 把 Schema + 自然语言发给专家，校验 JSON 后填表 |

**「2. Demo 业务 API」** 调的是本仓库假 OA（`http://127.0.0.1:18781`），浏览器也走这些接口。用来对照 Demo，不要当成 Octop 原生 API。

先启动 Demo：

```bash
python -m uvicorn app:app --host 127.0.0.1 --port 18781
```

## 安全（不要抄进生产）

- 凭证只放业务后台 / Postman 环境，不放前端。
- Demo 的 WebSocket 把 Token 放在 query；生产应避免 Token 进访问日志。
- Demo `hitl_policy.mode=allow_all` 仅方便无人值守联调，生产按任务风险配置。
- 专家 ID 由服务端路由决定，不要信任浏览器传入的任意专家。
