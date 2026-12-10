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

产品安装窗口负责生成独立CATEnv。手动开发配置使用持久安装登记，而非会话connection.json：

```powershell
python clients/caa/configure.py --client <新构建ai-cad.exe绝对路径> --catia <标准V5的win_b64目录> --base-env <正常V5的CATEnv文件> --settings-source <正常设置目录> --runtime <本次插件win_b64目录> --installation <用户数据目录/installation.json> --output <新的独立CATEnv目录>
```

插件通过`AI_CAD_CLIENT`和`AI_CAD_INSTALLATION`启动`launch`命令，后者自动发现/启动服务再打开面板；不再读取临时连接配置。必须配套编译新DLL；下文历史加载/点击证据不覆盖本次启动协议。


配置只写本次host目录，不改系统全局变量。PATH和CATDLLPath前置插件code/bin，CATDictionaryPath前置code/dictionary，CATMsgCatalogPath前置resources/msgcatalog，CATInstallPath前置win_b64；全部保留CATIA原值。方向盘图标需要CATGraphicPath同时前置resources/graphic和resources/graphic/icons，保留原CATIA路径；不能只配置graphic，也不能把normal直接作为图标搜索根。

`--settings-source`必须是正常V5环境实际使用的CATUserSettingPath（示例按本机桌面快捷方式解析）。生成器逐字节复制根目录CATSettings/CATPreferences到新的独立settings目录，并记录文件哈希；原配置不变。拒绝空设置源及覆盖已有settings目录。独立CATEnv不等于清空原会话设置：此前空目录未继承正常许可选择等配置，出现“CATIA V5用于学生”及保存拒绝；正常设置副本的启动对照已完成SaveAs→改参Save→重开读回。此对照尚未隔离单一设置文件的影响；复制包含Licensing.CATSettings但不改写其内容、不修改许可证服务器或DRM策略，证据见仓库根目录migration/save-entry-diagnosis.json。

只使用标准版CATIA V5调试。启动后检查Application.Caption为`CATIA V5`，确认唯一CNEXT及已保存目标文档，再提交任务；不得修改标题来通过检查。若出现学生版标题，停止建模并核对本次CATEnv及设置来源，不在该窗口继续保存或许可试验。正常桌面入口是`D:/catia/win_b64/code/bin/CATSTART.exe -run "CNEXT.exe" -env CATIA_P3.V5-6R2022.B32 -direnv "D:/ProgramData/DassaultSystems/CATEnv" -nowindow`；插件入口使用上面生成的launch.cmd，不能用裸COM创建新实例代替。

CAA的DataExtension目标为AiCadExtension，字典两个接口均登记同一目标和libAiCadClient，避免扩展类名/扩展目标混淆。工具栏标题、命令CATNls、命令CATRsc及22×22方向盘BMP均独立维护，steering-wheel.svg为可编辑图形源。资源更新后重启本CATEnv会话以清除缓存。

## 操作与验收

原生命令还要求当前进程已加载`AiCadClient.dll`，仅标题为标准V5并不足够。2026-12-10定位体验证停在“未知命令：AI CAD position sketch”：该进程命令行仅显示`CNEXT.exe`，模块枚举未发现AI CAD DLL。命令行本身不能证明启动环境来源，以实际加载结果为准。Python桥接现会在配置参数和调用StartCommand之前检查客户端DLL，缺失时提示使用已配置的独立CATEnv；此预检不替代命令执行验收。若旧调用已经被弹窗阻塞，应先关闭提示并观察原调用返回，再处理启动环境，不能并行重跑。现场记录见`migration/changed-spoke-locators-blocker.json`。

保持唯一CATIA会话，打开并激活已保存目标文档，点击方向盘按钮打开任务面板。选择登记流程，填写初始参数JSON并开始；面板自动查询状态。检查失败后填写一个新参数并点击“单参修改并继续”，由执行器决定回退，不改变检查条件。待确认时读取报告后确认。技术异常及未返回请求保留供核对，不自动重放。

当前插件默认等待用户确认。开发调试如需自动技术确认，仅在已明确授权时使用panel调试命令的--auto-confirm-technical；安装及日常插件不启用该选项。提案与自然语言交互复用任务面板，真实交付仍需验收。

四步各自判定：

1. 构建：DLL编译和链接成功，记录日志及哈希。
2. 宿主加载：目标CNEXT进程模块列表含该DLL。
3. 界面注册：CreateCommands/CreateToolbars日志及可见按钮证据。
4. 命令执行：实际点击按钮，验证回调和面板/服务结果。

历史migration/caa-integration.json只证明前两项，当时第三、四项未完成；后续实际按钮及流程验收见本文末节。没有把StartCommand、独立面板或CLI执行当实际点击，也没有重跑业务模型冒充插件贯通。来源及基础工程记录在migration/caa-baseline.json。

prepare_build.py同时复制`src/ai_cad/cad_native/AICADNative`到隔离构建区。该原生源码负责Automation不能完整读取的草图偏置，职责属于CAD适配层，不在客户端编排设计。早期AiCadSketchInspect.exe编译通过但独立Create_Session失败的事实保留；源码和启动脚本已归档至archive/standalone-caa-inspection。当前构建只要求客户端及两项宿主原生DLL，不再构建或要求旧独立EXE。此限制不撤销此前插件DLL构建/加载证据，也不能通过CLI演示关闭插件点击验收。

后续使用正常设置副本的同一读取器尝试出现ADDDSLS连接失败提示，用户关闭提示后调用仍未返回，已终止该次独立批处理。来源文件哈希不变，未产生可验收读取结果；记录见`runs/caa-sketch-offset-seeded-20261205/invocation.json`及根目录保存诊断索引。后续优先在标准V5宿主内推进；没有新的许可或宿主集成依据，不重复启动该失败批处理。


## 标准宿主内原生读取（2026-12-05）

后续已通过标准V5内的AiCadReadOffsets命令读取完整11项偏置，证据见migration/caa-host-command-acceptance.json；替代此前“原生参数尚未读回”的当前状态，但不改变独立批处理失败事实。客户端只登记命令，具体读取由CAD层AiCadNativeCommands/AiCadNativeRead执行，不创建会话、不保存Part。启动CATEnv需显式指定AI_CAD_NATIVE_DOCUMENT为当前已保存目标的完整路径、AI_CAD_NATIVE_REPORT为不存在的报告文件；命令拒绝其他文档及覆盖报告。报告必须含匹配宿主PID和完整结束记录，并核对源文件哈希。

本次用CATIA.StartCommand("AI CAD read sketch offsets")调用，未声称实际点击按钮。只读命令不作为建模流程或任意脚本接口。9点引用A面、偏置-6.2mm已读回；12/6点引用冻结样条且符号混合，仍需核对源样条构造、操作模式枚举并实现关联创建。

构建必须同时检查日志及产物。曾因重复UTF-8 BOM使客户端编译失败，而RADE返回零退出码；build.cmd现检查编译/链接和make失败标记及四项DLL/EXE产物。安装前置库CATOmp重复模块诊断仍保留日志，不据此宣称完整官方工具链兼容；不得仅凭退出码宣布宿主可加载。始终使用新的隔离构建目录，增量恢复须另存失败与恢复日志，避免旧DLL冒充新产物。


## 恢复窗口时的原生命令参数

CATEnv中的中文对象名在本机可能经ANSI代码页误解码：本轮 `AI_CAD_OFFSET_SOURCE=A面` 实际读成 `A闈?`，源对象匹配失败且未构建偏置。中文命令参数应通过启动器的Unicode进程环境传递，并在标准宿主中读回核对；不要把UTF-8文本文件写入成功视为CATIA解析正确。配置目录仍保持独立，原CATEnv及系统全局变量不变。

本轮9点截面支撑已由源Part原生接口确认是轴系YZ面，12/6点是ZX面。创建端使用本运行轴系的GetPlaneBRepAccess和FeaturizeF获得关联支撑，不复制原截面成品。支撑名称正确仍需检查实际草图坐标系；方向检查不通过时不继续OffsetGeometry。后续改用CATISketchPositioning，以本运行轴系YZ平面、原点和Y轴建立定位属性，经EvalPosition后方向校验通过。独立构造、改参及保存重开已验证，证据migration/caa-positioned-section-acceptance.json；服务工序和完整约束截面仍未接入，不能作为已验收生产工序。


## 执行端调用接入（集成验证中）

Python执行端通过`ai_cad.native_bridge.read_offsets`和`create_section_offset`传入已打开的目标文档及新的运行目录。后者另外需要sketch/source/axis明确名称及offset_mm。入口借助固定SystemService脚本向宿主进程传递Unicode参数，然后调用固定CAA命令；不会重新启动CATIA，也不会保存或关闭目标文档。它复用当前cad_session绑定，须在服务串行CAD线程内使用。

完成以原生报告的宿主PID、完整结束记录和数量核对为准。超时或调用异常不证明没有修改，不自动重放；保存、重开、工序检查和运行状态仍归执行器。当前已完成同一标准V5进程内的Python→CAA创建、保存重开及原生读回，证据见migration/native-bridge-acceptance.json；尚未登记为可用服务工序。接入层调用不等于插件按钮点击验收。


打开测试副本前应先处理同源文档会话冲突。实际出现过“会话中已存在具有相同标识的文件”，导致Open调用等待提示、后续绑定失败；这不是写权限故障。仅对已确认保存且属于本轮的文档记录路径后关闭，再打开工作副本；未保存文档不得丢弃，不能修改源文件内部标识绕过冲突。进程环境参数校验直接读WScript PROCESS返回值，SystemService.Environ在本机测试中仍返回启动时旧路径，不能据此判断Windows环境写入失败。


## 重启恢复验证（2026-12-06）

生成的launch.cmd使用`-direnv "%~dp0."`。旧写法`"%~dp0"`展开后以反斜杠紧邻闭引号，实测CATSTART报找不到环境目录；追加点后同一CATEnv成功启动标准V5，无需改许可或设置。恢复模型只打开检查点副本，不同时打开同源原产物。9点截面重启后的25项约束、14mm宽度、90.7813234438363mm²面积及全部顶点与保存记录一致，证据见migration/restart-20261206.json。宿主PID必须重新查询。


## 方向盘按钮空白排查（2026-12-06）

标准V5中“视图→工具栏”已列出并勾选AI CAD；切换隐藏后右侧空白段消失，证明工具栏已登记，不能继续归因为DLL未加载。右上齿轮是CATIA欢迎按钮，不是AI CAD。已核对运行目录方向盘BMP有效、CATRsc命令名匹配；发现生成器漏加resources/graphic/icons，现已补齐，同时保留graphic及宿主原路径。依据为IBM CATIA支持记录HE01485：https://www.ibm.com/support/pages/apar/HE01485；命令资源格式另参考https://maruf.ca/files/caadoc/CAAAfrTechArticles/CAAAfrI18NHeader.htm。

此修改仅修复启动配置。当前宿主仍使用修改前环境，尚未证明图标显示或按钮实际执行；重新生成独立CATEnv并从标准设置副本启动后验收。无需重新编译DLL，不应删除现有CATSettings或重置许可配置。历史四关口状态仍保留，不能把路径检查当界面验收。


## 插件按钮与23步实际流程验收（2026-12-06）

补入graphic/icons后，用新的独立CATEnv和标准设置副本重启同一DLL，方向盘图标已显示于右侧欢迎齿轮下方。实际鼠标点击触发callback及panel_started，面板显示标准V5 PID5104、已保存目标文档和服务已连接。没有以StartCommand或独立CLI替代按钮验收。旧会话所有文档先保存并记录哈希，未保存到绝对路径的Product1另存到本次runs保留。

由插件面板提交reference_generated_armature，默认23步revision32完成，自动技术确认按既有用户授权执行；随后仍通过面板将baffle_thickness_mm从8.4改9.0，同任务revision45完成。前16步产物记录完全保留，7步下游重建；两份最终件重开体积278836.167982/286357.066211mm³，改厚后原生中性面偏置7.5mm。全Body包络距离0mm不代表工程检查通过，DS仍not_evaluated。索引migration/plugin-flow-acceptance.json绑定报告、产物、请求日志和配置证据。

这关闭本机四项插件开发链路及默认骨架/改厚技术演示；不关闭任意CAS、知识树剩余能力、区域工程检查、发泡或正式环境要求。当前运行使用runs/plugin-icon-20261206/host和service；恢复时重新核对进程，凭据只在connection.json，不纳入提交。改动代码或固定JSON后本任务只读。


2026-12-08当前源码启动协议：configure必须提供`--client <AI-CAD.exe>`和`--catia <win_b64>`，生成`AI_CAD_CLIENT`。新插件执行`AI-CAD.exe panel ...`，不再执行Python脚本。旧构建DLL/旧CATEnv只保留历史证据，不能与新配置混用；尚待重新编译及实际点击验收。配置保留标准宿主路径/设置，不修改全局环境。
