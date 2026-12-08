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

第二包已接入面板自然语言提案及意见重提；后端模型默认未配置，不会自动联网。下面给出配置和验收步骤。用户意见与验收结果返回后再决定下一步；等待期间不继续扩展开发。


## 第二包：自然语言提案与审阅

第一包为AI CAD 验收包 20261208.zip；本第二包为AI CAD 提案验收包 20261208.zip。两包使用同一架构，不能同时启动两个服务。第二包同时包含第一包的路径和输入输出功能；其中新增自然语言面板使用服务端持久化提案。

在config目录创建model.json，填写已有模型服务的实际配置：

```json
{
  "endpoint": "填写OpenAI兼容Base URL，不含/chat/completions",
  "model": "填写实际模型名",
  "api_key_env": "AI_CAD_MODEL_API_KEY",
  "skill": "../skills/steering-wheel-design/SKILL.md"
}
```

将密钥放入启动服务进程的AI_CAD_MODEL_API_KEY环境变量（本地无鉴权服务可为空），不要放进交付ZIP。已有服务先用Ctrl+C停止。然后在本包目录启动：

```powershell
.i-cad.exe service --config .\config\workflows.json --workspace .uns\service --model-config .\config\model.json
```

开发阶段使用已授权公网Qwen时，以上命令加`--allow-cloud`；该选择会发送设计要求、审阅意见、参数合同与标量检查状态。正式部署使用本地服务，不加该参数。启动后按前文panel命令连接同一个connection.json。

在面板填写要求、选择输入与输出位置，点击“生成提案”，等待ready并阅读参数和理由。点击“拒绝并记录意见”前填写意见；再点“按意见重新提案”。新提案保留原要求、输入及任务版本，记录旧提案和意见。只审阅不会创建CAD任务；“接受并执行”才提交保存的参数，不会使用参数JSON框中另外修改的数值。

检查失败后，先查询当前任务，再生成提案；服务只允许影响失败步骤的单参数建议并绑定当前revision。技术错误、输入缺失和待确认不能作为自动改参依据。修改需求、输入或目标任务时应重新生成相应新提案，不能把旧提案当成新设计的批准。

网络失败后先“查询提案”或“查询状态”，不要重复生成/接受。请求与意见在服务工作区proposals保存，CAD任务与报告继续由执行器维护。测试已经覆盖替身模型的HTTP闭环；真实模型质量、实际GUI与CAD结果尚未验收。CAA缺项仍适用，接受需要原生能力的完整流程不保证能执行完成。
