# AI CAD

目标是通过CATIA插件驱动方向盘骨架与发泡设计流程。采用C++插件与同机Python服务混合实现，必要操作由CAA补充。正式部署纯本地；开发Qwen调用不构成独立Agent交付。

## 架构及职责（长期维护）

```text
CATIA插件 / 调试CLI
    → 本机应用服务：任务、输入版本、规则、人工确认
    → 流程执行器：依赖、检查点、步骤状态和局部重跑
    → 串行CAD执行端：宿主/文档绑定、构造、测量和保存读回
    → CATIA V5 / 必要CAA操作
模型适配器 → 结构化参数建议 → 应用服务校验
```

插件只维护交互状态；应用服务管理任务契约；执行器是运行状态的唯一写入者；CAD执行端返回真实产物及测量，不决定业务通过。Skill负责参数解释和恢复决策，确定性步骤由执行器连续执行。

客户端接口包括能力查询、启动、状态查询、单参修改、确认和报告。服务只监听本机回环地址并使用启动凭据，一个CAD会话只执行一个任务；模型不能直接执行任意脚本或修改检查阈值。宿主调用超时不等于操作未发生，不自动重放结果未知的修改。

目标目录为`clients/`、`src/ai_cad/`、`skills/`、`tests/`、`examples/glovebox/`、`archive/`及`runs/`。只有迁移完成后才将目标目录写成可用入口。现有模块仍位于`projects/steering_wheel/`；当前已经将状态调度`runtime.py`与单步构造/测量`cad_execution.py`分离，尚未提供HTTP服务或可加载插件。

## 当前可用入口

- [真实辐板操作](projects/steering_wheel/REFERENCE_BAFFLE_USAGE.md)与[真实辐条操作](projects/steering_wheel/REFERENCE_SPOKE_USAGE.md)：局部样件流程，不是完整SOR验收。
- `tools/steering_cli.py`：当前本地JSON命令入口，服务化前仍直接调用运行时。
- `python -X utf8 -m unittest discover -s tests -v`：现有单元与契约测试，不代替CATIA集成测试。
- [手套箱历史案例](cases/glovebox/README.md)：仅供历史复用和迁移，不能作为方向盘验收入口。

当前缺少CAA API/RADE开发环境，插件尚未编译或加载。HTTP服务、宿主唯一绑定和目录迁移尚未完成。知识树必做能力仍需逐项补齐，部分工程规则存在待明确口径；不得把已登记步骤数或技术更新成功当作DS通过。

## 实施与证据维护

重构期间从[MIGRATION_PROGRESS.md](MIGRATION_PROGRESS.md)恢复具体进度；该文件是临时实施记录，全部P0–P4验收后移除本链接及临时记录。README的架构、接口和使用说明永久保留，并随实际实现更新。

`migration/baseline.json`记录修改前代码哈希、测试基线及迁移处置。既有`runs/`证据保持原样；代码签名改变后的旧运行只读保存，不隐式续跑。临时进度清理前必须将必要结论和验证方式收敛到正式文档/测试，并将必要证据归档。未完成或阻塞不得触发清理。
