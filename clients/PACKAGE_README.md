# AI CAD开发快照

这是服务与调试CLI的部分能力开发包。源码仓已验证本机CAA插件开发链路，但打包时只有显式指定--native-runtime才收录本项目插件及原生CAA DLL。请查看package-manifest.json的native_runtime_included；未收录时，需要这些操作的流程必须另行准备匹配的运行文件。本包不能单独证明完整骨架、发泡、DS或目标客户环境验收。

运行install.bat安装环境后，从包根目录启动本地服务：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m ai_cad.server --config clients/workflows.json --workspace runs/service
.\.venv\Scripts\python.exe -X utf8 clients/cli.py --connection runs/service/connection.json capabilities
```

使用CLI的submit、task、receipt和reports操作登记任务。宿主绑定必须指向唯一CATIA进程及已保存打开的目标工作文档；请求携带request_id，改参/确认携带expected_revision，确认绑定报告指纹。输入业务Part不随包分发，须按流程清单准备并核对哈希。

方向盘参数决策指令位于skills/steering-wheel-design/SKILL.md。模型只提出参数，执行和检查由服务负责；开发模型循环入口不属于本包的必需交付。包中不含密钥、原始业务数据或独立Agent。旧直接CLI与CAD验收脚本仅保留在源码仓tests/cad，调查实验保留在archive；它们不进入本开发包。check.bat只读检查依赖及COM连通，不代表绑定通过或工程验收。

正式部署保持纯本地要求。当前包仍处于架构迁移阶段，最终打包白名单、安装和验收统一入口将在P4收口；2026-12-07首次独立目录验证已完成新venv安装、包内模块导入、只读标准V5连接和HTTP能力查询；不代表插件在本包中加载或建模验收。


## 可选插件运行文件

在源码仓构建插件后，打包工具可使用 `--native-runtime <构建目录>/win_b64`，仅收录三个项目DLL、字典、文字资源和方向盘图标到 `native/win_b64`。这不收录CATIA系统库、许可证配置或服务凭据；文件完整不代表目标宿主加载验收通过。

包内启动服务后，用目标机器的正常标准V5环境和设置生成独立CATEnv：

```powershell
.\.venv\Scripts\python.exe -X utf8 clients/caa/configure.py --client <构建后的AI-CAD.exe路径> --base-env <标准V5的CATEnv文件> --settings-source <正常V5的CATUserSettingPath> --catia <CATIA安装目录>/win_b64 --runtime native/win_b64 --connection runs/service/connection.json --output runs/host
```

将占位符替换为目标机器实际路径，路径有空格时加引号。配置工具保留CATIA原路径，只写独立环境；从生成的 `runs/host/launch.cmd` 启动标准V5，使用面板提交任务。更换Release/SP/HF后须重新核对匹配的构建产物，并分别验收构建、宿主加载、界面注册与实际点击。包内Python服务独立启动已验证；包内插件宿主启动、按钮点击及CAD流程尚未验收。

当前configure与新插件源码使用AI_CAD_CLIENT可执行入口，不再使用AI_CAD_PYTHON/AI_CAD_PANEL；客户端EXE和新DLL均需重新构建后配套部署。现有源码开发包不提供该EXE，不能用python.exe替代。


业务输入迁移时，在部署用workflows.json中增加`input_paths`，按登记流程名和external_objects逻辑名映射文件位置，例如：

```json
{
  "workflows": {"sample": "flows/sample.json"},
  "input_paths": {"sample": {"design_source": "inputs/design.CATPart"}}
}
```

流程文件和映射路径都相对于该配置文件，而非启动目录。实际名称以登记流程为准；映射只改变位置，保留原SHA256和对象选择，不能用它接入未经适配的新设计或放宽检查。文件缺失、指纹或对象不符仍由既有输入加载检查报告。此配置尚不代表插件已具有输入选择界面。
