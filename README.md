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

目标目录为`clients/`、`src/ai_cad/`、`skills/`、`tests/`、`examples/glovebox/`、`archive/`及`runs/`。只有迁移完成后才将目标目录写成可用入口。Python源码已迁入`src/ai_cad/`，方向盘配置暂留`projects/steering_wheel/`。应用服务、串行worker、HTTP入口及临时客户端已实现；真实辐板局部链已通过HTTP完成失败恢复及用户确认，插件暂缓。

## 当前可用入口

- [真实辐板操作](projects/steering_wheel/REFERENCE_BAFFLE_USAGE.md)与[真实辐条操作](projects/steering_wheel/REFERENCE_SPOKE_USAGE.md)：局部样件流程，不是完整SOR验收。
- `clients/cli.py`：新HTTP客户端；`tools/steering_cli.py`暂为历史直接调用入口，待真实服务贯通后归档。
- `python -X utf8 -m unittest discover -s tests -v`：现有单元与契约测试，不代替CATIA集成测试。
- [手套箱历史案例](cases/glovebox/README.md)：仅供历史复用和迁移，不能作为方向盘验收入口。

当前缺少CAA API/RADE开发环境，按用户授权暂缓插件编译加载，使用临时客户端验证调用链。服务仅接受唯一可识别的CATIA进程及已保存且打开的绑定文档；多实例拒绝。完整目录整理尚未完成。知识树必做能力仍需逐项补齐，部分工程规则存在待明确口径；不得把已登记步骤数或技术更新成功当作DS通过。

## 实施与证据维护

重构期间从[MIGRATION_PROGRESS.md](MIGRATION_PROGRESS.md)恢复具体进度；该文件是临时实施记录，全部P0–P4验收后移除本链接及临时记录。README的架构、接口和使用说明永久保留，并随实际实现更新。

`migration/baseline.json`记录修改前代码哈希、测试基线及迁移处置。既有`runs/`证据保持原样；代码签名改变后的旧运行只读保存，不隐式续跑。临时进度清理前必须将必要结论和验证方式收敛到正式文档/测试，并将必要证据归档。未完成或阻塞不得触发清理。

## 本地服务（真实辐板局部链已验证）

在虚拟环境中执行`python -m pip install -e .`安装源码包。启动：

```powershell
python -X utf8 -m ai_cad.server --config clients/workflows.json --workspace runs/service
```

服务打印connection.json路径（含本机凭据，不提交Git）。查询：

```powershell
python -X utf8 clients/cli.py --connection runs/service/connection.json capabilities
```

`submit request.json`提交命令；`receipt <request_id>`查询调用回执；`task <task_id>`读取真实运行状态；`reports <task_id>`读取校验过哈希的报告。start请求字段为request_id（32位十六进制唯一ID）、command=start、workflow（登记名称）、binding（pid及已保存文档绝对路径）、parameters。resume、confirm沿用expected_revision；确认还需报告fingerprint及confirmed_by。具体命令字段由application.submit校验。相同request_id不得承载不同内容。

returned仅表示调用已返回，建模是否完成以task中的state.status为准。服务重启把未返回调用标记interrupted_unknown，禁止自动恢复该任务；当前版本不提供强制取消或未知结果自动对账。服务契约回归使用隔离纯计算工序；真实辐板另已通过HTTP完成90°检查失败→9°同运行恢复→保存重开→用户确认，证据见migration/service-acceptance.json。这不代表完整骨架或DS验收。后台服务发现执行代码更新会拒绝新命令，必须重启加载新版本。
