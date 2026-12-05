# AI CAD开发快照

这是部分能力开发包，CAA插件因SDK/RADE暂缺而未包含。它不代表完整骨架、发泡、DS或目标客户环境验收。

运行install.bat安装环境后，从包根目录启动本地服务：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m ai_cad.server --config clients/workflows.json --workspace runs/service
.\.venv\Scripts\python.exe -X utf8 clients/cli.py --connection runs/service/connection.json capabilities
```

使用CLI的submit、task、receipt和reports操作登记任务。宿主绑定必须指向唯一CATIA进程及已保存打开的目标工作文档；请求携带request_id，改参/确认携带expected_revision，确认绑定报告指纹。输入业务Part不随包分发，须按流程清单准备并核对哈希。

方向盘参数决策指令位于skills/steering-wheel-design/SKILL.md。模型只提出参数，执行和检查由服务负责；开发模型循环入口不属于本包的必需交付。包中不含密钥、原始业务数据或独立Agent。旧直接CLI验证脚本仍为历史机制回归，不能替代当前服务或真实业务验收。

正式部署保持纯本地要求。当前包仍处于架构迁移阶段，最终打包白名单、安装和验收统一入口将在P4收口；本轮只同步清单，没有重复打包。
