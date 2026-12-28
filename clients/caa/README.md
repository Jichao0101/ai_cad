# 标准 V5 客户端

方向盘按钮启动独立对话窗口并传递宿主 PID。DLL 不持有任务状态。面板通过本机接口连接独立服务，服务负责运行 Controller 和 Agent Runtime，接入步骤见 [开发手册](../../docs/agent-runbook.md)。使用独立 CATEnv，不修改系统环境或用户原有快捷方式。
