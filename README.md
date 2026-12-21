# octop-integration-hub

业务系统与 Octop 企业专家的接入演示。场景定义见 [doc/](doc/README.md)。当前落地的是 **场景 1：业务系统与 Octop 企业专家的无聊天式 API 对接**，示例页是访客报销。

```
octop-integration-hub/
  doc/                       场景说明
  index.html                 入口
  scenes/visitor-bx/         场景 1 示例页
  app.py                     业务后台（调 Octop API）
  .env                       本地服务账号，勿提交
```

```bash
cd e:\work_space\octop-integration-hub
python -m pip install -r requirements.txt
copy .env.example .env
python -m uvicorn app:app --host 127.0.0.1 --port 18781
```

- 入口：http://127.0.0.1:18781/
- 访客报销：http://127.0.0.1:18781/scenes/visitor-bx/
