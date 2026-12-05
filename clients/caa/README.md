# CATIA客户端插件

本插件在CATIA命令构造时获取当前Editor的已保存文档路径和宿主PID，打开同机Python任务面板。面板复用clients/cli.py的HTTP契约，异步提交、轮询、读取报告、单参修改及确认；不调用COM、不编排建模步骤，也不保存另一份CAD运行状态。客户端日志只记录请求身份，超时后查询原请求，不自动重放。

## 构建和独立启动

当前工具链为CATIA V5-6R2022 SP6、RADE B32、VS2019 14.29。build.cmd复用已验证路径D:/catia及临时Windows SDK 10.0.19041.0；RADE默认要求的10.0.18362.0未安装，此组合只证明本机最小工程结果，不代表完整官方支持矩阵。

在仓库根目录执行，构建目录应为新的目录：

```powershell
python clients/caa/prepare_build.py --workspace runs/my-plugin/build
clients\caa\build.cmd D:\ai_cad\runs\my-plugin\build
python -m ai_cad.server --config clients/workflows.json --workspace runs/my-plugin/service
```

服务启动后另开终端生成独立CATEnv：

```powershell
python clients/caa/configure.py --base-env D:/ProgramData/DassaultSystems/CATEnv/CATIA_P3.V5-6R2022.B32.txt --runtime runs/my-plugin/build/win_b64 --connection runs/my-plugin/service/connection.json --output runs/my-plugin/host
& .\runs\my-plugin\host\launch.cmd
```

配置只写本次host目录，不改系统全局变量。PATH和CATDLLPath前置插件code/bin，CATDictionaryPath前置code/dictionary，CATMsgCatalogPath前置resources/msgcatalog，CATInstallPath前置win_b64；全部保留CATIA原值。方向盘图标另需CATGraphicPath前置resources/graphic。用户设置也独立保存。

CAA的DataExtension目标为AiCadExtension，字典两个接口均登记同一目标和libAiCadClient，避免扩展类名/扩展目标混淆。工具栏标题、命令CATNls、命令CATRsc及22×22方向盘BMP均独立维护，steering-wheel.svg为可编辑图形源。资源更新后重启本CATEnv会话以清除缓存。

## 操作与验收

保持唯一CATIA会话，打开并激活已保存目标文档，点击方向盘按钮打开任务面板。选择登记流程，填写初始参数JSON并开始；面板自动查询状态。检查失败后填写一个新参数并点击“单参修改并继续”，由执行器决定回退，不改变检查条件。待确认时读取报告后确认。技术异常及未返回请求保留供核对，不自动重放。

开发者已获明确授权时，configure.py可加--auto-confirm-technical，归因固定为user-authorized-automatic-technical-confirmation；默认不启用，不伪称人工目视或DS批准。面板当前接受结构化参数；自然语言模型客户端仍为clients/model_cli.py，不将两者混称已联合验收。

四步各自判定：

1. 构建：DLL编译和链接成功，记录日志及哈希。
2. 宿主加载：目标CNEXT进程模块列表含该DLL。
3. 界面注册：CreateCommands/CreateToolbars日志及可见按钮证据。
4. 命令执行：实际点击按钮，验证回调和面板/服务结果。

当前migration/caa-integration.json证明前两项；第三项已有回调日志，按钮可见尚未确认；第四项受桌面工具CATIA访问权限限制而待验收。没有把StartCommand、独立面板或CLI执行当实际点击，也没有重跑业务模型冒充插件贯通。来源及基础工程记录在migration/caa-baseline.json。

prepare_build.py同时复制`src/ai_cad/cad_native/AICADNative`到隔离构建区。该原生源码负责Automation不能完整读取的草图偏置，职责属于CAD适配层，不在客户端编排设计。AiCadSketchInspect.exe已编译；批处理Create_Session返回0x80004005，尚未读取来源Part，不登记为可用服务操作。此限制不撤销此前插件DLL构建/加载证据，也不能通过CLI演示关闭插件点击验收。
