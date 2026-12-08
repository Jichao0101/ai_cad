# AI CAD 独立目录包

本包包含 Python 运行库、服务与客户端可执行入口、固定几何资源、登记工作流和 Skill。目标机无需安装 Python；仍需匹配的标准 CATIA V5 及许可证。业务 CATPart、密钥、CATIA 安装和许可设置不随包分发。

## 部署与启动

解压到可写目录，保持整个目录完整。先运行 `check.bat`，它核验执行文件、COM/Tk 依赖和固定资源，不连接 CATIA。然后编辑 `config/workflows.json` 的 `input_paths`，将每个登记输入映射到实际 CATPart。相对路径以配置文件目录为基准，输入哈希及对象选择仍须与登记资产一致；映射位置不代表支持任意新 CAS。

运行 `service.bat`，另开终端查询：

```powershell
.\ai-cad.exe cli --connection .\runs\service\connection.json capabilities
```

也可将可写运行区放到包外：

```powershell
.\ai-cad.exe service --config .\config\workflows.json --workspace 'D:\AI CAD 工作区\service'
```

提交、改参和确认仍通过同一 HTTP 服务。宿主绑定须指向唯一标准 V5 及已保存的目标文档；输入缺失、指纹不符或规则缺项不能作为验收通过。

## 路径与版本

`ai-cad.exe` 和 `_internal/` 是冻结运行程序，固定几何资源随包加载。`config/workflows/` 是外置工作流，`config/workflows.json` 维护工作流和输入位置；`skills/` 提供参数决策指导；`runs/` 保存任务、连接凭据与输出。不要修改 `_internal/` 或执行清单以绕过版本检查。

移动整个包后，内部引用仍按包或配置位置解析；已运行任务不承诺可迁移续跑。已有 CATEnv 保存了部署绝对路径，迁移后须重新生成，不能继续使用旧启动脚本。外置模型配置由 `model --env-file` 显式提供，Skill 由 `--skill` 指定，密钥不会自动从开发仓读取。正式部署仍要求纯本地模型。

## 可选 CAA 插件

源码仓执行 `build.cmd --with-native --output <新目录>` 时重新编译当前 CAA 源码并收录项目 DLL、字典、文字和图标资源。普通构建不含插件；检查 `package-manifest.json` 的 `native_runtime_included`。完整骨架流程需要匹配的原生操作，缺少时不能仅凭服务启动宣布建模可用。

含插件的包启动服务后，使用正常标准 V5 的环境和设置生成独立 CATEnv：

```powershell
.\ai-cad.exe configure --client "$PWD\ai-cad.exe" --base-env '<标准V5 CATEnv文件>' --settings-source '<正常V5 CATUserSettingPath>' --catia '<CATIA目录>\win_b64' --runtime .\native\win_b64 --connection .\runs\service\connection.json --output .\runs\host
```

再运行生成的 `runs/host/launch.cmd`。保留 CATIA 原路径和原设置，不修改全局环境或许可内容，不在学生版窗口调试。新插件使用 `AI_CAD_CLIENT` 启动 `panel`，旧 Python 脚本协议的 DLL 不适用。构建、宿主加载、界面注册、实际点击须分别验证；打包成功不代表四项已通过。

这是部分样件能力的开发交付，不代表完整 SOR、发泡、DS 或客户版本验收。构建清单记录本包文件；部署者可修改外置路径配置，实际工作流版本仍由任务签名记录。

## 本轮人工验收（2026-12-08）

本轮以一个目录包覆盖两项交付：Skill/登记流程，以及Python运行库/内部路径。先解压到新的中文或空格目录，保留全部文件，不需要安装Python。

1. 双击check.bat，应输出frozen=true、resources_checked=5、cad_connected=false和执行签名。记录任何错误。
2. 双击service.bat，保持服务窗口打开。另开PowerShell，在解压目录执行` .\ai-cad.exe cli --connection .\runs\service\connection.json capabilities `，应列出四个登记流程。
3. 界面测试：在标准CATIA V5打开并保存一个用于测试的CATPart，确认只有一个目标CNEXT进程。将下面PID和文档路径换成实际值：

```powershell
.\ai-cad.exe panel --connection .\runs\service\connection.json --pid 12345 --document 'D:\实际目录\测试.CATPart' --journals .\runs\client-journals
```

面板应显示设计输入选择和输出目录选择。选择登记样件及一个可写目录；选择文件不意味着任意新CAS已支持。可先检查字段、路径及状态，不必启动建模。

本轮包不含CAA DLL（native_runtime_included=false），新EXE协议的插件尚未编译加载。完整骨架流程需要匹配的原生操作，因此仅有此包不能验收完整真实CAD链；不要用旧插件DLL替代新协议，也不要为本轮启动学生版CATIA。待CAA配套完成后，再验收模型构建、改参和保存读回。

自然语言提案、拒绝意见和重提的服务端接口已有实现及替身模型测试，但面板尚未接入，不属于本轮可点击验收项。后端模型默认未配置，本轮不需要API Key，也不会自动联网。用户意见与验收结果返回后再决定下一步；等待期间不继续扩展开发。
