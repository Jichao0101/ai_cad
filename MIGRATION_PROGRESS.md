# 统一架构实施进度（临时恢复入口）

更新：2026-12-08。整体实施中。此文件只维护当前状态；此前恢复记录保存在archive/migration/PROGRESS-through-armature-chain.md，历史事实和runs证据保留。README长期维护架构和实际入口。

## Q06实际几何测量续接（2026-12-09）

已接入辐板实体平行端面间距、中性面到基面距离及半厚对称性测量，附到Q06工程报告；测量异常显式记录，改参失效后清除旧证据。标准V5只读打开两份已有保存件，实测8.4/9.0 mm与7.2/7.5 mm，关闭后原文件哈希不变。证据migration/q06-cap-measurement-20261209.json；35项相关测试通过。未重跑完整流程或重新打包，R1包不含新实现。

此记录替代下方“下一项Q06实际厚度测量”的安排，原缺项报告验证事实保留。端面间距不是区域最小壁厚；Q06业务范围、最小壁厚与间隙判据仍待实现，八项DS检查仍无通过声明。下一项按既有知识树Q04核对12点包覆配置、方向与实际距离可测范围；不编造阈值，不重开Q01中心、Q05/Q08符号或辅助选区争议。先读实现及现存证据，再确定最小必要测量，禁止无依据重复整链。

## DS检查主线续接（2026-12-09）

用户要求安装/卸载后回归绘制，并逐项推进DS，冲突或不可实现项也必须出现在报告。现复用capabilities.json增加Q01–Q08工程检查条目（来源单元格、已知判据、缺口及下一动作），四条登记流程声明相关检查ID。checks.engineering_report在现有runtime.publish中随revision派生结果，Application.reports及阶段索引带出同一报告；不新增服务/类/状态所有者。

35项相关测试通过，包括构造完成而8项仍待实现、不产生通过率、当前revision持久化，以及客户端报告与阶段索引一致。没有调用CAD或模型，没有增加或批准业务阈值，也没有把技术参数读回变成DS通过。八项当前均为not_implemented，测量值和通过率为空；公开的6mm/140mm²/3°仅保留来源文本，口径未齐不启用比较。检查登记范围只是知识树Q01–Q08，不等于完整客户Checklist。

下一项：优先Q06实际辐板厚度/派生关系的测量接入，区分技术关联验证和业务厚度/间隙判据；Q01中心身份、Q02搜索方向范围、Q03脱模方向排除区域、Q05/Q08冲突继续列入输出，不阻止有依据的测量实现。Pocket等效停止决定和辅助面选区缺项不重开。CATIA自动识别已取消；不继续界面美化或重新打包。

## 用户范围调整（2026-12-09）

用户明确取消CATIA自动识别功能。只读查看了既有CATIA快捷方式，未实现发现代码，未启动CATIA或改写环境。当前保留手动选择一个CATIA安装目录；安装位置默认、高级选项折叠和无CAA隐藏环境字段继续保留。下方此前“自动识别是下一项”被本决定替代，不得在恢复后重新推进。

## 安装路径界面简化（2026-12-09）

根据用户路径必要性反馈，源码setup将安装目录收进高级选项，无CAA包不显示或要求CATEnv/设置目录。默认只需选择CATIA路径及模型；已有安装配置继续保留。含CAA而正常环境尚未配置时自动展开高级字段，不掩盖必填项。Computer Use已实际检查默认/展开布局并正常关闭，15项setup/installation测试通过。未重新冻结，R1 ZIP不包含本轮UI简化。CATIA及其正常启动环境自动识别尚未实现，仍是下一项客户入口缺口；不可将隐藏字段写成自动识别已完成。

## 安装包实测续接（2026-12-09，优先于下文源码快照）

最终产品源码72b6260，修复实际WMI校验发现的COM对象在CoUninitialize之后释放警告；修复后实测无该警告，43项相关回归通过。build.cmd完成两次有目的构建：首次验证新安装实现，R1纳入释放修复；均成功生成目录和ZIP，无手动改名，旧WinError 5未复现但根因未证实，不能声称已根治。

当前可交用户维护验收包：delivery/AI CAD 安装维护版 20261209 R1.zip；SHA256 cfde51ac3a02c5e1fd02c0d3515a06db0cf5444854dff08c07c97decb72d6764。migration/installer-package-20261209.json登记证据哈希。1033个ZIP条目校验通过，清除开发Python环境后冻结资源/命令帮助/HTTP/正常退出通过；launch帮助另已实际执行。源码安装API将新包真实复制到中文空格目录，当前用户DPAPI/WMI实际执行，两次独立启动器退出后复用同一冻结服务PID 25928，再正常停止和按清单卸载，保留业务哨兵文件。该PID现已退出，不作恢复依据。

首包维护GUI已Computer Use读屏并正常关闭，R1维护界面源码未变；未点击GUI安装，不将源码API测试称作完整GUI验收。R1无CAA，未建模或调用模型；等待用户测试维护窗口，插件加载、真实设计输入/建模/恢复和正式环境仍待完成。旧用户启动包原路径当前已不存在，仅旧失败暂存和较早冻结包还在，不能继续引用为现存交付物。无需再次打包；下一步围绕本包反馈及可确定的剩余项推进。

## 最新续接点（2026-12-09）

用户已恢复执行，本轮实现安装维护与日常插件入口分离。clients/installation.py按发行清单将整套冻结产品部署到用户目录，登记安装、DPAPI凭据、独立CATEnv及用户数据目录内CATIA快捷方式。setup改为安装/模型配置/停止/卸载维护窗口，关闭窗口不结束服务。插件改用launch及持久installation.json，按需启动或认证复用服务，再打开既有任务面板。活服务无响应/版本不符拒绝另开；服务互斥和任务状态仍由原服务管理。卸载保留业务文件、未知及改动文件，升级目前卸载后重装。

旧配置并启动服务、临时面板按钮和CATEnv会话连接路径已被替代；旧验证事实保留下方，但不再作为当前入口。43项相关测试通过，覆盖真实临时文件/当前用户DPAPI及模拟进程/宿主，证据migration/installation-lifecycle-20261209.json。未重新冻结、未编译加载新DLL、未执行实际GUI安装或CAD；旧交付包不含此实现，CAA可用性按用户最新要求暂缺处理，历史通过不推定当前可用。

下一步：先核验本轮维护界面及安装后真实服务启动，再在已有发布错误证据上修复一键发布并制作新配套包；不可混用旧DLL，不重写已验证工序，不提前推进Controller拆分。保持源码完成与交付验收分开。

## 最新续接点（2026-12-08，优先于下方阶段快照）

产品补充：源码启动窗口增加“打开临时任务面板”，服务就绪后绑定所选安装目录的唯一标准V5及已保存活动文档，复用现有panel命令；不自动创建文档或启动宿主。面板未关闭时拒绝退出/重配置服务，避免旧连接混用。9项启动/入口测试通过（CAD连接与进程启动替身），源码按钮布局已通过CUA读屏（默认尺寸完整、服务未启动时禁用、窗口正常关闭）；未验证真实宿主连接或CAD，未重打包，已有交付包不含此新增按钮。下一步等待既有包反馈并保留真实连接验收；插件和发布阻塞不变。

现存49份显式CAD脚本静态分类完成，见migration/cad-script-current-audit.json；35份含直接COM连接、4份依赖归档流程，均保留明确执行前迁移动作，非可直接运行清单。修正轮圈引导读回脚本使用task.runtime_root，外置中文路径夹具在CAD替身边界前通过。此轮无真实CAD、无打包；P0测试分类已完成，执行迁移和历史包归档未完成。

旧直接CLI清理：support/steering_cli.py及4个依赖脚本原字节归档至archive/legacy-direct-cli-tests，路径清单保留迁移历史。哈希/路径检查和15项恢复、确认、移交测试通过；未运行CAD。证据migration/direct-cli-archive.json。当前客户端统一走服务，归档不推定真实CAD替代验收；剩余显式几何脚本仍需分类，当前包与发布阻塞不变。

CAD脚本整理已移除一条确定失效的构建依赖：独立AiCadSketchInspect源码/启动器按原字节归档，构建不再要求旧EXE，报告测试直接导入ai_cad.native_report。当前宿主DLL不变；哈希证据migration/standalone-caa-archive.json。其他显式脚本尚未全部审计，不把这一步记为CAD清单收口；未重建CAA或打包。

本轮整理：migration/test-inventory.json已覆盖全部51个tests/test_*.py及204个测试方法，补录21个文件并刷新已有方法/源码哈希，tests/README同步职责。静态核对方法、哈希及文档链接通过，未重跑测试或CAD。P0仅关闭自动化测试漏列项，显式CAD脚本现状及历史包归档仍待复核；一键发布阻塞和用户验收边界保持下文原结论。

R1盘点完成（c2d247f）：152条要求、49组实现引用、21份证据索引；这是实施盘点，不是工程验收。R2已提交资源读取1ee6ab3、显式模型路径8953686、统一入口63e914d、CAA EXE协议e41d51d、冻结签名9d0509b、输入映射33c5478。不要重复实施这些提交。

R3当前已有首个PyInstaller目录包，原路径delivery/冻结迁移验证 20261208，现已移动到delivery/独立部署验证 空格/AI CAD。EXE实际自检通过（COM/Tk导入、5份JSON资源、执行签名），证据索引migration/frozen-package-acceptance.json；本包不含CAA。10项相关单元测试通过。build.cmd为新构建入口；旧install.bat/venv发布路径已移除。tools/verify_frozen_package.py已执行：移除Python相关环境变量、PATH仅System32、无关临时cwd下，实际EXE自检、5子命令帮助及HTTP四流程能力查询通过。空闲服务已停止。未运行CAD、未重新编译DLL，跨盘符仍未测；构建产物早于交付说明更新，不能称正式交付完成。

U4已有可测试启动包，尚未完成一键发布和真实交付验收。产品提交7f545f9，构建修正0624248/561dbe3；45项产品相关测试、5项构建测试通过。冻结包在去除开发Python环境、无关cwd下通过资源、六命令帮助、HTTP能力查询及正常退出，ZIP共1033项清单哈希一致；默认setup窗口已通过CUA实际读屏并关闭，未启动模型或CATIA。包及证据见D:/ai_cad/migration/user-startup-package-20261208.json。build.cmd三次运行均在发布目录改名遇到WinError 5；首份经哈希校验后单独发布成功，R2/R3仅为失败暂存，不能称一键构建通过。已停止重打包；下一步由用户测试启动/服务，后续仅修复发布阻塞及验收反馈。包内无CAA DLL，真实模型、插件、CAD及DS验收仍未完成；旧两包不变。

U1：clients/setup.py与无参数默认setup入口已实现。选择CATIA、模型URL/Model/掩码Key、本地或开发公网模式，启动服务并用configure生成独立CATEnv；CAA资源缺失时明确未安装。资源与会话数据分开，Key仅子进程环境，不写普通配置/命令行。正常V5 CATEnv和设置目录当前由窗口选择，尚无自动发现。f3fb2ad已替代早期关闭窗口保留服务的行为：空闲时正常退出再配置，忙碌时拒绝退出，不强杀进程。源码启动窗口布局已实际检查；未调用模型或启动CATIA。

U2已实现：单输入自动、多输入明确primary_input；默认主输入旁AI_CAD_Output/ai-cad-任务ID，显式输出目录仍可覆盖。按requires_confirmation切分阶段，stages/stage-NN/index.json引用原产物和检查/确认报告，包含revision及权威state位置，不复制CATPart。每次命令返回更新索引，失效分支移出当前索引；确认记录保留报告文件。29项相关测试通过，未进行GUI/CAD/新包验收。U3已实现：服务将check_failed标为check_recovery，将waiting_confirmation/completed的用户请求标为user_change；模型校验区分两者，主动修改不要求失败检查但仍单参、遵守范围/尝试预算及版本。面板可选择修改当前任务或新任务。Skill同步，模型不代签。31项相关测试通过，包含完成后接受改参→只重跑下游→保留上游→废止确认→重新待确认。未实跑真实模型或CAD。CAA配套、新插件、真实GUI/CAD及业务DS缺项继续保留。

本轮补充：构建器先在同盘building目录完成冻结自检及清单，再改名发布；失败测试确认无正式目录/ZIP，4项打包测试通过。迁移验证初次因测试脚本强制UTF-8解码Windows中文帮助失败，已按系统编码修正，使用同一包通过，无需重建。现有包清单哈希未变，见migration/frozen-package-acceptance.json；包早于发布顺序和文档修正，只作为运行证据。

进度落盘规则：每完成2–3个有验证结果的实现步骤，或切换R阶段、出现阻塞、准备结束/压缩前，更新知识库实施步骤1.0.1及本摘要并提交Git。记录完成提交、证据、未运行项、唯一下一步和禁止重复项。恢复只读最新入口与Git差异；仅在文件变化、证据缺失或故障复现时重跑对应检查。历史PID和运行连接不作为当前会话依据。

## 下列为既有阶段快照（不是当前续接入口）

## 当前恢复点：标准V5（2026-12-05）

以下内容替代本页较早段落中“25572仍运行、Part1/Part4待保存、保存原因未定位”的当前状态判断；较早段落仅保留为当时的调试事实。用户已手动关闭学生版窗口，授权在新标准V5重建已验证流程。最后核对唯一CNEXT为33712、标题CATIA V5，打开runs/save-entry-20261205/SeededProfile.CATPart；PID仅为本次快照，下次必须重新核对。

所有调试只使用标准版V5。长期约束见README“CATIA调试环境约束”及clients/caa/README.md。独立CATEnv必须保留原路径、从正常CATUserSettingPath复制设置，不使用空设置目录。正常设置副本的创建→SaveAs→改参Save→重开读回20mm已通过；这是启动配置组合对照，不证明某个单独设置文件为根因。证据与哈希见migration/save-entry-diagnosis.json。旧学生会话未保存模型已随窗口关闭，不能声称仍保留；此前脚本和内存报告仍在，可在标准V5重建。

CAA读取器使用正常设置重试后出现ADDDSLS连接失败，用户关闭提示后仍未返回，已停止该独立批处理。来源未变，无可验收读取结果。不要重放该失败命令；插件已有构建/加载证据保留，按钮可见和实际点击仍待验收。

本轮重建完成：任务592055bc3830439ea6994e8917b322e3、运行steering-be611d5e73f04da69d9e7ff3759be6ad，revision 13 completed。五步HTTP流程完成，初始5mm及改参6mm均关闭重开读回；四个上游文件/哈希与原点确认不变，只重跑rim_guides。索引migration/standard-rim-guides-acceptance.json。当前模型为6mm并保持打开；回到5mm被“Parameter candidate already attempted”规则拒绝，没有CAD改动，不能记成5→6→5成功。业务允许范围及DS未评估。

首次新任务在保存后的展示阶段错误地读取空PartBody体积，已局部修复present：空Body不提供体积/面积，有实体时仍测量且错误继续传播；旧任务只读保留，新任务重新开始并通过。相关回归及可复用tests/cad/verify_rim_guides_readback.py已补充。原有实体展示路径保留，未新增状态所有者或任意执行入口。

后续先补复杂约束截面或不依赖其阻塞的已批准工序，原生CAA读取仍待解决；不得重复已通过整链代替补缺。能力目录更新计入代码签名，本轮服务停止后旧任务只读，新命令需新服务任务。未执行开关包络消费者补充，不扩展孤立探针或重复打包。

## 目标与执行边界

按批准方案交付CATIA C++插件、同机Python服务及串行CAD执行端，知识树基本能力全部必做。CAA/RADE已由用户补充为可用；已定位验证工程并完成AI CAD DLL构建/加载。插件按构建、加载、界面注册、实际点击四步独立验收；不能把CLI或注册日志当作点击通过。插件问题限定三轮有依据尝试，不可行记录待完成后继续其他能力。SOR及澄清 > 知识树 > Part > 视频。禁止编造业务值、DS规则、无限探针或重复打包；不新增独立Agent交付。

## 当前阶段

| 阶段 | 已有事实 | 剩余出口 |
|---|---|---|
| P0 | 基线哈希、路径迁移表、148步能力目录、知识库四类入口收敛 | 案例和历史测试已分类；完整源资产证据清单及部署收口仍需核对 |
| P1 | 临时HTTP客户端真实辐板已通过；CAA DLL构建/加载通过，注册回调已记录 | 桌面工具拒绝访问CATIA；按钮可见、实际点击、插件发起真实流程待完成 |
| P2 | src迁移、应用服务、串行COM绑定、模型HTTP边界、方向盘Skill迁移 | 新模型客户端真实CAD联调；旧包归档和实际部署验收收口 |
| P3 | 同运行辐板→辐条及张力局部重跑通过；六输入→基准→引导HTTP保存读回与局部重跑通过 | 复杂截面/真实轮圈实体、完整辅助面及环境消费者、工程测量等能力目录缺项 |
| P4 | 未完成 | 完整生成/检查链与有效测试、目录迁移项关闭；正式环境和SOR范围仍保留 |

## 可复用证据

- migration/baseline.json、migration/path-map.json：原始代码和迁移处置；旧运行只读，代码/流程变更不能隐式续跑。
- migration/service-acceptance.json：任务9dad2b32d4e14865ba0f95b3fa701552，90°检查失败→9°恢复，revision 11 completed；两角10°/9°，体积205282.0426273626mm³，用户肉眼确认，DS未评估。
- migration/armature-chain-acceptance.json：任务5bd1f76f0be441649ec3fb831ab8465e，revision 17 completed；外部仅step2，本运行辐板供辐条消费。张力0.8→0.9仅重跑桥接/组合，上游哈希及辐板确认不变；最终体积278703.49948765634mm³。用户已确认，DS未评估。
- 中性线已修复为真实拓扑顶点关联；原件自动编号/拼接BRep和Point2D直接作三维线支撑不再使用。证据及有界失败诊断在runs/armature-chain-20261205。
- migration/model-service-acceptance.json：新版模型适配经用户明确授权，仅向Qwen发送Skill及size=1→2合成上下文，两次提案通过。真实回环HTTP服务契约使用CAD工序替身，不冒充真实CAD联合验收。
- 此前94项测试通过；插件新增3项通过，本轮关联基准新增3项及15项相关回归通过。未重跑全量100项；Skill历史格式校验保留。

## 最新代码边界

clients/model_cli.py替代dev/qwen_steering_acceptance.py。src/ai_cad/model_adapter.py只提参，无COM/子进程或运行状态；应用服务model_context核验哈希并省略输入路径。客户端持久化请求ID，超时后查询原请求，不重放未知操作。宿主按授权处理阶段确认，模型无确认工具。Skill已迁到skills/steering-wheel-design；旧脚本及旧README归档于archive/legacy-model-cli。

模型API边界兼容开发Qwen和正式本地OpenAI兼容端点；正式本地模型部署仍按用户安排留到正式阶段。公网外发需覆盖具体材料的授权，本轮新增授权仅为Skill及合成协议上下文，不扩展为业务CAD资料。

## 下一步及恢复注意

1. 先核对git status和最近提交，保留用户新建的.vs/等工作区内容，不能覆盖。知识库正文和README为当前入口，历史进度不覆盖本页。
2. 手套箱迁移已完成：examples/glovebox/handle_base保留原数据，pipeline保留原delivery独立执行器，verify.py离线验证879步通过；984个文件移动时全部哈希一致（迁后仅案例README补充目录说明）。migration/glovebox-move.json记录逐文件来源及哈希。能力目录4项引用测试通过；未执行CAD重建或打包。生产Python无案例导入，能力目录仅保留历史实现索引。
3. tests现有22文件/94方法分类保留；40个显式CAD脚本移入tests/cad，旧直接CLI仅供support内历史机制测试，生产入口统一clients/cli.py。修复verify_steering_retry中失效的runtime.baffle引用；描述用例改为真实HTTP客户端契约。手套箱开发驱动/策略归入examples，5个调查/早期重建脚本原样归档。证据migration/cad-script-move.json。
4. 三个登记流程已迁入src/ai_cad/steering_wheel/workflows；clients/workflows.json、测试和包数据同步。18个旧项目文件移动前后哈希一致，历史说明/请求/独立源定义归archive/legacy-steering-project。原基线path-map无pending_classification；旧生成包归档及实际部署验收仍待收口。快照白名单仅含50个运行所需源文件，移除旧CLI/调查/测试，未实际打包。证据migration/steering-layout-move.json；12项受影响单元/服务/目录测试通过，未重跑完整94项或真实CAD。
5. 按能力目录补关联基准、真实轮圈及校核能力。6点引用/符号、偏心距中心身份、区域最小截面/拔模和中性面派生缺口保留；可做不依赖争议值的操作，不自定DS通过。
6. CAA验证工程在C:/Users/Jichao/.codex/visualizations/2026/12/05/01a24418-0a3a-7783-8040-0ea543dc413c/caa-validation。已复用R32/RADE B32/VS2019 14.29；SDK临时选10.0.19041.0（不声称完整官方矩阵）。clients/caa为源码，runs/caa-plugin-20261205/build为构建运行目录。独立CATEnv保留原路径，新增方向盘图标与CATGraphicPath；25572已用新资源启动，图标显示及按钮点击仍待验收，不为刷新图标再次重启未保存模型。
7. 当前CATIA PID 25572，原25224已退出后才启动新宿主；服务执行代码已变化，新任务前必须核对活进程并重启服务。原31404会话的七份保存件及恢复记录保持原证据。当前保留Part1.CATPart技术夹具和Part4.CATPart真实输入基准，均未保存；空白失败目标Part3已确认无特征后关闭。不可在未处理保存失败前重启或丢弃。
8. 文件系统已切为full access，脚本读写D:/ai_cad成功。旧@oai/sky仍在激活CATIA前返回not approved to use cnext；用户指出另一入口mcp__cua_repl.js来自unified-computer-use，配置已启用但当前工具列表未注入该入口。不得把旧入口拒绝推广为所有Computer Use不可用，也不绕过工具访问限制。
9. 用户授权后续开发验证跳过肉眼检查，可用user-authorized-automatic-technical-confirmation，仍绑定revision和指纹，不伪称人工检查，不替代正式SOR/DS确认。

## 本轮P3关联基准恢复点

新增native_symmetry基础步骤，对应0021–0026；原Part实测对称面为Plane2Lines，父项为中点连线及管柱轴线。生产实现用原生点线引用，复用现有点对校验，拒绝不共面的管柱；未导入案例代码、未改变运行状态归属。合成夹具六特征创建、父点Y平移0→5mm后的关联更新及特征数量不变已实测；目录仅将creation/parameter_update标为限定夹具sample_verified。

tests/cad/verify_native_symmetry.py首次SaveAs报权限错误，运行尚未进入新工序；在同一未保存Part1上继续调用生产构造，结果在runs/native-symmetry-20261205-164908/unsaved-result.json。保存到Updated.CATPart和短路径均失败；用户已关闭提示。目录ACL/进程用户/受限SID检查未发现阻止写入的依据，未改权限。所有脚本调用已终止，没有后台未知建模。保存重开、运行时实际消费、真实输入及DS仍未完成；不得把内存更新成功当成完整通过。证据索引migration/native-symmetry-progress.json。

## 关联原点与距离参考恢复点

native_datum已接入执行端：辅助线→两线平面→两次求交→关联AxisSystem；另有偏置面→极值点→正投影→关联距离线。几何函数不管理运行状态或文档生命周期。两者仅在合成夹具内实测：底部支撑-5→-8mm使原点同步；父点绕Y转30°后轴向同步，仍只有一个原生轴系。距离分支初选错极值侧得到47mm而SPA最小距离为43mm，检查拒绝；将现有极值类型1改0后通过，偏置30→40mm使最小距离43→53mm，四个特征数量不变。数值仅为测试夹具，不是业务参数或DS阈值。索引migration/native-datum-progress.json内保存原报告路径、SHA256与小型结果快照。

原step2核对的法线是LinePtDir，Point.DisplayName为“点.4”，方向引用对称面；原点交线与A面相交。本次对HybridBodies/HybridShapes唯一遍历未找到“点.4”，真实种子身份尚待解析，不以猜测坐标替代。该只读脚本已失败退出且关闭原件，没有未知后台调用。未重新运行完整CAD测试或SaveAs，当前Part1仍须保留。新增5项及目录/流程/恢复/版本共27项相关测试通过，未重跑全量测试。保存重开、真实输入、持久流程消费和DS仍未完成；扩展CAD测试脚本准备好但未宣称通过。

### 后续种子引用核对

只读SPA读回原法线Point引用成功：其坐标与原300mm偏置面到A面的最短距离落点完全一致（差0mm）；这定位了几何角色，尚未证明原“点.4”的历史生成机制。未来夹具流程已调整为对称面→距离参考→原点/轴系，种子引用SurfaceExtremum而非独立坐标点。当前未保存夹具内已接通该引用，球半径2→3mm使种子点同步变化。首次连接暴露测试球面原来依赖生产轴系的环；已恢复旧引用、将球面改绑独立FixtureSphereAxis后接通，未删除生产特征。当前轴系总数2（夹具1、生产1），其余生产特征保留；保存重开及持久流程消费仍待完成。证据追加到migration/native-datum-progress.json，不覆盖较早的单轴系试验事实。

## 真实输入基准恢复点

生产design_inputs操作仅向空Part导入显式绑定的点/曲线/曲面，逐项核对位置、长度/面积，冻结输入来源由哈希管理；不带入原轮圈或基准。真实样件六输入已导入并重建对称面、距离参考、原点和轴系。复杂A面返回多个极值：现按独立SPA最短距离筛选唯一候选并关联提取ClosestSurfacePoint，并列候选仍拒绝。原辅助平面允许非共面两线，新流程沿用从原件读回的明确设置，不把合成夹具的严格共面条件推广到真实流程。

最终Part4含六个输入、四个几何图形集、一个生产轴系，PartBody无实体特征；原点与原件差1.0942358130705543e-12mm。参考偏置300→310→300mm使距离112.34114236983174→122.34114236983174→112.34114236983174mm，原点不变；测试扰动不是业务范围。来源未修改，失败及恢复报告在runs/native-basis-inputs-20261205-175707，索引migration/native-basis-inputs.json。

reference_basis四步流程已登记：design_inputs→symmetry→reference_distance→origin，末步保留确认；偏置改参保留前两步。43项相关单元、依赖恢复、版本及服务契约测试通过，未重跑全套测试或打包。保存重开、HTTP整链消费、完整CAS检查及轮圈生成仍未完成，不把内存技术成功记为DS通过。本轮只读许可证设置为DemoMode=False、已选数量0、默认数量194；这不是已授予许可证状态或保存根因的证明。已询问用户许可证勾选及Folder Current状态，尚待回复，未改许可或文档环境。

## 真实轮圈引导恢复点

同一真实输入Part4在B10后新增B30_RimGuides，含3个多重提取、2个外推、4个比例点、3个裁剪；当前共5个几何图形集、1个轴系，仍无轮圈实体。12/9/6方向的引导长度及采样位置与原件一致到技术容差。外推5→6→5mm和9点首分割比例0.20→0.25→0.20均通过，另外分支保留，参数已恢复。报告及哈希见migration/rim-guides-progress.json。

第一次多重提取失败是搜索引用不能直接用于编辑约束；借鉴历史手套箱句柄转换，使用本运行A面的实际有界边重新绑定后成功。只移除失败的B30容器，没有重建B10或导入原引导线。生产模块不依赖案例代码。新reference_rim_guides登记五步依赖，未完成持久HTTP链；保存限制、复杂约束截面和DS仍待解决。保留当前未保存Part1与Part4，不盲目重复SaveAs或重启。

本轮46项受影响的单元、能力目录、依赖恢复、版本及服务契约测试通过。未重跑既有CAD场景或打包。新增操作仅扩展现有CAD执行端与登记流程；native_guide保留独立通用裁剪用例，reference_basis保留基准单独运行契约，没有新增状态所有者或生产到案例的依赖。

## 下一步：复杂截面原生偏置边界

已只读核对知识树42–44行及原step2的12/9/6点草图。9点草图有25项约束；相切.166的源引用虽同名“标记.1”，其实际长度/采样位置唯一对应第一个标记，不能依名称任取。两个标记的最小距离约6.199930mm只是测量值，不是已读取的原生偏置参数；暂不将6.2mm硬填进9点工序。12/6点还包含曲线与关联偏置，不能降为独立线段或只复制轮廓。

本机官方SDK已找到CATI2DOffset.GetReferenceGeometry/GetOffsetParm、CATI2DOffsetOperator.GetOperMode及CATI2DWFFactory.CreateOffsetCurve。下一步在已批准的CAA操作边界内补原生偏置读取/创建，先确认引用与有符号参数，再连接约束草图；不把缺少Automation方法说成没有官方接口。只读结果、哈希和待办见migration/rim-sections-readiness.json。当前没有新建截面、没有提升能力状态；Q05仍未关闭。保存问题的有限网络查询未得到可用于诊断本机根因的官方依据，未继续扩大搜索或修改设置。

## CAA草图偏置读取进度

src/ai_cad/cad_native/AICADNative与客户端框架分开，已加入现有prepare_build/build链；源码BOM及直接框架依赖修正后编译链接通过。原生读取器只读指定Part，不操作交互宿主；完整成功结束记录、源哈希及已有文件保护由显式集成入口核对。9项受影响报告/客户端/能力目录测试通过，没有打包或重跑建模。

首次CATSTART错误Product Not found已通过使用运行时程序名修正；第二次进入程序后Create_Session返回0x80004005，尚未打开Part。原件哈希未变，无原生读取进程残留，CNEXT 25572仍是原交互实例。未确认根因，未改许可或反复启动。最终构建另验证输出文件已存在时退出3且测试哨兵不变，不代表会话或几何读取通过。报告、构建日志及哈希在migration/caa-sketch-offset-progress.json。原生偏置读取/创建与12/9/6复杂截面仍待完成；知识树能力状态未提升。

后续恢复先处理CAA会话可用性或经过验证的宿主内调用边界，保留未保存模型；没有新环境证据时不重放同一批处理失败。可并行推进不依赖此原生引用缺口的已批准工序，不能用无关联轮廓替代截面依赖，也不能把这一个阻塞泛化为所有CAA不可用。

## 保存诊断补充（2026-12-05，当时记录）

用户澄清有限尝试必须包含按错误码查询本地/网络资料并做有依据恢复。当前独立CATIA实例25572保留Part1与Part4；内部VBScript对Part1执行一次SaveAs也返回E_FAIL，没有文件，提醒设置已恢复。脚本初次因Application无HWND属性在调用前退出，改用现有application_processes唯一宿主核对后才执行SaveAs。证据migration/save-entry-diagnosis.json。

精确中文提示在本机CATOmbDRMError.CATNls中对应ERR_DRM_SAVEAS_REFUSED。此为错误分支定位，不证明文档加密、许可异常或OS写权限问题。用户截图证实Folder为Current且当前页无DRM标签；旧版资料中的菜单入口不适用。独立CATEnv保留原路径，新增插件bin仅有AiCadClient DLL/PDB；未发现新增DRM变量，但不据此排除会话内部策略。未更改DRM、许可、ACL或CATSettings，未重启或导出降级几何。普通Save与保存重开未验收；不能把CAA Create_Session的通用E_FAIL认定为同一原因。

原计划补开关包络消费者时收到用户纠正，已暂停；尚未修改登记流程、测量代码或测试。下一步先依据当前会话/正规环境对比证据处理保存，或将具体缺失信息记录后继续已批准主线，不再简单“换工具报错即退出”。

## 收口条件

全部非暂缓项验收后，先把长期使用方法写入README、有效契约写入测试、必要证据归档，再清理此临时文件。插件未完成验收项保留说明。局部通过或尚有缺项不能触发清理，也不能标记整体目标完成。

本轮相关回归共29项通过（服务、插件设置、输入、基准流程、引导、展示、能力目录及原生报告契约）；未重跑全量或打包。新建展示测试只保护空Body误测体积这一已复现故障，有实体测量路径保留。

## 标准宿主内CAA读取准备

独立批处理许可失败后，本轮只核对官方本地SDK与现有插件命令：CATFrmEditor::GetDocument可取得宿主文档，且GetCurrentEditor应在命令构造时调用。已将偏置遍历从批处理抽入CAD原生层AiCadNativeRead DLL，批处理保留原会话/输出生命周期并链接该库；没有把CAD解析迁到客户端，也未启动独立会话或修改当前模型。

同一RADE/MSVC构建成功，DLL及批处理链接均通过，证据migration/caa-host-read-progress.json。接口借用CATDocument，输出流及异常只跨同工具链C++模块；不是跨进程协议。下一步接标准V5宿主内只读命令，核对目标文档和完整报告，再读取偏置引用/有符号参数。尚未宿主执行、未完成复杂截面，不提升几何能力状态。当前工具列表仍无mcp__cua_repl.js，不能将构建通过当按钮点击通过。

## 宿主内偏置读回完成（后续恢复以本节为准）

标准V5 PID668内调用只读命令成功，完整报告11项，源及副本哈希不变；已恢复上一窗口五份保存件，当前仍打开6mm引导模型。本节替代上节“宿主执行待验证”，旧独立许可失败仍保留。证据migration/caa-host-command-acceptance.json，含DLL、模块加载、完整原生报告、启动与恢复清单哈希。

9点Offset.1真实引用A面（GSMBiDim.1），原生值-6.2mm、内部值-0.0062；操作模式1、传播0的枚举含义尚待核对。12/6点十项偏置引用2DFrozenSpline且有正负6.2mm，不可用统一符号或原来6.199930mm测量代替。下一步核对这些冻结样条的源几何以及创建接口，再做关联更新；知识树Q05未因此自动关闭，复杂截面和工程检查未完成。

首次构建客户端因重复BOM失败但RADE退出0；核对日志和缺失DLL后修复、增量编译链接通过，记录两份日志。新build.cmd增加日志及产物门槛，测试核对可区分原始编译失败与修复日志。宿主只读命令及解析器新增PID校验，3项报告测试、4项客户端测试通过。旧空宿主Quit未结束，确认无文档后仅结束该本轮进程，未丢弃未保存文档。正式宿主已恢复，未启动独立CAA许可批处理，未更新几何能力验收等级。

## 9点求交偏置实现与支撑缺口

本地CATSketcherUseItf/PublicInterfaces/CAT2DOffsetDefs.h已确认：原9点模式1为Intersect、传播0为None、角类型1为Sharp。原-6.2mm是外部A面与草图平面求交偏置，不是投影。CATI2DWFFactory.OffsetGeometry对应此构造；12/6点内部2D曲线偏置仍是另一种形式，不混用。

已在CAD原生库新增AiCadCreateSectionOffset，要求唯一来源/目标、空且未编辑草图，使用显式mm参数；CATICkeParm.Valuate(double)按SDK规定以MKS赋值并读回后求解。独立写命令AiCadSectionOffset与只读命令分开，共享绑定/报告生命周期，不保存文档，不改变只读语义。代码及命令构建均通过，索引migration/caa-section-offset-progress.json。

真实已生成引导Part副本的准备被草图轴系检查拒绝：以B10辅助平面作支撑后，SetAbsoluteAxisData返回的方向与原9点不一致。未调用原生偏置创建，未将编译当作几何通过。诊断另存RejectedFrame.CATPart并关闭，当前标准V5仍为668，6mm引导模型已恢复显示。下一步由CATISketch.GetPlanarSupport读取原9点真正支撑，正确重建关联草图再调用；禁止直接去掉轴系检查或改用固定坐标无关联轮廓。未提升能力目录状态，未重复原生读取或打包。


## 轴系支撑与标准窗口恢复（2026-12-05，当前恢复点）

本节承接“9点求交偏置实现与支撑缺口”：原件只读确认9点为轴系YZ面、12/6点为ZX面，原件与副本哈希不变，证据migration/caa-sketch-support.json。因此先前“真正支撑待读取”已解决；先前失败试验及未完成创建的事实保留。创建接口增加明确的本运行轴系名，通过GetPlaneBRepAccess/FeaturizeF取得关联支撑，没有导入原截面成品。

限定恢复中先发现CATEnv中文源名乱码，Unicode进程环境传参后读回正确。原生只读确认新草图支撑为YZ面，但GetAxisData仍与期望方向不符；补做支撑Update后仍返回Native axis plane sketch frame mismatch。三次调用分别止于名称校验、方向校验、方向校验，均未调用OffsetGeometry创建偏置。没有删除方向门槛、改业务参数或重复未知结果的写入。相关文件、日志及诊断Part哈希见migration/caa-section-axis-progress.json；此项保持待完成，不提升能力目录证据等级。

下一次处理此项须先查明滑动/定位草图的方向契约，再据明确依据修改；不得原样重复当前失败调用。本轮两次构建通过，最后构建包含具体错误JSON转义，4项插件契约测试通过。Diff审计限于CAD原子支撑、只读元数据及命令诊断，没有增加流程状态所有者或改变客户端服务协议；保存仍由执行端完成，CAA原子不保存或关闭宿主文档。

失败诊断已另存，五份原已保存文档已在标准CATIA V5 PID24172重开，当前显示成功的6mm轮圈引导模型。新窗口恢复必须重新核对活PID，不能直接复用本节数字。已验证HTTP五步流程及5→6mm局部重跑证据仍以migration/standard-rim-guides-acceptance.json为准；本次不重复这些通过项目，不将重新打开文件称为重新构建全流程。插件实际点击、复杂截面、完整轮圈及DS检查仍未完成。


## 定位截面求交偏置通过（当前恢复点，替代上节创建待完成）

官方本地CATISketch.h明确AttachToPlane转为滑动草图；CATISketchPositioning及CATSktPosSupportMode.h提供以轴系平面定义定位草图的接口。本轮改为关联本运行轴系YZ平面、原点投影和Y轴平行方向，经EvalPosition和原有严格坐标系检查后创建成功。没有取消检查或写死空间坐标，API保持不变，仅修正既有CAD原子内部定位实现。前节各失败记录保留，其“创建待完成”由migration/caa-positioned-section-acceptance.json的实测结果替代。

标准V5 PID39344中实际生成OffsetGeometrySet，引用本运行A面，Intersect模式、Sharp角、None传播，原生值-6.2mm。SPA曲线长度543.1387610045542mm，改为-6.3mm后542.2460605512279mm；两份文件保存关闭重开后值与长度均保持，草图方向及更新状态通过。-6.3mm仅为技术扰动，不是获批业务范围。原件哈希不变，之前五份保存文档已恢复，当前显示已保存的Section9.CATPart（-6.2mm）。

构建编译链接通过，证据包含DLL、原生读回、测量报告和两份Part哈希。该结果只关闭9点外部求交偏置的独立创建/参数/持久化缺口；尚未连接服务工序，尚未生成完整约束截面，不能提升整个复杂截面能力为完成。下一步接入同运行CAD执行边界，并补全9点约束及12/6点内部曲线偏置；Q05和DS判据仍保留。命令不保存/关闭文档，生命周期仍由执行端管理。没有新增流程状态所有者、公共类型或客户端协议。


## Python到宿主CAA接入（当前调用待返回）

新增src/ai_cad/native_bridge.py，作为串行CAD执行端内部入口。read_offsets/create_section_offset只接受明确文档、独占运行目录及固定参数，不接受脚本文本或任意命令。固定VBScript通过SystemService.Evaluate的VARIANT参数设置当前进程环境，避免CATEnv中文解码及每次重启宿主；标准V5 PID39344已验证A面参数往返。调用前核对唯一宿主、激活目标与参数往返，调用后要求报告PID及完整结束记录；不保存文档、不自动重放。服务任务状态及CAD生命周期职责未转移。

原生报告解析从tests/cad提取至生产native_report.py，旧测试入口复用同一解析器。7项接入/报告契约测试通过，覆盖中文以数据传递、参数损坏不发命令、错误文档不发命令、原生失败及重复运行目录拒绝。未新增服务公共端点，登记工作流尚未接入，不能宣称HTTP集成完成。

真实接入尝试的执行会话73520仍在等待；运行目录runs/native-bridge-20261205目前仅有目标Part副本，未创建create子目录，说明尚未进入native_bridge命令阶段。可能是打开同源副本时的CATIA提示，尚未确认；已询问用户提示文字，不重复调用或重启。下一轮先轮询73520/检查实际运行状态，不能把观察超时当失败重试。既有定位截面创建和持久化通过证据不受此次待返回影响。


接入结果校验补充：create_section_offset现在要求目标草图恰有一项OffsetGeometrySet，源引用名称、Intersect/None/Sharp枚举及MKS偏置值必须与请求一致。完整但空的报告、错误引用、投影模式和单位错千倍不能判为创建成功。9项相关契约测试通过，已用此前真实原生报告离线核对新校验（未重新发送CAD命令）。公开接口和状态归属不变。执行会话73520再次轮询仍运行，未创建原生命令目录；当前源码变更不会改变该已运行Python进程，待其返回后仍须按实际输出核对，不并发重启试验。


## 宿主接入阻塞解除（2026-12-05，当前恢复点）

用户截图确认打开失败原因为会话已有相同内部标识文件，随后关闭提示。执行会话73520已退出，绑定校验拒绝未打开目标，未发出原生命令。记录六份已保存的本轮文档路径后关闭它们，单独打开目标副本，保留所有源文件；未修改文件内部标识，未重启标准V5。

随后的参数核对发现SystemService.Environ读出启动时旧路径，而WScript PROCESS环境已写入新路径；改为固定脚本返回同一Windows进程环境的六项实际值，不取消核对、不拼接用户脚本。一次参数校验失败发生于命令前，后续使用新请求目录继续。9项契约测试通过。

Python→CAA创建偏置→保存关闭重开→Python→CAA只读已在同一PID39344通过，两次原生记录完全一致，SPA曲线长度543.1387610045542mm。当前保留runs/native-bridge-20261205/Section9.CATPart打开供查看；原六份文件仍保存在原路径，恢复清单在该运行目录，避免同时重开同源标识冲突文件。证据索引migration/native-bridge-acceptance.json。本节替代上节调用待返回状态；完整约束截面、HTTP工作流接入及按钮点击仍未完成。


## 9点偏置接入CAD工序（当前恢复点）

section_offset基础步骤已纳入cad_execution及运行时操作白名单。只消费本运行A面和轴系路径，建立空草图后由原生定位/求交命令构造；返回实际参数、曲线长度和方向，保存关闭仍归执行端。当前生成曲线名“标记.1”按本机中文版实测绑定，其他语言环境尚未验证。未生成完整约束截面或引入默认业务范围。

真实执行端以此前已生成的5mm轮圈引导资产起跑，输出section9-output.CATPart，偏置-6.2mm、曲线长度543.1387610045542mm；保存关闭重开后全部读回一致，上游输入哈希不变。索引migration/section-step-acceptance.json。标准V5 PID39344当前打开绑定SeededProfile及该成功产物，不重开之前同名冲突副本。

reference_rim_guides登记定义追加第六步section9_offset，新参数section9_offset_mm默认值来自原件原生读回，业务范围未提供。单参改偏置仅失效第六步；改引导外推会连带失效截面。17项受影响测试通过。该六步定义的HTTP整链及局部改参尚未实测，旧五步已验收运行只读保留，不能把旧验收推广为新定义通过。下一步重启服务加载本次代码，以新任务完成六步贯通，不隐式续跑旧任务。


## 六步HTTP与截面局部重跑通过（当前恢复点）

新版reference_rim_guides经本机HTTP服务执行，任务fb0ca57f8cbf46a6a5007c0ea6d4e316、运行steering-87486535eae8499b9bbd6e0dd2e92c41，在同一标准V5 PID39344连续完成六输入隔离、对称、距离参考、原点、引导及9点关联偏置。原点确认按既有授权标为自动技术确认，未伪称人眼或DS验收。初始revision11 completed；-6.2→-6.3mm后revision14 completed，只执行section9_offset，上游五份产物及哈希和确认均保持不变。

两次最终产物均经保存关闭重开并核对参数、方向及SPA曲线长度，分别543.1387610045542和542.2460605512279mm。证据索引migration/section-http-acceptance.json绑定两次状态、读回、报告、确认及Part哈希。本节替代上一节六步HTTP待验收判断，旧五步及单步证据保持原范围。当前成功-6.3mm产物打开；服务执行会话44386仍运行，无待执行任务；后续代码变化须重启服务、新建任务，旧任务只读。

当前该技术链具备实际上下游消费与局部失效证据，但只有9点求交偏置，不是完整约束截面。下一主线为补齐9点约束及12/6点内部样条偏置，再连接轮圈Rib/Loft；不可用当前非空曲线检查代替截面工程规则。插件点击及DS仍未验收，本轮不重复全量测试或打包。


## 9点约束截面构建通过（当前恢复点）

已核对原9点草图记录：十条闭合轮廓线、三条构造线、25项约束。相切.166引用未偏置A面交线，不能用此前偏置曲线代替；偏移.168为测量模式，不能把14.658857mm测量转为驱动常量。新section_profile模块在本运行定位草图内以Factory2D.CreateIntersection补建关联交线，并创建共享顶点的闭合线、对称/平行/相合/相切和明确驱动尺寸。section9_profile.json只保留构建所需初始坐标与约束，绑定原件哈希；坐标用于求解初值，不取代约束，尺寸未当作业务允许范围。

实际创建25项约束全部Status=0，初始十点坐标与参考记录在1e-5mm内一致，闭合端点误差通过。驱动宽度13→14mm，面积87.48132344383157→90.7813234438363mm²；两份文件保存关闭重开后坐标、宽度、面积及25项约束一致。索引migration/section9-profile-acceptance.json。当前标准V5 PID39344打开Section9Width14.CATPart供查看；未修改原件或旧HTTP运行。

本轮关闭9点样件约束轮廓的单模块创建/改参/持久化缺口，尚未将轮廓步骤追加到六步HTTP链，也未验证它对A面变更的全部关联响应；12/6点截面、Rib/Loft和工程规则仍待完成。下一步先将该模块作为偏置之后的基础步骤接入，保留参数依赖和技术检查边界。已有服务44386已因源码变化需要重启，禁止新代码隐式续跑旧任务；旧六步运行仍只读保存。


## 重启前恢复点（用户要求保存后重启）

七步reference_rim_guides已实际通过HTTP：在偏置之后增加section9_profile，固定样件约束由代码版本管理，width_mm显式绑定section9_width_mm。任务2f1694b3947d4d42afc6a36465550aa3，初始13mm完成，改14mm后revision15 completed、回执returned；上游六步输出文件/哈希和原点确认不变。25项约束、闭合端点、实际宽度与面积由生产measure读回，保存重开一致。面积90.7813234438363mm²。19项相关离线测试通过，原件未改。证据migration/profile-http-acceptance.json。

用户要求保存当前零件及进度后重启，现所有打开文档均已保存；已另存字节一致的恢复副本：runs/profile-http-20261205/restart-checkpoint/Steering_Section9_Width14.CATPart。该目录resume.json记录原运行路径、SHA256及已保存文档清单。原执行器产物未重命名或改写。已停止本轮空闲服务进程41360/25676，无待执行CAD任务，CATIA保留成功模型供查看。

重启后先读README标准V5约束与clients/caa/README.md，通过已验证环境runs/caa-positioned-section-20261205/host/launch.cmd启动标准V5（其中旧服务连接配置已失效，须重新生成/指向新服务后再使用插件面板）。核对实际PID及目标文档，不复用39344或旧HTTP端口/凭据。恢复副本与原产物二选一打开，避免相同内部标识冲突。现有运行按原代码签名保留，不隐式续跑；下一主线为12/6点内部样条/偏置及轮圈Rib/Loft。完整轮圈、插件点击、工程检查/DS仍未完成。


## 重启后恢复通过（2026-12-06，当前恢复点）

启动时无CNEXT；旧launch.cmd的direnv目录尾反斜杠导致CATSTART找不到环境，已修正生成器及本次启动文件为`%~dp0.`。标准V5 PID13200已启动，检查点Steering_Section9_Width14.CATPart已打开并完整读回，与重启前measurements一致，SHA256不变。默认空Product1保留，未改原运行产物，未启动服务或续跑旧任务。证据migration/restart-20261206.json；旧PID39344及服务连接仍不可复用。

下一步继续知识树0048/0050的12/6点截面；已读取原只读报告，内部偏置引用冻结样条，仍需确认其生成来源，不能套用9点外部求交或用离散折线替代。Q05符号冲突保持待确认，完整轮圈和DS未完成。


## 12/6点截面源曲线核对（2026-12-06，当前恢复点）

知识树文件SHA256仍为d7462f…232ce2，骨架建模知识树42/44行要求五处内部料厚偏置；6点H44/L44与Part原生符号一致，但T44/W44的12点引用冲突保留，不据此自行关闭Q05。原件两处草图各24条固定样条，实际长度及三点采样记录逐项完全相同。偏置分别只引用12/15/14/13/17及18/19/20/21/23。

本轮仅为解决主线源曲线来源，使用已生成输入的独立副本创建A面与全局ZX平面的求交，得到27条边。24条原曲线的三点到候选边SPA最短距离均读回0；长度差最大约0.000101mm。同参数采样中点位置可相差0.627mm，因此不能把同参数中点距离直接当曲线偏差。上述有限采样支持从A面重建的路线，不证明完整曲线等价，也不证明原人工操作的全部过程。诊断使用全局ZX，不作为生产关联定位验收。来源Part未修改；中途路径参数类型与拓扑搜索类别错误均在同一工作副本内修正，未重复创建交线。诊断Part已保存并关闭，当前重新打开成功9点检查点。

证据索引migration/section-source-reconstruction.json。下一实施步骤：复用本运行A面与关联对称面求交，唯一选取并投影所需边到定位草图，再用本地官方CATI2DWFFactory::CreateOffsetCurve建立内部偏置，读回引用、方向与有符号参数；然后构造完整约束轮廓并验证改参/重开。不得导入冻结样条替代关联生成，不能将本轮诊断算作12/6截面已实现。未新增生产API或服务状态，未改业务尺寸、DS规则或旧七步验收。当前知识库仍需同步此前七步流程结果，尚未改写其受控事实。


## 12/6点关联截线模块（2026-12-06，当前恢复点）

新增section_sources.py及版本绑定的section_sources.json，消费本运行A面与B10关联对称面，重新求交、唯一匹配并提取十条实际边，不复制源Part样条。选择器复用已有rim_guides的长度/三点唯一匹配和实际BRep句柄转换；JSON记录新求交边的几何签名，不是构造坐标。CAD模块不保存文件、不开关文档、不拥有任务状态，尚未接服务流程。初次读回错误属性ElemToExtract，查本地官方CATIAHybridShapeExtract.idl后修正为Elem，无重放构建。十条曲线的长度、采样及父引用保存重开一致，原检查点哈希不变。

上游更新验证未通过：替换求交父面失败；另一次在构造前固定偏置面引用，0→0.1mm技术扰动后求交更新成功，但十个Extract失效。失败记录完整保留，不能将创建与持久化结果升级为上游参数更新通过。公开提取说明提示拓扑命名歧义可能导致错误（https://catia-v5-help.anarkia333data.center/online/cfyug_C2/cfyugextractsubelem.htm），只作为后续定位线索，未证明本例具体歧义根因。没有取消更新检查或自动模糊重绑。失败副本未覆盖默认产物，当前标准V5显示已保存默认AssociatedSectionSources.CATPart。

证据索引migration/section-sources-acceptance.json分别标注creation/save_reopen=true、upstream_parameter_update/workflow_consumption=false、engineering_check=not_evaluated。7项受影响匹配/轮廓测试通过。pyproject补充根级JSON资源，避免section9_profile及本次选择器在安装分发时遗漏；没有重复打包。Diff审计：新增的是CAD内部构造入口及固定样件数据，没有改变服务协议、既有工序或状态所有权；未产生替代旧实现的分支，旧rim_guides继续被原流程使用。完整12/6草图、内部偏置及稳定拓扑更新仍待实现；后续不得以当前失败模式作为可改参能力交付。


## 12/6点关联投影及内部偏置通过（2026-12-06，当前恢复点）

新增固定CAA命令AI CAD create internal section offset及Python窄入口create_internal_section_offset。源码共用定位和偏置参数处理，原9点入口语义保持不变；12/6点关联本运行轴系ZX平面、原点和Z方向，按样件X/Z水平/垂直轴检查。ProjectGeometry的iDatum=0保持关联，由实际投影曲线创建CreateOffsetCurve，不导入冻结样条。目标中已有同源投影时拒绝重放；Python核对目标、投影引用、2DOffsetCurve类型、有符号MKS值和完成报告。没有新增服务端点、任务状态或模型任意脚本接口。

本机构建编译/链接通过，已保存全部本轮文档后正常退出旧标准V5并用新CATEnv启动PID19108。DLL实际加载路径为runs/caa-internal-section-20261206/build/win_b64/code/bin。12点五条及6点五条原生内部偏置均创建成功，位置采用知识树及Part已有值；6点按H44/L44及原生Part符号技术复现，不关闭Q05冲突。12点第一偏置-6.2→-6.3mm，长度22.116558331051287→21.958956471072mm，保存重开值与长度一致。重复同源投影被拒绝且几何数不变；共用实现后的原9点求交命令实测长度543.1387610045542mm，未回归。10项桥接/报告契约测试通过。

证据migration/internal-section-offset-acceptance.json区分构造、偏置参数更新、持久化与未完成项。上轮平面移动导致提取边失效的事实继续有效；这次偏置改参成功不代表上游拓扑更新通过。完整12/6约束轮廓、符号方向与原轮廓几何对照、工作流接入、完整轮圈和DS仍未完成。当前打开并保存的是runs/caa-internal-section-20261206/InternalSections_Offset63.CATPart，默认十偏置文件仍在InternalSection12.CATPart。新启动目录的服务连接仍指向旧已停止服务，插件面板不得据此宣称可用；下次接服务须更新连接配置。

Diff审计与清理：共享的参数校验移至私有_offset_arguments，旧入口复用它，未保留重复校验；原外部偏置路径仍保护9点已验证契约，不能删除。新增原生函数/命令属于已批准CAD适配层内部能力；不提升到完整原子能力验收。下一步补12/6完整约束轮廓并核对内部偏置方向，再处理局部重跑/关联更新；未同步知识库受控事实，后续需按写前门禁集中更新已取得证据。


## 12/6点约束轮廓通过（2026-12-06，当前恢复点）

新增section_pair_profiles模块及固定样件定义。两处各十条闭合边、两条定位构造线与23项原驱动约束；12点另以本运行Section12Source2的关联端点投影保留偏移.156，只读模式1，读回14.36618867630034mm，不将原测量值写成驱动。偏置原生辅助线点由CATIA管理，原件冻结样条的固定约束未照搬；当前24/23项不是原125/134项逐节点复刻，但原轮廓驱动约束完整保留。

首次6点虽约束Status=0，却落到自交解支，坐标最大偏差8mm。初始结果及失败判定保留于initial-branch-mismatch.json，不能视为通过。实现增加非相邻边相交/退化检查，明确拒绝鞋带面积非零的自交轮廓；约束建立后再用原件坐标设求解初值，由全部原尺寸约束求解，不添加固定坐标约束。新的完整构造以6点宽14mm成功，改回13mm成功，12点不变，两份模型保存重开读回一致。默认轮廓对原件坐标误差小于1e-5mm；面积由90.7813234438363恢复87.48132344383612mm²。

证据migration/section-pair-profiles-acceptance.json；对应代码定义只将源坐标用于求解初值，源维度未升级为业务允许范围。5项轮廓/自交测试通过。当前标准V5 PID19108打开已保存runs/section-pair-profiles-20261206/ProfilesWidth13.CATPart。旧无效分支文件保留作为失败证据，不作为当前成功入口。

本轮没有新增服务协议或改变9点模块；新入口限CAD内部，文档/状态仍归执行端。Diff审计：新增轮廓模块不替代既有9点相切及测量语义，未删除其有效路径；没有旧回退分支需清理。完整12/6约束轮廓的创建、宽度变化和保存重开已取得样件证据，尚未在登记流程消费，上游边拓扑移动失效、偏置方向完整几何对照及Q05仍未关闭。下一步将源截线、12/6偏置和轮廓接入本运行流程并验证仅相关分支失效；不能把这些局部Part视为完整轮圈Rib/Loft通过。


## 十二步HTTP三截面贯通（2026-12-06，当前恢复点）

登记流程在原七步后增加关联截线、12点偏置/轮廓、6点偏置/轮廓，全部使用本运行上游Part，CAD执行端统一保存关闭。新增两个宽度参数默认13mm，范围未提供；偏置固定值来源沿用知识树/Part，Q05保留。新section_pair_offsets只协调五次固定CAA调用并读回五条曲线，未拥有状态或恢复策略。模型/客户端协议不变。

真实任务b81f5fb3ee274ac187ae69d7460bcb12、运行steering-293cecbf0a5d47a49fb4689af45f671a完成十二步，原点按既有授权自动技术确认。6点宽13→14mm后revision20 completed、回执returned，仅重建section6_profile；前十一项工序（含外部输入共12项资产）的文件、哈希及确认一致。保存重开三处轮廓与报告完全一致，原生偏置共11项。6点面积87.48132344383612→90.7813234438363mm²，9/12结果不变。证据migration/sections-http-acceptance.json。

发现执行签名原只包括Python及能力目录，未保护固定截面JSON；验收结束后已将包内JSON纳入签名。新增签名测试证明改固定定义即变更签名，说明文档不改变签名；9项签名/服务测试通过，此前21项相关工序/依赖/桥接测试通过。本轮服务14712/4808在任务完成后停止；旧任务按原签名只读，不再续跑。当前标准V5 PID19108保留HTTP成功14mm模型打开；后续代码/定义变化须新服务新任务。

README及登记流程说明已更新当前范围。Diff审计保留既有操作契约，只在原CAD执行边界增加三类工序，校验复用原入口；删除重复宽度校验，移除“未登记”的过时说明，没有增加Controller/状态副本。当前连续Part资产令早期变更影响所有后继快照；已证明的是最后一步局部重跑，不冒充任意分支局部更新。剩余主线为稳定拓扑、完整轮圈Rib/Loft及工程检查；知识库受控实施文档仍需按写前门禁同步本轮及此前证据。


## 真实三段Rib创建与改参（2026-12-06，当前恢复点）

知识库已于d68b037同步十二步三截面及未完成边界。本轮按知识树79、84–89行推进轮圈，新增reference_rim.create/measure，消费本运行三处约束截面和分割引导，复用sections.sweep生成三段实心Rib。原Part只读确认截面/引导、MoveProfileToPath=false、IsThin=false；可选参考面/拔模方向getter失败不视为建模错误，但也不足以证明原件确为保持角度模式，完整方向/端面几何对照仍待补。源Part哈希未变。

三段初始体积29277.84686183318mm³；6点宽度13→14mm后29609.963448925402mm³。两份Part保存重开通过，引用及更新状态有效。首次验证因浮点全等比较在约4e-12mm³差值处停止，改用1e-6技术读回容差后在同一已保存模型继续，不重复创建、不更改业务检查。失败result.json与后续accepted-result.json分别保留。当前标准V5显示已保存runs/rim-solid-20261206/verification/RimSegments14.CATPart，服务未启动；上游HTTP原产物哈希不变。

证据migration/rim-segments-acceptance.json；能力目录仅0102/0103/0106构造和重开记sample_verified，0106额外记录宽度更新，其余维度保持pending。未把组合体积读回推广为单段几何等价。下一步以本次Rib端面提取与闭合边界构建两处桥接，再裁剪/镜像，接入服务；完整轮圈、拓扑更新、Q04/Q05及DS仍未通过。

Diff审计：只新增CAD工序模块与真实CAD验收脚本，复用既有扫掠；没有新服务接口、状态归属或失败恢复策略。没有替代旧实现或删除历史路径；新模块不反向依赖手套箱案例。


## 轮圈桥接端面/边界关联生成（2026-12-06，当前恢复点）

新增rim_end_sections，按实际截面面积与引导端点所在平面唯一匹配四个Rib端盖，再从本次搜索结果生成可编辑引用、非传播Extract及BoundaryOfSurface。没有沿用原件BRep编号。四处面积、周长、闭合性及更新状态保存重开通过；6点宽14→13后面积减少3.3mm²、周长减少2mm，其余三处保持不变，重开一致。当前标准V5打开已保存runs/rim-solid-20261206/end-sections/EndSections13.CATPart。服务未启动。证据migration/rim-end-sections-acceptance.json，能力目录仅这八个原步号相应轴记sample_verified，未宣布桥接或工程验收。

参考件桥接的Shapes默认返回AnyObject，按本地官方IDL接口GUID查询后读回HybridShapeLoft。实际SectionCoupling=3、CompStart/EndSectionTangent=1、Context=0、BooleanOperation=2；四个ClosingFace对应Rib1末端→Rib2首端及Rib2末端→Rib3首端。两桥接截面方向分别(1,-1)、(-1,1)。外部切向面getter失败，而GetFacesForClosing返回原生端面，说明应按封闭面计算切向，不能直接用通用AddNewLoft默认路径代替。原件未保存修改；bridge-source.json保留读回与可选getter失败。下一步按该语义建立两段HybridShapeLoft，闭合点按本运行边界几何对应，不复制原顶点编号。

本轮Diff审计：新增CAD层局部端面构造/读回，无新服务协议或状态；不改已有Rib和通用Loft实现。动态选择器仅覆盖当前样件及已测宽度扰动，不宣称任意CAS或上游拓扑变化可用。验收脚本已归入tests/cad。


## 轮圈桥接闭合点受阻与安全恢复（2026-12-06，当前恢复点）

原件四个闭合点与本次端面边界十个实际顶点分别唯一匹配，最大坐标差约2.95e-5mm。新增reference_rim_bridges及固定定义草案，尚未登记到工作流/能力通过项。其设置保持原件耦合3、截面方向、封闭面计算切向及布尔Union；样件坐标仅定位已有顶点，不创建冻结坐标点。

有限两次尝试均未构造成功：首次自行转换搜索WireFVertex字符串，在CreateReferenceFromBRepName处返回0x800706BE并确认CNEXT终止；已移除该转换逻辑。微软资料仅确认该码为RPC调用失败，不能据此推断许可或Windows损坏（https://devblogs.microsoft.com/oldnewthing/20230419-00/?p=108070）。随后按已验证独立CATEnv恢复标准V5，PID30484；使用SelectedElement.Reference原生引用在AddSectionToLoft被拒绝E_FAIL，宿主仍存活。未再重放。两次失败分别保留result.json及recovery/result.json，不能将部分Bridge12To9对象视为创建通过。

本轮已丢弃未保存的局部Loft，重开已保存EndSections13.CATPart，四个端面/边界测量、闭合与Saved状态核对通过。旧Rib和端面证据索引逐项哈希仍一致；服务未启动，当前可查看模型无失败Loft。migration/rim-bridges-progress.json绑定调查和失败/恢复证据。生产工作流不引用草案，完整轮圈仍pending。

下一有限方案：本地IDL及接口文档支持闭合截面由CATIA生成闭合点、ModifySectionCurve返回关联闭合点（https://pycatia.readthedocs.io/en/0.9.4/api/pycatia/hybrid_shape_interfaces/hybrid_shape_loft.html）。先验证是否可取得并调整到同一实际顶点，不省略闭合点对应或将坐标点替代关联引用。AddNewLoft的HybridShape与原件HybridShapeLoft可表达相同设置；此前“不同路径”的表述仅指默认设置不充分，尚无证据证明必须绕开ShapeFactory。

Diff审计：新增草案无调用方、无服务协议或状态变化；危险BRep顶点字符串转换已移除。资料检索与两次调用均针对轮圈主线障碍，没有修改许可或全局环境。剩余目标不缩小，桥接及后续裁剪/镜像仍待继续。


## 两处关联轮圈桥接通过（2026-12-06，当前恢复点）

本轮解除上节闭合点引用障碍。Nothing在pywin32中直接传None；显式VARIANT包装报本地类型转换错。空闭合点的首段更新成功，但末段更新失败且原生返回闭合点不完整，未将自动方案算通过。官方本地HybridShapeFactory.idl明确AddNewPointCoordWithReference接受顶点参照；使用零偏移将搜索顶点转换成持久关联点后成功。无BRep字符串重写、无冻结坐标或取消原耦合/切向约束。两处均采用四个明确关联点从干净上游重新构造，生产measure核对PtRef、零偏移、Loft实际闭合点、截面引用/方向及原设置。

13mm初始体积48772.018341115116mm³，6点宽改14后49285.93518025609mm³；两份保存重开通过，6点闭合点跟随变化，另外三点不变。与参考件单独桥接对照，第一段体积9953.604251对9953.719726mm³、面积6647.232773对6647.225138mm²；第二段体积9540.537660对9540.642264mm³、面积6384.235584对6384.228392mm²。未声明完全几何等价、全域连续性或DS通过。此前自动/显式混合试验体积45491.063858mm³不作为验收模型。

证据migration/rim-bridges-acceptance.json替代rim-bridges-progress.json当前pending判断，原失败事实保留并双向指明替代。能力目录0113/0114构造/重开记sample_verified，仅0114另有宽度更新证据；工作流和工程检查保持pending。当前标准V5 PID30484打开已保存runs/rim-bridges-20261206/verified/Bridges14.CATPart，服务未启动。下一步按本运行轴系XOZ裁剪及镜像，再接入连续流程；Q04/Q05、拓扑稳定性与DS仍未关闭。

Diff审计：保留原桥接操作边界，闭合点适配由原生工厂完成；_loft仅封装重开后AnyObject到官方HybridShapeLoft的接口查询，未增加业务状态或新服务协议。旧失败字符串转换已移除；样件坐标仅用于选择已有顶点，距离分离判据不是业务尺寸范围，也不宣称任意CAS适配。新增真实验收脚本tests/cad/verify_reference_rim_bridges.py。


## 轮圈关联裁剪及镜像通过（2026-12-06，当前恢复点）

新增rim_finish，复用本运行轴系Y方向的关联支撑面，先核对其与XOZ重合，再保留轴系负Y侧。原件SplitSide=1，但本次SymmetryPlane法向与原轴系面相反，故选0；没有硬复制原BRep或固定坐标平面。裁剪后重心在负Y侧，再用同面镜像。14mm变体整件体积96823.429053mm³，改13mm后95827.932950mm³，两份保存重开一致。当前标准V5 PID30484显示已保存runs/rim-finish-20261206/Rim14.CATPart。服务未启动。

首次采用绝对1e-5mm³求和阈值失败，改1e-8相对阈值后13mm变体仍失败，记录未删除。分别读回左右半体积几乎相等，但整体与两半之和差14mm为0.00034、13mm为-0.00642mm³。联网核对CATIA Exact Measurement说明，其面积/体积计算有相对容差（文档描述1%），不能要求浮点严格可加。本技术验证固定更严格的1ppm体积求和差，另独立检查两半体积绝对差1e-5mm³、对称重心1e-5mm，保留残差字段；不是DS间隙/截面/拔模条件，也不以此证明无所有几何缺陷。来源https://catia-v5-help.anarkia333data.center/online/cfyugmeasure_C2/cfyugmeasureunderstanding.htm。

证据migration/rim-finish-acceptance.json绑定创建、两次数值断言诊断和最终两变体读回。能力0115三项技术轴记sample_verified，工作流/工程检查pending。下一步把Rib→端面边界→关联Loft→裁剪镜像接入reference_rim_guides登记流程，执行一次从六输入的连续验收，不能把目前分段文件验证宣称完整连续骨架已通过。完整骨架组合、上游拓扑稳定性、Q04/Q05及DS仍未完成。

Diff审计：新增CAD内部基础步骤和实测脚本，不改变服务协议/状态归属；使用轴系关联支撑而非新增固定面。未改原源件；数值判据修订有独立半体积/重心与官方说明依据，失败事实原样保留。


## 十六步登记与保存状态待恢复（2026-12-06，当前恢复点）

统一CAD执行端已接入reference_rim、rim_end_sections、reference_rim_bridges、rim_finish，流程追加四步。空参数强制校验，继续复用Part快照/打开/保存/关闭边界，不新增服务协议或状态。端面读回包装为end_count加详细end_sections；实体使用volume_mm3数值检查，避免bool更新标记被检查器拒绝。6点宽度变化失效section6_profile及四个下游，前十一项保留。12项工序/依赖、1项执行签名、8项服务测试通过，共21项。

实际HTTP新任务8406fa4c3de64ec0b31e6151971a9bcc，服务runs/rim-http-20261206/service，绑定标准V5 PID30484和Rim14.CATPart。任务已terminal execution_error，完成design_inputs/symmetry后reference_distance报B10_AssociativeSymmetry不存在。重开上一产物只有B00容器；受控复现显示新建特征后Document.Saved仍True，Save前后SHA256相同，磁盘没有B10。尚未证明原因是热启动模态框或其他宿主状态，不将其归因于许可。没有重复提交完整任务或覆盖原失败产物。

一次SaveAs同路径核对正在等待“文件已存在，是否覆盖”对话框，目标仅runs/rim-http-20261206/save-check/Symmetry.CATPart。当前exec session9252仍待返回，不重复调用。Computer Use读到该框以及后面的“热启动：是否恢复以前会话数据”；按刷新重选重试一次后仍两次报failed to activate captured window，已停止UI输入并请求用户先确认覆盖测试副本、再对热启动选否。标准V5仍运行；尚未关闭这些框，不能声明SaveAs成功、环境恢复或十六步通过。

服务session30939仍运行但任务已停止；connection凭据仅在runs，不提交。恢复时先收取9252结果及核对窗口，再决定新任务/代码修复；历史任务依签名只读要求处理。migration/rim-http-progress.json保存本轮证据与待返回状态。README和登记流程说明区分十六步当前接线与十二步历史通过事实。下一主线仍为十六步真实连续验收和6点宽度局部重跑，然后接完整骨架，不缩小目标为独立工序通过。

## 保存无效时停止工序（2026-12-06，当前恢复点）

受控证据 runs/rim-http-20261206/save-check/result.json 显示：内存已新增 B10，Document.Saved 仍为 True，Save 返回后 SHA256 不变，重开缺少 B10。执行端现为复制上游后新增特征的轮圈/关联基准分支增加保存前后字节指纹检查；若未变化，抛出技术错误，不返回内存测量作为成功结果。此检查仅是落盘必要条件，不替代保存重开后的几何测量，不推断 Save 失效原因。未改为 SaveAs、未添加自动重试、未改服务协议或状态归属。

新增 tests/test_cad_persistence.py 三项回归均通过：Save 无写入必须失败，实际写入保留返回契约，Save 异常原样传播且不重试；每项同时核对源件未变及关闭生命周期。Diff 审计无新增类型/helper、无被替代的遗留分支；真实十六步仍未通过。已有任务按执行签名只读，不用新代码续跑旧任务。

session9252 本轮再次轮询仍运行，原 SaveAs 对话框等待未解除；不重放 CAD 调用。下一步仍先收取该调用、核对磁盘/重开结果，恢复标准 V5 正常交互后再运行十六步验收。本轮改动不证明当前窗口已恢复或保存问题已解决。

## 十六步连续轮圈与五步局部重跑通过（2026-12-06，当前恢复点）

用户处理对话框后，原session9252正常返回：SaveAs文件哈希变化，重开B10关联对称容器存在。随后在全新副本用普通Save构造、保存及重开测量通过，见normal-save-result.json。不将这两个观察解释为热启动必然导致此前Save无效，也未以SaveAs替换生产Save。

停止旧空闲HTTP服务，以当前提交65db9e8启动新服务（session53913，runs/rim-http-recovered-20261206/service）。标准V5 PID30484，绑定原已保存Rim14。新任务371bdf9d543a4141b6364919094489dc，从六输入连续执行十六步；origin阶段按用户既有跳过人眼检查授权记录技术确认。revision21完成默认13mm轮圈，保存重开体积95827.932783mm³；同任务仅改section6_width_mm为14，revision28完成，重开体积96823.377280mm³。前十一项输出记录及确认完全一致，五个下游产物重新生成；本运行所有输出SHA256核对一致。当前标准V5打开最终14mm模型，未关闭宿主。

migration/rim-http-acceptance.json绑定31项证据及默认/改参产物；与rim-http-progress.json建立替代关系，保留旧失败事实。README当前十六步说明已同步。生产流程JSON的scope仍保留执行时的待验证描述以保持本运行签名，当前验收结论由独立证据索引记录；下一次生产修改后旧任务只读，勿隐式续跑。服务连接凭据仅在runs，不提交。

本轮只证明样件轮圈连续生成与局部重跑；全骨架同运行接通、输入拓扑稳定性、Q04/Q05及区域截面/拔模/间隙工程检查仍未完成。下一步将本证据按知识库门禁同步到实施与验收及总览，审计能力目录的工作流证据，再接通骨架下游，不扩展孤立探针。代码已实现保存无效拒绝，真实流程验证复用现有接口，无新增抽象或状态归属变化。

## 本运行轮圈到辐板贯通（2026-12-06，当前恢复点）

本轮按P3迁移reference_baffle输入边界，增加显式upstream_bindings：新链消费B10_AssociativeAxis和B00_DesignInputs/A面，关联管柱方向和原点生成XY等效基面，核对法向后偏置7.2mm。草图帧从当前轴系计算，保留样件轮廓、-3mm偏置、厚8.4mm、圆角5mm和双侧拔模。未编造业务范围。AddNewPlaneNormal接口有限查证来源：https://pycatia.readthedocs.io/en/latest/api/pycatia/hybrid_shape_interfaces/hybrid_shape_factory.html；本机标准V5实际创建/保存重开通过。草图帧在创建时推导；未声称任意原地改动上游后全部定位约束均已验证。

组合直接复用原镜像的真实面引用，移除其镜像后组合半轮圈/辐板，再整体镜像；不再从DisplayName和原轴系编号重构面引用。新轮圈为B40_Rim，显式设为MainBody。删除了旧组合中仅为BRep重建而存在的轴系搜索；旧入口保留，因为reference_baffle/reference_armature仍使用历史step2。实体拔模方向和选面半空间改读实际草图帧，不再依赖原件坐标。执行端辐板分支加入与轮圈相同的Save无字节变化拒绝，未增加重试。

独立三步及新的reference_rim_baffle十九步HTTP均通过，任务0eb0372af46e4896bfe0b1dceb905e74，运行steering-2d840d2fcca0475eb750625de584a0f6。默认revision26，体积205215.433665mm³；同任务第二侧角度10→9后revision32，体积205281.753072mm³。两份最终件保存重开读回一致，前十七项记录不变，仅solid/assembly重建；两阶段按用户授权自动技术确认。初次读取组合件时顶层Bodies.Item找不到已被Assemble收纳的辐板，改为唯一名称Body搜索后读回，不重建模型或改变构造。migration/rim-baffle-acceptance.json绑定32项证据。

回归：原辐板3项、骨架依赖3项（含新十九步）、保存契约3项通过；原检查条件均保留并用于新产物，不以数值贴近原件作为DS通过。新增tests/cad/verify_rim_baffle.py可显式复现独立三步。Diff审计新增可选绑定参数和一个登记流程，无新服务端点/helper类型；旧绑定用于仍有效的历史子流程，非失效回退。新流程包含明确十九步，不伪称辐条已迁移。

临时服务session35065已停止，CATIA标准V5 PID30484保持最终组合打开；恢复须核对实际会话。验收后仅更新模块说明文字导致代码签名变化，旧任务只读。下一步迁移reference_spoke的原轴系/工作界面下旧引导路径与组合引用，再接同运行辐条；十九步当前事实需下一轮按门禁增量同步知识库1.8.5之后。KB最近提交a54210c记录前一轮十六步，不把未同步部分误读为实现回退。总体P3/P4、插件点击、工程规则与DS未完成。

## 兼容分支清理与辐条方向阻塞（2026-12-06历史阶段；后续见文末）

用户明确旧实现只是流程测试，无须兼容，并要求清理已完成实现的兼容分支。辐板create_profile现只接收upstream_bindings，不再搜索原“基准坐标系”或接受原plane_reference/frame；assemble_and_mirror绑定参数改为必填，删除原“轮圈”名称回退。已通过的新十九步路径的构造行为不变。插件面板默认入口同步为reference_rim_baffle。

reference_baffle/reference_spoke/reference_armature三个旧阶段件流程撤下clients/workflows.json，原字节移至archive/steering_workflows，迁移哈希清单为migration/retired-stage-workflows.json。旧契约测试明确从归档数据读取，只保护历史依赖语义，不能充当可执行CAD入口；新的注册表测试防止旧流程重新暴露。CAD辐板验证脚本改用当前十九步定义；旧架构目录README全文先归档再重写为三条当前入口。未删除历史验收或原件。未完成的辐条其余函数仍有待迁移原引用，但没有登记为新链可用入口。

辐条本轮仅推进中间定位段。_sketch_support集中核对显式平面/轴系并推导草图帧；中间段构造、切除及拔模不再走旧轴系BRep回退。两次有限真实尝试均在SetAbsoluteAxisData方向核对被拒绝，未创建中间段实体：实际纵轴与预期相反，横轴也有约2.7e-5偏差。第二次零偏移反向面尝试没有消除问题，已删除该无效候选分支，失败工作件/报告保留。没有放宽cad_frame检查或反向改业务尺寸。migration/generated-spoke-progress.json绑定两次证据，不能记为创建通过。

下一有依据路径是复用已在轮圈截面验证的CATISketchPositioning（AiCadSectionOffset.cpp现有SetSupportMode/References、SetOriginMode/References和方向设置），为新辐条提供原生定位草图；不再重复滑动草图SetAbsoluteAxisData试验，不回退原件BRep。源A面选边、其余两个定位体和桥接仍待接入，原包络/工程检查未关闭。当前临时服务未运行，已保存并关闭两个失败工作副本，CATIA恢复显示此前十九步10°/9°成功组合，未重新建模。

本轮10项回归通过（历史/当前依赖4、历史辐板规则3、保存契约3）；三份归档JSON逐字节哈希一致，diff检查通过。守门审计：新增一个私有草图支撑解析边界复用既有值读取函数，无新状态owner/服务协议；已完成的辐板兼容分支和无效翻面分支删除。旧函数尚未转换部分属于明确未完成工作，不作为隐式fallback使用。总体目标不变，下一轮继续主线的原生定位支持。


## 二十二步样件骨架与知识库同步（2026-12-06；环境消费后续见文末）

原生定位已解决滑动草图方向问题；三个定位段、两组曲面桥接及组合均改为消费本运行生成的轴系/截面/轮圈/辐板。旧面编号通过当前输入几何身份核对后绑定实际边；无旧阶段成品或固定草图坐标兜底。细分证据见generated-middle-spoke、generated-side-locators、generated-bridges三个acceptance索引。早期方向失败和旧阶段件证据保留，但不再是当前阻塞或可运行入口。

当前登记reference_generated_armature共22步。HTTP任务7d4b5b9ab41d46ef9618dc5d5f41ceb3，运行steering-4d05ba8419914dffb781f4e893cb87b8，默认revision31、张力0.9后revision37完成。前20步文件/哈希不变，仅桥接及组合重跑；两份最终件重开体积278836.167982/278703.459301mm³。migration/generated-armature-http-acceptance.json绑定41项证据；代码e95c30a。服务展示阶段一次确认409经同请求/同revision重交处理，没有重放建模。

知识库提交19328b8已更新实施步骤1.8.6、两个总览及结构审计；开发方案已有用户改动未纳入。知识库lint的24个问题来自限定扫描范围及既有历史路径，不扩展全库修复。能力目录本次按工程语义补截面、定位和桥接的实际消费证据；没有统一把参数维度或DS置为通过，Pocket/提取等原生形式差异仍需单独审计。

恢复时核对实际进程，勿根据历史PID重启。当前标准V5保持更新后的骨架打开；临时服务曾由session76451启动，连接仅在runs/generated-armature-http-20261206/service/connection.json，禁止打印凭据。修改代码/固定JSON后旧任务只读，不直接续跑。下一步按知识树缺口补开关/底罩等环境消费者及工程测量，另验插件按钮实际点击；Q04/Q05、上游拓扑变化、平台附件、CAE/发泡和正式环境仍未关闭。总体目标未完成，临时进度不能清空。


## 开关包络实际消费与完整Body测量修复（2026-12-06，当前恢复点）

按知识树K00/K50/K80用途，先将提供的开关显式面绑定为环境输入，再增加最终骨架距离消费者，没有孤立创建3/6.2mm偏置。测量发现原clearance默认引用最后特征，镜像仅半体导致95.333522mm假间隙；改为完整MainBody后0mm、最近点一致。来源文件哈希均未变，旧测量保留并明确被whole-body-result.json替代。零距离只能说明接触/相交，未实现穿透深度、环境驱动布局或业务限值判断。

reference_generated_armature现为23步。新HTTP任务e6e3dad359e84219b2705a93f404196c、运行steering-d3ab614954ea4f86b71124f436ce5696、revision32完成；最后JSON距离报告可追踪输入绑定，服务改为展示最近CATPart，最终骨架重开体积278836.167982mm³。索引migration/switch-environment-consumption.json记录证据；DS仍not_evaluated。能力0014仅更新workflow_consumption，不将布局决策或工程检查记为通过。23步改参重跑尚未实测，仅依赖测试证明应重跑桥接/组合/距离三步；22步历史实测不扩大范围。

前一服务session76451已停止；本次临时服务session8015启动，恢复前核对实际存活，连接在runs/armature-envelope-http-20261206/service/connection.json，禁止打印凭据。能力目录修改后旧任务只读。KB仍记录22步版本，需要后续门禁同步本次环境消费与距离修复，不能把旧条目误认当前构造回退。下一步处理环境辅助面的完整面域和消费者、区域工程测量或插件按钮验收，业务未定义值不得编造。

## 已迁移检查协议的兼容分支清理（2026-12-06）

按用户无需兼容旧实现的决定，四条当前流程及测试夹具的53条旧单项check统一为checks列表，补齐稳定ID、版本和实际量纲；原阈值与来源不变。删除rules_for中的legacy转换及流程展开/描述中的旧字段转发；旧格式在展开或校验阶段明确拒绝。state.check仍是失败报告，不是旧规则接口；OpenAI兼容模型协议和拒绝旧面编号的校验也不是旧执行回退，因此保留。归档流程及runs历史证据原样保留。

本次不新增类型、服务接口或状态owner。158项非CAD回归通过（故障注入测试预期打印异常）；检查规则迁移后尚未重新实跑CATIA，不将迁移前23步实测冒充新签名验收。代码签名已变化，已有任务只读。后续每步迁移均同步删除失效入口、fallback及其专属测试，避免新旧路径并存。

知识库提交a7d49a0已同步实施步骤1.8.7、两个总览及结构审计，覆盖23步默认流程、完整Body距离修复及checks迁移后尚未CAD实跑的边界。用户已有部署附件/澄清/开发方案改动未纳入提交。局部lint仍有24项既有/范围外问题，未扩大修复；下一主线仍是辅助面完整面域与消费者、工程测量和插件实际按钮验收。

## 辐板厚度派生关系与待返回调用（2026-12-06）

用户指出7.2与8.4分开固定不符合设计意图。当前十九步与23步登记定义新增baffle_thickness_mm，样件底部预留3mm来自7.2−8.4/2，不新增业务范围；profile创建厚度/底部预留原生长度参数，公式驱动中性面Offset，solid以同一参数公式驱动对称Pad半厚。删除独立plane_offset_mm入口并拒绝旧字段，solid拒绝与上游厚度不一致。厚度改变保留前16步，失效辐板及后续所有消费者，159项离线回归通过。

标准V5 PID28940默认8.4mm完成三步构造、保存重开，偏置7.2、半厚4.2，组合体积205215.433665mm³，索引migration/baffle-derived-thickness.json。随后9mm技术扰动运行tests/cad/verify_rim_baffle.py，输出runs/baffle-derived-thickness9-20261206；session83550仍运行，已生成profile/solid/assembly文件但没有result.json，不据文件存在宣称成功。CATIA窗口最小化，Computer Use恢复时检测用户输入又返回最小化，已请求用户保持展开并提供提示文字。不可重放、不可重启；下一步先收取同一session或读当前提示。默认组合仍保留，不关闭未保存文件。完整23步新签名及原地改厚更新尚未实测。

插件实际点击支线：右上齿轮经实际点击打开的是CATIA欢迎浮窗，非AI CAD。当前AiCad DLL加载、三项注册日志、CATRsc及方向盘BMP均存在；按钮图标未显示仍待定位，不能记为命令执行通过。官方镜像一次读取连接失败，不重复打包。服务旧任务依执行签名只读。


上述session83550已返回失败：同源文件标识冲突使Open返回其他已开文档，身份检查正确拒绝；原result.json保留，记录9mm轮廓/实体已重开通过（7.5mm偏置、4.5mm半厚）。仅关闭已保存的默认测试组合后，用9mm实体继续组合，assembly-continuation.json记录重开体积213097.651190mm³，通过。另从默认实体副本直接修改原生厚度8.4→9，Update及Save重开通过，草图沿法向移0.3mm、偏置7.5、半厚4.5，native-update.json保留证据。该补充替代上段调用待返回状态，不删除失败事实；索引已更新11项证据。验证脚本产物改唯一文件名，避免同名验证产物干扰；不改生产唯一产物机制。

当前V5保留9mm组合供查看。本次未新增类型/helper或服务协议，新增厚度参数和两条CATIA原生公式；旧独立plane_offset_mm分支删除。完整23步厚度恢复、辐条消费者及DS尚未验证，不能扩大三步/原生更新证据。知识库1.8.7仍为上轮环境消费，后续需按门禁同步此用户指定派生关系修复。


## 插件空白工具栏的配置修复（2026-12-06）

UI实测视图→工具栏中AI CAD已勾选，隐藏后右侧空白段消失，确认不是未登记；齿轮仍为CATIA欢迎按钮。源码和已加载运行目录CATRsc、CATNls及方向盘22×22BMP均存在。有限联网查到IBM HE01485要求CATGraphicPath含icons目录（非normal）；configure.py原来仅加graphic，现补graphic/icons并保留全部宿主原路径。当前进程环境未重载，图标实际可见与按钮执行仍未验收，不重复编译或打包。下一次标准V5受控重启生成新CATEnv验证路径修复，并指向新服务connection；旧启动器仍指向历史rim-baffle服务，不可直接提交。


## 实际插件点击及23步改厚贯通（2026-12-06，当前恢复点）

保存旧会话10份文档并记录session-before.json，其中原未落盘Product1另存preserved-Product1.CATProduct。正常退出PID28940，复用DLL、复制标准设置到新的独立CATEnv，补graphic/icons并指向新服务。标准V5现PID5104（恢复时重新核对），启动session39749；旧service8015已停止，新service87207运行。方向盘图标可见，Computer Use实际点击后日志callback/panel_started，面板连接服务成功。四项插件开发链路已闭合，替代旧图标/按钮未验收判断；没有重新编译打包。

面板实际提交任务f7c94fa1106e4a7cb8f5e7653d7a22b8，运行steering-40ee6a84f39644678c3a2378ce4b50f0，默认23步revision32完成；同面板提交单参baffle_thickness_mm=9，revision45完成。前16步产物记录完全相同，7步下游改建，两次最终件均关闭重开：278836.167982/286357.066211mm³；后者厚度9、中性面7.5。包络距离仍0mm，DS未评估。监视session39751/46167均正常结束；客户端自动技术确认按用户既有授权绑定每次报告。索引migration/plugin-flow-acceptance.json保存全部证据哈希，不含连接凭据。

当前保持9mm完整骨架和面板打开，原绑定Assembly9Recovered也保持打开。此结果替代上一轮“完整23步改厚未实测”，不扩大为任意CAS/DS。下一步同步知识库1.8.7之后及能力0052的派生关系证据，再按知识树补完整辅助面域消费者和区域测量，避免回头重复已通过主线。不要清空临时进度：总体P3/P4、完整SOR、发泡及正式部署仍未完成。


## 用户休息前暂停点（2026-12-06）

用户明确要求保存进度并休息，本轮停止继续开发。当前代码提交993a57c，能力0052/0053/0118已补厚度关联、保存重开及23步同任务重跑证据；Q06工程范围仍开放。11项厚度证据与69项插件流程证据哈希核对通过，能力目录4项测试通过。

暂停前通过标准CATIA V5连接核对7份打开文档，6份CATPart均已保存且磁盘存在；启动时未落盘的Product1另存为runs/plugin-icon-20261206/pause-Product1.CATProduct。pause-checkpoint.json记录7份文件及哈希。最终9mm模型SHA256仍为e3abc3945331735b88ebaff33c63f69a4d72fc2a148363a86d8add5fbd2c0eb5，无进行中的建模调用；保留CATIA窗口。未提交用户的.vs目录。

恢复后先核对标准V5和服务实际状态，不根据历史PID/会话号重放任务。任务f7c94fa1106e4a7cb8f5e7653d7a22b8、revision45已完成；能力目录更新导致签名变化，旧任务仅作证据，不继续修改。下一步先按知识库门禁增量同步厚度公式及插件实测（当前知识库仍止于1.8.7），再核对辅助面的完整面域、消费者和构建依赖。尚未开始新的辅助面构造，不需要重复插件验收或23步测试。总体目标未完成，恢复后继续P3/P4。


## 辅助面接入前依赖核对（2026-12-07）

知识库提交c149c2d已同步1.8.8及总览，80项厚度/插件证据哈希一致。当前无CATIA进程，不沿用旧宿主或服务会话。下一主线0145–0148的审计存migration/auxiliary-region-audit.json：既有轮圈多重提取仅验证边线，平面Offset不能代表复杂A面；历史实际面域记录只有reference与area_mm2，不能独立形成当前输入的唯一面选择器。先提取并匹配完整面域的几何描述，再建关联提取、特殊偏置及明确消费者；不照抄失效BRep、不靠删面获得成功，不新建孤立探针。当前未创建辅助面，四项能力仍pending。


## 完整辅助面域匹配通过（2026-12-07）

复用已验证独立CATEnv启动标准V5，连接标题核对为CATIA V5；不提交旧服务任务。只读唯一副本分别提取原step4两面域的面积与重心，并在已验证运行的B00_DesignInputs/A面706个面上匹配。底罩176面、桥接34面全部一对一唯一对应，面积误差阈值0.001mm²、重心距离0.001mm；阈值是样件身份匹配容差，不是DS规则。原件哈希未改变，两份读取副本已关闭。证据索引migration/auxiliary-region-binding.json。

此前审计指出缺少几何描述的阻碍已由reference-descriptors.json及binding-result.json补足；旧面积/BRep记录仍保留。下一步使用当前面引用重建关联提取，核对完整面成员及原传播语义，再接特殊偏置与消费者。没有创建提取/偏置，没有提升0145–0148创建或工程验收状态。标准V5启动会话25041仅作历史线索，恢复前核对实际进程。


## 关联辅助面提取通过（2026-12-07）

在本运行隔离A面副本上，按匹配引用创建底罩单起始面切向传播及桥接34引用无传播MultiExtract，得到176/34面；保存重开面积48928.02987189095/5554.13878115458mm²一致。使用原件读回的传播、阈值及活动标志，未复制成品辅助面。证据migration/auxiliary-extraction.json；工作件已保存关闭。底罩起始面采用匹配区域第一面，其传播结果完整覆盖目标区域；不声称原起始拓扑编号相同。

纠正本轮面积单位：原生SPA Area为m²，reference-descriptors/binding-result最初误标mm²，现乘1e6并更新索引哈希。210项源到当前A面匹配已在0.001mm²/0.001mm容差重新核对通过。提取结果面成员检查当时使用0.001m²面积容差和0.001mm重心容差，extraction-result明确保留这个较宽检查口径；不能冒充严格面积逐面验收。下一步生产化时统一单位并收紧成员验证，再接偏置/消费者；当前尚未登记生产流程，工程状态不提升。


## 用户纠偏：辅助面用途优先于参考件选面迁移（2026-12-07，当前执行决定）

本节替代前两节将完整面域匹配及偏置接入视作必经主线前置的安排，实验事实保留。主体链已贯通；0145–0148是辅助校核面工序，尚无证据证明它们是主体生成前置。底罩176是单起始面切向传播后的结果面数，不是生产选择输入数。桥接原件选择34面且不传播，但生产区域语义尚未明确。

下一步先查两个偏置面的真实引用消费者，再确定底罩起始面和桥接区域边界/构造引用规则。有生成消费者才前置；仅校核则置于主体之后。参考件面积/重心匹配只用于一次性反向核对规则，不能成为每次建模对原件的依赖。不得将已匹配数量或提取成功视作选区规则已实现。migration/auxiliary-region-audit.json、auxiliary-region-binding.json、auxiliary-extraction.json已明确实验角色，保留被替代安排及原证据。生产流程未接入这些实验，本轮不继续偏置或扩展匹配算法。


## 辅助偏置面真实消费者核对（2026-12-07）

通过标准V5原生父级和子级窗口分别查看step4副本两项偏置，并执行显示父级和子级；底罩仅显示提取面父级，桥接滚动到右端亦未显示子节点。记录migration/auxiliary-consumer-review.json；图像观察保留在本聊天工具输出，不能冒充CAA全图导出。副本已关闭，未保存几何修改。该证据仅支持当前step4未见下游生成消费者，不排除外部文档或后续发泡用途。

知识树原文S81=Yes/U81=DS30001，S83=No但U83列DS30014/30001/30012且V83明确1.2+2+3；本轮已核对工作簿哈希仍d7462f683b0fcb1b48f4a542845619c8a413d1b10a65fb35511da81b6d232ce2。当前安排为主体之后的独立厚度约束/校核分支，不阻塞主体；仍须定义当前输入上的起始面/边界规则及检查比较对象，不能将偏置参数读回当DS验收。后续发泡消费者尚未证实。


## 多重提取原子边界抽出（2026-12-07）

新增steering_wheel/multi_extract.py，将rim_guides原提取实现移入create；轮圈调用共用实现，旧私有_extract已删除。原子操作仅消费调用方绑定的当前文档引用和已校验设置，保持原传播/阈值/约束表更新行为，新增空引用在修改前拒绝。未新增服务端点、状态owner、工作流或参考件匹配入口。底罩输入仍是一个起始面及切向传播，不能把结果面数当输入数。

3项原子契约测试和5项轮圈回归通过：位置1必须显式登记、约束表缺项拒绝、空选区无副作用；能力目录只增加实现和测试位置，不提升辅助工序验收。原实验面域选择不迁入生产。后续继续明确当前输入的选区绑定与校核消费者；新模块本轮未重新CAD实跑，既有真实提取证据仅支持被迁移的方法，不声称新签名流程已验收。


## 参考件偏置异常面语义确认（2026-12-07）

本机CATIGSMUseOffset.h明确SuppressMode=true会自动识别并移除异常面，false则遇到未登记异常面失败，已登记TrickyFaces仍用于移除处理。COM只读实测两项参考偏置均false，GetTrickyFace(1)均返回真实引用，故原件并非未经特殊面处理的完整常规偏置。记录migration/auxiliary-offset-semantics.json及offset-modes.json；原件/副本未保存修改。

这补充此前“不删面”边界：禁止为了获得成功而擅自删除，不应误解为参考件没有明确的异常面处理。当前未核对完整名单和结果缺失区域，不自动启用SuppressMode，不照抄旧BRep，也不据此宣称最终厚度检查通过。下一步核对已声明异常面的完整语义及区域影响，再决定显式异常处理策略；仍不把参考件几何匹配引入每次生产建模。


## 显式异常面偏置原子接口（2026-12-07）

新增surface_offset.create，消费当前引用、正偏置值、明确法向反转和显式异常面列表；强制SuppressMode=false，在UpdateObject前登记异常面，失败不重试、不自动删面。调用方仍负责选区语义及异常面工程依据，不保存文档或声明DS。能力目录仅登记实现/测试，不升级0146/0148验收。3项单元测试通过，真实CAD构造/改参/重开及业务流程消费未验证。

参考件顺序GetTrickyFace读取底罩50项、桥接11项，后续51/12均返回HRESULT -2147418113；保留原始错误，不能直接将错误解释为原生列表计数或已确认越界。此为有限只读枚举，未重试失败调用。异常面绑定和结果区域影响仍待核对，后续优先用原生命令中的列表或CAA列表大小确认，避免猜测接口边界。完整记录tricky-face-list.json及migration/auxiliary-offset-semantics.json。当前生产流程不新增参考件匹配或自动异常面选择。


## 偏置原子真实验证：默认通过、改参未通过（2026-12-07）

基于参考件副本支撑及显式异常面引用重新创建3/6.2mm偏置，未复制偏置成品。第三次有界试验完成两项默认构造、Save关闭重开，面积45572.89402575897/4540.2595149167155mm²保持一致。第一试验底罩与参考面积差−0.10044346442mm²，未通过0.01mm²技术对照；第二试验底罩3→3.1mm的UpdateObject失败（内层E_FAIL），两条失败记录保留，不放宽阈值或自动新增删面。索引migration/auxiliary-offset-validation.json明确分开三类结论，不能只看default-result通过。

针对错误已有限查阅曲面偏置帮助，资料提示局部曲率、正则化及异常面列表在新建时可能变化；这些只是诊断方向，尚未证明本件失败原因。后续需核对原件偏置类型/正则化及显式异常区域，不盲目重复距离扰动。本验证使用原件支撑，生产选区语义/实际校核消费仍未完成；全目标保持未完成。副本均已关闭，原件未保存修改。


## 偏置改参原件对照与桥接闭环（2026-12-07）

原step4副本同样的底罩3→3.1mm更新也失败，恢复3mm成功；因此此前新建偏置失败不能归因于新接口遗漏设置。原桥接6.2→6.3mm更新成功（4523.547449074042mm²），恢复成功。随后新建桥接偏置6.2→6.3mm成功并保存重开，面积4523.430659670096mm²保持一致。原件面积差仍存在，未放宽参考对照阈值；未扩大为任意偏置范围可更新。

证据original-parameter-control.json、bridge-update-result.json及产物哈希追加到migration/auxiliary-offset-validation.json；旧parameter_update=false保留原失败阶段，当前分对象结论见parameter_update_detail。本轮两次有目的对照，不自动新增异常面，不改变业务规则；副本已关闭。后续需要生产选区契约和厚度校核比较对象，不能继续把完整原件异常名单当业务输入；默认构造/桥接改参原子能力已有证据，底罩改厚失败留给明确异常区域处置。

## 偏置历史实现与接口差异核对（2026-12-07）

详见 migration/auxiliary-offset-equivalence-review.md。本次直接查阅用户指定 handleBase 实现及导出 JSON：历史模板恢复逻辑存在，但该特征模板导出失败、replay_verified=false，不能视为已验证解法。SDK 明确 AddNewOffset 的 iPrecision 已无效，排除盲调精度。CAA 可读偏置类型、偏差、正则化及整数抑制模式，下一项是原件与重建件的同支撑只读设置对照；尚未实现或运行该对照，不宣称根因已确定。用户确认暂无生产选区/校核对象资料；此业务缺项不阻止偏置原子等效性调查。原面积残差及失败证据保留，不修改验收阈值。本轮未改 CAD 产物、生产代码或能力完成状态。

## 曲面偏置原生设置读取已构建（2026-12-07）

复用既有宿主内只读命令，新增surface_offset记录（类型、原生偏差值、正则化、整数抑制模式、方向、带单位参数文本及CAA异常面列表计数）。不调用Update、不改几何、不新增独立进程，不改变草图构造命令；原offset_count仍只统计草图偏置，曲面使用独立summary计数。Python解析器校验独立计数，14项报告/宿主调用回归通过。

构建目录runs/surface-offset-settings-20261207/build；最初LNK2019来自CATLISTV机械特征列表缺少CATMecModLiveUseItf链接及直接prerequisite，依据本机导出头补齐，最终build.cmd退出0，AiCadNativeRead.dll已生成。此为构建通过，不代表宿主读取已通过。当前标准V5仍使用旧运行目录，尚未加载新版DLL；下一步保存/确认会话文档后，复用标准CATEnv设置启动新运行目录，仅调用读取命令，对比default-4d0e9bede88948028ebdcf48da09296a.CATPart中原件与VerifiedOffset1/2。不得启动AiCadSketchInspect独立程序，不沿用旧服务凭据提交任务，不因原生读取空列表误报已核对。原件几何残差未解决，能力状态不提升。

## 偏置原件与重建件的原生设置差异已读回（2026-12-07）

标准V5新宿主中读取同一default样件，5项曲面偏置均被枚举。原底罩/桥接offset_type=0、deviation_native=0.0001；VerifiedOffset1/2为-1、0。双方距离、方向、整数抑制模式0及异常面数50/11相同。SDK枚举定义0为Constant，未定义-1；不将-1解释成某种有效平滑模式。证据migration/auxiliary-offset-native-settings.json记录报告、DLL、构建日志及样件哈希；读取后关闭样件，未保存修改。

第一次读取因GetRegularizationType返回E_FAIL中止；修正为保留HRESULT和null，不默认填0。第二次两组均E_FAIL，其他值完整，报告及14项回归通过。构建/宿主命令执行已通过，但几何等效仍未通过。下一步限定同支撑同距离对照：显式设置Constant，必要时再分别设置已读回偏差，读回设置并更新测量；不可一次混改后宣称单一根因，也不把复制原件当生产实现。生产选区/DS规则缺项仍独立保留。

## 偏置Constant/偏差单项对照（2026-12-07）

新增宿主内AI CAD set surface offset受限命令及native_bridge.set_surface_offset：唯一名称匹配后只修改Constant类型或原生偏差，不更新、不保存、不重试；设置后读回，更新与测量由调用方负责。15项接口/报告测试通过，CAA构建及标准V5实际执行通过。未把该实验自动接入生产surface_offset.create。

在default样件副本上，底罩面积45572.89402575897→Constant后45572.916622057906；桥接4540.2595149167155→4540.259736163623。随后分别设置deviation_native=0.0001，两者面积不再变化。保存重开读回一致。结论是类型差异确实影响结果，但不足以消除原件残差；偏差设置在本次Constant试验中未改变面积。不能宣称几何等效或DS通过。证据migration/auxiliary-offset-configuration-control.json，原始输入未改，试验副本已保存关闭，标准V5仍打开。

下一步只针对剩余差异核对当前算法更新与原特征历史版本，以及实际结果面域；不重试距离、不调检查阈值。此前native-settings索引中的可变build日志/DLL被本次构建覆盖，已明确标记原哈希仅为历史记录、不可复验，原读回报告与源Part仍完整；本次将构建证据冻结到controlled-build-evidence，后续禁止覆盖该证据目录。

## 偏置剩余差异的结果面诊断（2026-12-07）

原件同值Constant设置并UpdateObject后，底罩面积仍45572.99446922339mm²、桥接4540.3563042987225mm²；文件哈希不变，不能将本次调用当作强制重算或已排除历史算法。重建Constant结果分别45572.916622057906/4540.259736163623mm²。双方结果面数分别126/126与22/22。

一次性逐面重心最近邻诊断得到两组唯一对应，最大重心差0.0008174872811604611/0.0022124401997952454mm，最大单面面积差0.02624917783481351/0.05173822511767412mm²。支持局部几何差异方向，不证明曲面等效，也不建立新的工程容差。原参考选区不变，不将匹配引入生产。证据migration/auxiliary-offset-result-face-review.json。前两次面数查询使用错误Topology.Face类型而失败，未改几何；按已有生产代码改为Topology.CGMFace后通过，失败报告保留。

本轮有限对照已完成，未新增算法探针或重复构建。下一步需查明确的特征算法版本/更新接口资料，或用既有原生构造边界比较创建时明确Constant与事后设置的区别；未经证据不把剩余残差归因于版本。主目标、0145–0148生产选区及工程检查仍未完成。

## 偏置首次更新顺序对照与算法版本边界（2026-12-07）

在参考支撑副本新建PreupdateOffset1/2，显式登记50/11异常面，首次UpdateObject前经CAA设置Constant及deviation_native=0.0001。结果45572.916622057906/4540.259736163623mm²，与事后改设置的试验相同，保存重开一致。原输入未改，副本已保存关闭。证据migration/auxiliary-offset-first-update-control.json。当前样件范围内，首次更新前后设置顺序不能解释剩余残差。

在线CAA技术文章Integrating a New Geometrical Feature in the Update Mechanism确认几何算法由特征保存的软件配置选择；本机CATMmrAlgoConfigServices.h进一步明确首次Build后保存配置，StoreConfiguration不能用于替换已有配置，服务应在自定义特征的Build内使用。没有读到本件的实际算法版本，不将机制当根因，也不擅自修改原件版本或调用StoreConfiguration伪装普通参数。完整资料链接在上述索引。此次没有修改生产原子、扩大匹配、调整阈值或重新打包。

本轮有界排查已确认原生类型差异、排除当前样件的偏差值与设置顺序影响，并量化剩余局部残差；尚不能宣称与原件等效。后续需以官方支持的特征升级/版本读取或明确工程几何判据验证，而非继续随机改参。0145–0148生产选区和检查对象暂无资料，不能将样件对照闭环直接提升为工序完成。可继续其他不依赖该业务缺项的主线能力。

## Constant类型接入曲面偏置原子（2026-12-07）

surface_offset.create现在要求执行器提供native_run_dir，在已保存绑定文档中通过既有宿主CAA命令显式设置并读回Constant后才UpdateObject。没有保留COM默认-1类型的兼容分支；原生失败不重试、不继续更新，未完成特征由执行器处理。异常面仍仅接受显式引用，SuppressMode=false。未引入无效果的固定偏差参数或模板依赖。

19项原子/原生桥/报告测试通过。实际调用更新后的原子构造AtomicOffset1/2，面积45572.916622057906/4540.259736163623mm²，保存重开一致，类型读回记录保存在atomic-reopened。证据migration/auxiliary-offset-atom-constant.json。原件残差仍未解决，未将0145–0148或DS检查提升为完成，生产选区仍缺业务规则。本轮修复落实已证实的原生类型差异；后续推进其他确定能力时保留该等效性待完成项。

## 组合能力目录的过时缺口更正（2026-12-07）

重新读取23步default-state/default-readback及当前构造源码，并在标准V5打开哈希1171fc6a…6e8ea8对应保存件，核对主Body中Assemble.辐板、Assemble.辐条和最终Mirror均存在且UpToDate。只是只读检查，未重建或保存历史任务。记录migration/generated-assembly-catalog-review.json保留9项修改前后及证据哈希。

capabilities.json中“原阶段轮圈资产/辐板辐条未闭环”描述已更正，0133补实际创建镜像的reference_baffle.assemble_and_mirror入口。验收轴状态全部保持不变，4项目录契约测试通过。顶层Bodies不枚举被布尔吸收Body内的五个Assemble，不能用这次检查宣布其逐项原生验证完成。

确认一个仍需处理的工序差异：0116要求Assemble.轮圈，当前流程直接以生成的B40_Rim作为主Body，没有具名轮圈组合；已明确保留该缺口，不把轮圈生成完成等同该原子形式已完成。下一步优先核对知识树0116与后续组合的语义，确定是否须建立独立骨架主Body接收轮圈，以及对既有输入路径和镜像位置的影响，之后实施；不补空操作凑步骤数。

## 知识树0116轮圈原生组合补齐（2026-12-07）

直接核对新版知识树骨架建模知识树第67行及步骤来源第89行：Assemble.轮圈属于方向盘骨架.Renamed，输入为轮圈实体。reference_baffle.assemble_and_mirror现移除输入轮圈的阶段镜像，在独立方向盘骨架.Renamed Body内依次创建Assemble.轮圈、Assemble.辐板，再沿原镜像面整体镜像；禁止已有骨架Body重复执行。不改变尺寸/支撑，不添加空组合占位。下游继续使用MainBody，无旧B40主Body兼容分支。

以已验证本运行的baffle_solid为输入，在新目录连续执行baffle_assembly、spoke_locators、spoke_bridges、spoke_assembly，四工序通过。最终保存重开体积278836.1679819172mm³，与既有23步默认链相同，骨架主Body含轮圈、辐板、辐条Assemble及Mirror。8项流程回归、4项目录测试通过。证据migration/rim-native-assembly-acceptance.json；未续跑旧服务任务，未声称完整新签名HTTP/插件验收。工作件已保存关闭。

0116 creation/save_reopen/workflow_consumption按上述四工序样件范围登记sample_verified；parameter_update/engineering_check继续pending。后续应补新签名服务消费及轮圈改参传播，其他缺项仍按能力目录推进。源码变化使旧运行只读，恢复不得接着旧task提交。

## 独立骨架组合的23步HTTP及厚度重跑通过（2026-12-07）

新建服务任务97c71c49cb704096b7e6ba8cd3dfb560，运行steering-c1ac447201d549729308b3430320f820；使用当前登记reference_generated_armature，由CLI共用TaskClient经HTTP提交并按既有授权自动技术确认，没有直接修改runtime状态或续跑旧任务。默认23步revision32完成，保存重开后独立骨架Body及Assemble.轮圈存在。

同任务厚度8.4→9mm后revision45完成；前16步文件/哈希全部保留，后7步重新生成，23项当前输出哈希逐一核验。最终重开体积286357.0662105218mm³；开关距离0mm，报告first_object为方向盘骨架.Renamed/whole_body，未退化为只测被吸收轮圈。证据migration/rim-assembly-http-acceptance.json。模型保持标准V5打开，绑定ClientBinding.CATPart也保留。当前服务会话77873仅是恢复线索，后续必须重新核对实际进程/连接；源码变更后不可沿用旧任务。

本结果补足上一节新结构完整HTTP服务消费，不代表本轮重新点击CAA按钮，不代表轮圈自身参数改变的传播测试或DS验收。总目标仍未完成：偏置残差及生产选区、知识树其他原生形式、工程判据、正式环境和发泡部分仍需继续。知识库当前入口尚需同步本轮以来的受控结论，避免只依赖代码进度记录。

## 辐条原生Pocket接口核对（2026-12-07）

当前主线是知识树0067/0072/0079的原生Pocket切除，不能因用户提供历史操作参考而回到辅助偏置调查。本轮只读核对，没有修改CAD或生产流程。

用户指定handleBase目录的_handlers.py具有Remove布尔工具Body校验、Split显式保留侧、GSMIntersect曲面/曲线求交，以及MultiExtract的传播/阈值/支撑引用重绑定。这些分别帮助工具体依赖、保留侧语义、边界构造和可编辑选面；GSMIntersect不能混同当前实体Intersect。create_pad也支持AddNewPocketFromRef和inner_side，但仍调用ReverseInnerSide；目录中按文件名未找到独立Pocket步骤JSON，不将通用分支视为成功回放证据。

本机D:/catia/PartInterfaces/PublicInterfaces/CATIPrism.h明确ModifyInnerSide只定义开放轮廓的闭合侧；ModifyOuterShape标为nodoc、Do not use、Not yet implemented。CATIPocket只继承CATIPrism，无额外侧向方法。CATIAPrism.idl同样限定ReverseInnerSide为开放轮廓；CATIAPrismExt仅提供GetProfileElement。不能以这些接口证明闭合轮廓外侧切除已可控，也不调用被SDK明确禁止的ModifyOuterShape。

旧参考提取runs/step345-source-20261128-151634/locator-operation-specs.json含Pocket轮廓、方向及120mm/0mm限位，但已读轮圈Pocket记录不含闭合轮廓内外侧设置。历史step3至step4记录已说明普通Pocket保留相反区域，ReverseInnerSide无效后才采用保留域Pad+Intersect。该历史失败不得重复包装为新验证。

外部帮助https://maruf.ca/files/catiahelp/prtug_C2/prtugbt0502.htm明确界面Reverse side可在轮廓内部切除与周围切除之间选择；它证明界面语义，不证明公开API映射。下一步限定为核对原件该侧设置的实际表示及可访问方式，再决定宿主桥接能否实现；未找到可靠接口前保留等效实现标记，不以Remove/Split替换后宣称Pocket完成。辅助偏置仍按已有独立缺项维护。

## 辐条轮圈封口多重提取有限验证（2026-12-07）

Pocket的IsOuterShape读取同样被本机CATIPrism.h标记Do not use/Not yet implemented，因此本轮不引入该接口。随后按用户提供的历史MultiExtract参考，在已生成spoke_locators的独立副本验证原生封口：保留现有两张Rib面选择及切向传播，将Selection_RSur通过已有rim_end_sections._face_name转换为绑定Body的永久引用。两次AddConstraintTolerant成功，但UpdateObject返回E_FAIL；同一特征显式关闭Distance/Angular/Curvature阈值后仍更新失败。约束可添加不等于几何成立，未修改生产代码或提升能力目录状态。

错误后检索本机IDL及在线Automation说明，传播2确为切向连续；没有证据将E_FAIL归因于许可或版本。证据migration/spoke-multiextract-review.json绑定两个结果及验证脚本哈希。失败副本未保存修改并已关闭，重新打开原已验证9mm组合模型。下一次若继续此缺项，应先读取更新诊断或原件每项提取约束和支撑上下文，不重复这两种设置，不盲试业务尺寸。现有两次Extract+Join继续作为披露的等效实现；原生Pocket仍单独待完成。

## Pocket额外探索收口与停止条件（2026-12-07，用户授权2–3次）

本节替代此前“下一步继续查Pocket侧设置”的执行安排，不删除历史调查事实。按用户新授权完成两次额外探索后停止，未运行新的CAD修改，也未改变生产实现。

1. 假设外侧设置可能属于轮廓组件或创建工厂，而不在Prism：完整读取本机PartInterfaces/PublicInterfaces/CATIPrtProfile.h及CATIPrtFactory.h相关定义。Profile公开方法管理输入元素、支撑、包围盒与拓扑结果；没有公开的外侧切除setter。GetDefaultSide为nodoc读取；CreatePocket公开重载只接收草图，带尺寸方向重载为nodoc且无轮廓侧参数。未找到可据此实现原件外侧Pocket的入口。
2. 假设存在官方示例或录制宏绕开直接侧设置：检索本机CAADoc的cpp/CATScript/catvbs/vbs/h中CreatePocket、ModifyInnerSide、ReverseInnerSide、ModifyOuterShape，未命中示例；定向网络查询closed profile ReverseInnerSide及reverse side macro recorder，返回Automation说明仍只限定开放轮廓，未找到可验证宏实现。检索无结果不证明接口绝对不存在。未实际进行新的宏录制，不把网页界面说明当作录制成功证据。

网络依据：https://catiadesign.org/_doc/V5Automation/generated/interfaces/_index/CAAMethodIdx.htm 。先前已读取的界面帮助https://maruf.ca/files/catiahelp/prtug_C2/prtugbt0502.htm仍仅证明交互界面存在Reverse side，不证明自动化接口映射。

执行决定：0067/0072/0079继续保留关联边界草图+保留域Pad+实体Intersect的已披露等效实现；原生Pocket形式未完成，不提高验证状态。停止泛化网络检索、重复ReverseInnerSide试验及调用SDK明确标注Do not use的方法。只有新增受支持的具体接口及调用依据、可核验的成功宏录制/脚本，或供应商说明时，才重新评估是否开启；自动goal续跑和上下文恢复本身不是重开条件。多重提取是独立工序，不是Pocket的前置依赖，不借本次授权扩展调查。


## README入口状态统一（2026-12-07）

删除README当前导航中已被末节替代的插件点击待验收、桌面工具不可用表述，统一指向已存在的2026-12-06四项技术验收。重新核对plugin-flow-acceptance的69项证据，68项整文件一致；追加过的addin-trace.log前115字节与原索引哈希完全一致，固定到migration/plugin-click-trace-20261206.log。原日志、原索引及历史结论不修改。本轮只同步代码仓入口，不改变知识库事实或能力状态，不新增CAD运行。Pocket按上一节停止条件保持收口。


## 迁移清单当前路径校正（2026-12-07）

path-map.json中三条旧阶段流程仍指向已不存在的生产路径，现依据retired-stage-workflows.json核对三个归档文件SHA256后改为archive/steering_workflows，并标记archived_unregistered_stage_workflow；保留previous_current/previous_disposition及替代依据。全部1115条迁移记录的current目标现均存在。这里只证明清单目标可解析，不证明每个文件内容或全部迁移验收完成；历史82项测试结果未改写为本轮结果。未删历史文件、未修改服务登记或CAD行为。

## 宿主绑定契约回归补齐（2026-12-07）

核对application._execute、cad_session.bound_connector及cad_execution入口：任务开始与工序连接通过绑定连接器重新核对标准V5、唯一进程和打开文档路径。未发现需修改该路径的实现缺口。本轮在test_application_service补同一路径多文档拒绝，以及内层CAD异常后恢复外层连接上下文、退出后不泄漏任务连接器的回归；全部10项服务契约测试通过。测试使用COM替身，不是实际多实例CAD验收，也不证明单个工序内部每一次底层COM调用前都重新核对。生产连接和CAD代码均未修改，未重跑或打包。


## Q01偏心距口径用户确认（2026-12-07）

重新核对能力目录0016/Q01后，向用户明确询问中心对象身份及X向距离/三维距离口径；用户回复“暂无定义，保持待明确”。已追加至Q01问题描述，状态仍open，所有能力验收轴不变。不得以重心或包围盒中心构造看似通过的测量；当前不启动偏心距CAD试验。后续有明确几何对象及距离口径再接入实际测量。此次修改仅问题说明，不修改生产工序或业务阈值；固定JSON属于运行签名，已有任务仍只读，新任务前重启服务。

## 开发包运行资源缺失修复（2026-12-07）

检查交付入口时发现build_steering_package.package_files只收Python、capabilities及登记流程JSON，漏掉section_profile、section_pair_profiles、section_sources和reference_rim_bridges在运行时直接读取的四份固定JSON。已按明确白名单补section9_profile.json、section_pair_profiles.json、section_sources.json、reference_rim_bridges.json；未扩大为任意JSON收录，未生成包或重复压缩。新增开发包清单回归通过，同时检查旧阶段流程和runs/archive/examples不进入白名单。package-data原已包含这些JSON，问题发生在开发包复制阶段。

clients/PACKAGE_README.md原SDK/RADE暂缺表述改为实际边界：源码仓本机插件链路已验证，但开发包目前不包含插件DLL、原生CAA运行库和CATEnv部署；含原生调用的流程不能仅靠该包独立运行。此次修复补Python运行资源，不宣称完整部署交付完成。生产流程代码、状态契约和CAD产物均未改变。


## 开发包可选原生插件清单（2026-12-07）

补齐plugin_panel.py和独立CATEnv配置工具的交付白名单。build_steering_package新增显式--native-runtime选项，仅从指定win_b64收录AiCadClient/AiCadNativeRead/AiCadNativeCommands三个DLL、AICADClient字典、三份文字资源及方向盘图标，共8文件；缺项或路径越界在创建交付目录之前拒绝。产物映射到native/win_b64，文件哈希纳入现有manifest，并注明native_runtime_included与本包宿主未验收状态。默认不收录原生二进制，不复制CATIA系统库、设置或连接凭据。

两项白名单测试通过；本机surface-offset-settings-20261207/build/win_b64的8项均存在。已补包内配置和标准V5启动说明。没有创建开发包、压缩包或重启CATIA，完整包内启动和目标环境部署仍待验收；此变更不提升CAD能力或DS状态。


## 新版Skill/Qwen真实23步联调通过（2026-12-07）

用户明确回复允许本次真实样件参数/步骤说明/标量结果发送Qwen，不发送CAD、文件路径或本机凭据。旧服务77873停止后启动当前签名服务57338，绑定唯一标准V5 PID30268及已保存ClientBinding。模型客户端实际调用Qwen一次，厚度9.0mm且其余默认值；服务任务1793628a20dd4ca6a1889f08a60b8651、运行steering-d516e9c19e8f47d38a5f35caee79133b完成23步，revision32，三个确认均由宿主按既有授权自动执行。

所有输出哈希核对通过，最终模型关闭重开后体积286357.0662105218mm³，主Body方向盘骨架.Renamed，当前保存模型保持打开。首次读回脚本重开成功后误用volume_mm3键而退出，随后按已有volume_1_mm3字段完成比较，没有重跑生成。证据migration/qwen-real-armature-acceptance.json绑定六份证据哈希，连接凭据未提交。README已替代模型真实CAD联调待完成的旧判断。

本轮没有真实检查失败，不能据此关闭模型驱动真实失败恢复；既有合成恢复契约和CAD单参重跑分别保留各自范围。DS、正式本地部署及其他业务缺项仍未完成。服务/进程号仅恢复线索，下一轮重新核对实际存活及代码签名；知识库相关状态尚需按门禁同步。


## Qwen真实检查失败与同任务恢复验收（2026-12-07）

本节接续前一轮真实23步生成，补齐当时尚未触发的真实检查失败恢复。生产流程不改动；在runs/qwen-real-recovery-20261207/flow.json为spoke_assembly预先追加固定技术回归体积下限286357.0652105218mm³，来源为先前9mm实测值减0.001mm³数值余量。该规则仅用于恢复机制验收，不是新业务尺寸或DS规则。策略及原生产流程哈希在policy.json固定，前后检查报告的规则完全一致。

Qwen共调用两次：首次8.4mm及默认参数；实际测得278836.1679819177mm³失败后，只提出baffle_thickness_mm=9.0。同一任务4b04c2ed30f24460b00da4032fee37a3、运行steering-a1c405e971ea49ed80379829aa0c95b7最终revision42、23步完成。初轮快照与最终状态比较，16个上游步骤的18项输出保持同一文件及哈希。baffle_profile至spoke_assembly六步各执行两次，switch_clearance在恢复后首次执行；不是全链重跑。旧辐板确认已失效并重新作技术确认。

最终保存重开体积286357.0662105218mm³，与运行测量值286357.0662105231mm³在1e-6mm³内一致，文件哈希未变，标准V5保持成功模型打开。核验脚本曾错误假定输出键等于步号、输出数量等于步骤数，且首次读回未换算SPA的m³；均在只读核验中纠正，没有重新生成或更改检查规则。证据索引migration/qwen-real-recovery-acceptance.json保留这些验证说明及11项文件哈希。

该结果关闭模型驱动真实失败恢复这一技术验证缺项；DS仍not_evaluated。Pocket停止边界、偏心距Q01待明确、辅助面业务选区缺项、正式本地部署和完整交付环境验收均不因此关闭。


## 独立开发包安装与服务入口验证（2026-12-07）

P4交付入口检查发现check_steering_install绕过现有标准V5连接约束，现复用cad_session.connect；自检仍只读，不启动CAD或修改文档。白名单及服务契约12项测试通过。未新增接口或兼容分支，实际改动只替换连接入口。

首次生成delivery/standalone-validation-20261207开发目录，含8项项目原生产物，共86个清单文件；没有生成ZIP或重复构建。新建独立venv并按包内requirements和editable项目安装成功，模块实际来自包内src。包内安装自检验证86项哈希及标准V5连接，通过本包HTTP服务和CLI查询4个登记流程及原子目录，验证服务随后停止，原CAD窗口和模型未改动。证据migration/standalone-package-acceptance.json。

安装期间pip出现一次SSL EOF后自动重试成功，使用网络及缓存，不证明离线安装。包内插件未重新加载、未点击或生成模型；源码仓已有CAD证据不能代替本包宿主验收。样件流程仍引用本机外部业务输入路径，外部机器须显式配置输入；正式本地模型、DS及完整交付仍未完成。本次不重启标准V5或重跑刚通过的恢复验收。


## 被布尔吸收的辐条特征验收补齐（2026-12-07）

能力目录0123/0124/0125/0128/0131明确缺少对被Assemble吸收Body内部的逐项读取。本轮直接读取刚保存重开的Qwen恢复任务最终模型，不新建、修改或保存任何CAD文件。沿MainBody→Assemble.辐条.Body取得五个Assemble，实际COM类型、名称、顺序和输入Body均与assemble_spokes一致，全部IsUpToDate为真。两桥接Body内仅有封闭曲面.1/.2，实际类型CloseSurface，体积分别16426.829130489106和6892.947052793098mm³，状态为已更新；文件哈希和Saved状态保持。

migration/nested-spoke-feature-acceptance.json保留原七项目录记录、实际读回及原生成任务的哈希引用。七项仅将creation/save_reopen/workflow_consumption升级为sample_verified；parameter_update和engineering_check保持pending，不把已有整体改参自动推广为每项关联已验证。没有重开Pocket/多重提取调查，也没有新增孤立探针文件或重跑模型。目录签名变更前已停止旧恢复服务74584，旧运行保留只读；下次服务须读取新签名。


## 服务中断后禁止重放契约补齐（2026-12-07）

原重启测试只验证running回执转为interrupted_unknown，未检查客户端再次提交行为。本轮以完整持久任务/请求记录重建服务，验证同一request_id返回同一未知结果回执；新request_id的resume、confirm、retry、retry_inputs全部因需要reconciliation拒绝，持久文件逐字节不变，worker未启动，runtime.start/resume均未调用。全部10项服务契约测试通过。

生产代码已有这项拒绝逻辑，无需增加恢复状态或兼容分支。本轮仅加强测试，不执行真实CATIA中断，不证明宿主原子事务、强制取消或自动人工核对流程已经实现。现有未知结果仍须先核对实际CAD产物，不允许盲重放。完整目标及其他工程缺项保持不变。


## 本地服务跨进程互斥修复（2026-12-07）

实际检查发现Application.active只防止单个服务内并发，runtime.lock只锁单个运行目录，不同工作目录的服务仍可同时驱动唯一CATIA宿主。按首版单服务架构，在server.main解析参数之后、读取配置或创建工作目录之前加入Windows会话级命名互斥对象Local\AI_CAD_LocalService；已有实例时明确BusyError退出，独占范围包括服务初始化、运行和正常关闭。私有_service_instance集中管理内核句柄，无新增公共HTTP契约、调度器或持久状态类型。

使用真实Windows内核对象与独立子进程验证：第二个服务在配置读取/目录创建之前拒绝，同线程再次申请也拒绝；原实例正常退出或子进程os._exit后可重新启动。与10项原服务契约合计12项测试通过，没有启动/终止CATIA或执行建模。该测试只证明服务进程互斥，不能据此宣称CAD强制中断可恢复；中断回执及禁止盲重放逻辑继续保留。

参考Microsoft CreateMutexW文档：https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-createmutexw ，按ERROR_ALREADY_EXISTS判断创建结果；只在本次创建拥有时释放。源码仓入口已修复，之前独立开发快照仍属旧签名，未重复打包，不能混跑旧服务。此次没有新增兼容分支；run.lock仍保护执行器同运行状态，不能删除或把它当宿主全局锁。


## 完整骨架轮圈参数传播验证进行中（2026-12-07）

已启动当前签名标准V5服务，工作目录runs/rim-armature-propagation-20261207/service；唯一宿主PID30268、ClientBinding经bound_connector核对。新请求/任务a7caf69a49ff455a949e38ff274f467a，先section6_width_mm=14.0，技术通过后同任务改13.0，其余默认，固定规则不修改。候选来自既有16步轮圈改参验收，新增验证范围为宽度传播到完整独立骨架及辐条组合，不是业务范围认可。

verify_http.py和journal.json保存命令及回执；服务工具会话82647、验证会话30969启动时存活。这些编号仅用于定位，恢复时须重新核实，不凭记录重启。最后观察已完成关联基准及引导，首个技术确认已提交；本记录不宣称最终成功。遇检查失败或技术错误停止，不追加候选。完成后核对同任务前11步保留、下游实际重建范围、保存重开与两候选最终测量，并追加终态证据。


## 完整骨架轮圈参数传播验收完成（2026-12-07）

本节接续并关闭上一条进行中记录。任务a7caf69a49ff455a949e38ff274f467a、运行steering-35e2c1dc74184d20a6e685b274da23e9：14mm默认其他参数完成23步；同任务仅section6_width_mm改13mm，最终revision50完成。原规则/代码签名一致，前11步逻辑输出的文件与哈希不变；section6_profile至switch_clearance共12步各执行两次，两候选全部当前产物哈希核验通过。辐板及组合旧确认失效并按既有授权重新技术确认。

14mm最终体积279831.59036843816mm³，服务打开保存文件读回279831.5903684364mm³；13mm最终体积278836.1679819177mm³，读回278836.1679819172mm³，均在1e-6mm³内一致。最终13mm模型仍在标准V5打开，Saved为真，另作只读测量核验。证据migration/rim-armature-propagation-acceptance.json绑定七份文件哈希，包含两个完整状态、命令日志、验证脚本、验证结果及两个模型。

这项验证补齐“轮圈宽度向独立骨架组合传播”的一个真实样件候选对，不代表任意CAS拓扑、其他参数、完整工程检查或DS。未修改生产建模代码或规则，未重开Pocket调查。验证进程正常结束；服务82647已停止，下次启动先核对当前签名及活进程，旧任务不隐式续跑。


## 用户休息暂停恢复点（2026-12-07）

用户明确要求保存并休息。最后完成的实际验证为c710660：完整骨架轮圈6点宽度14→13mm同任务传播，前11步保留、后12步重建，最终revision50。证据migration/rim-armature-propagation-acceptance.json。暂停前重新连接唯一标准V5 PID30268，当前文件spoke_assembly-9751893af24a4ff888628b858e34ef78.CATPart的Saved为真；完整路径见证据最后一项measurements。保持模型打开，未关闭CATIA；该轮服务82647和验证进程已结束。

代码仓已提交全部本轮开发，仅用户.vs/未跟踪且未处理；知识库最后提交73b7632、工作区干净。知识库当前入口1.8.12已同步到服务互斥/独立安装/内部特征；最后一轮轮圈参数传播仅在代码仓记录，恢复后需按知识库门禁同步该新增证据，不能误称已经同步。随后继续原完整方案剩余能力与部署验收，不重复当前14/13mm用例、不重开Pocket限次探索、不编造Q01等业务口径。

恢复先读取本条及证据，检查实际进程、当前标准V5身份和两仓状态；旧PID、connection文件或工具会话号不能证明仍在运行。没有未返回CAD任务需要重发。目标暂停，不是完成。


## 2026-12-08执行顺序重排：剩余项盘点与完整冻结交付

用户要求先统计尚未实现部分，再依次实施；打包必须同时处理Python环境和全部内部路径。此前局部验证继续有效，但不再通过不断增加孤立验证代替交付收口。以下为本次代码审计后的执行清单，尚未实现项不得因写入计划而标为完成。

### 盘点基线

capabilities.json共152条要求（148原始步骤＋4条内嵌要求）：creation为87样件验证/65待验收；parameter_update为36/116；save_reopen为85/67；workflow_consumption为76/76；engineering_check为0/152。五轴不能相加当未实现工序数，pending也不等于没有代码；其中有已实现未逐项取证、等效实现及缺业务定义。下一步逐项对应已有证据，输出每个剩余项的原因和下一动作；不得先把65项称作65项未实现操作。

| 顺序 | 剩余工作 | 当前状态及完成条件 |
|---|---|---|
| R1 | 原方案剩余项逐项归类 | 初步轴统计已完成；尚需将所有pending分成未实现、已实现未验收、等效形式、业务/环境阻塞，并绑定原步号、证据和下一动作；复用已有验证，不重新建模取代审计 |
| R2 | 运行路径与启动入口改造 | 已发现源码路径依赖，未实现冻结适配；统一资源、外置配置、可写状态和业务输入身份，移除发布路径对源码仓/venv的依赖 |
| R3 | 一键PyInstaller构建 | 当前只有源码开发包及可选CAA资源清单；增加固定构建依赖、spec、冻结入口、原生产物装配、清单及打包验证，一条命令失败即退出，不发布半包 |
| R4 | 可迁移交付验收 | 在无开发仓和无Python依赖条件下，从不同盘符、中文/空格目录和任意cwd启动；核对服务、面板、插件点击、建模、检查/恢复及保存重开；先确定性模式后模型模式 |
| R5 | 知识树剩余能力与工程链 | 按R1依赖顺序实施可确定项；Pocket保持已授权探索停止，辅助区域选区/偏心距/截面/拔模规则缺项不自行定义；不取消原SOR范围 |
| R6 | 目标环境与收口 | 正式本地模型、R2024/V6/VDI分别验证；处理未完成迁移清单，最后归档必要证据并清理临时进度 |

R1完成之前不开始新的CAD探针或打包试错；R2/R3可以在业务规则待定时推进，但包的功能范围必须如实标注，不能把包装完成作为P3完成。

### 已定位的内部路径改造范围

| 现有入口 | 当前依赖 | 要求 |
|---|---|---|
| clients/caa/configure.py | repo父目录、.venv/pythonw.exe、plugin_panel.py、默认D:/catia | 目标部署配置解析可执行入口和CATIA安装路径；生成独立CATEnv，保留原路径 |
| AiCadCommand.cpp | AI_CAD_PYTHON与AI_CAD_PANEL拼接解释器/脚本启动 | 改成冻结后的客户端可执行命令；使用正确参数引用，不再把EXE当Python解释器 |
| clients/model_cli.py | sys.path补仓库根、ROOT查找Skill/配置 | 正式模块入口及明确的外置Skill/配置定位，不依赖源码工作目录 |
| runtime.execution_signature | 遍历包目录*.py/*.json | 发布模式以构建清单和有效规则/流程版本标识执行代码；冻结后不得得到空源码签名，原运行仍保持只读 |
| section_profile/section_pair_profiles/section_sources/reference_rim_bridges | __file__旁的四份JSON | 保持包资源相对布局并显式收录；冻结环境实际读取验证，不盲目全局替换__file__ |
| 登记流程与输入 | clients相对源码路径及D:/ai_cad_requirements绝对路径 | 发布配置映射流程和业务资产；输入位置与几何对象身份/哈希分别处理 |
| 状态/日志/凭据/产物 | workspace与开发目录约定 | 明确可写位置，与只读bundle资源分离，不把输出写到临时解包目录 |
| build_steering_package.py | install.bat创建venv、pip安装；service.bat执行-m | 发布包无需目标机安装Python；安装/配置/启动入口使用随包EXE，源码开发模式仍不冒充发布模式 |

PyInstaller优先onedir，便于资源、CAA文件和错误定位；一键指构建过程一条命令，不要求所有内容塞入单个EXE。CATIA本体、许可和匹配CAA运行条件由目标环境提供。构建工具可要求开发机Python/RADE，但用户运行不应依赖这些构建路径。内置资源、配置路径、工作目录和业务输入路径不能混用一种根目录。

参考已核对的官方运行说明：https://pyinstaller.org/en/stable/runtime-information.html 与 https://pyinstaller.org/en/stable/operating-mode.html 。冻结后的sys.executable是应用EXE而非Python解释器；__file__可用于正确收录的包资源。以上是工程方案选择，尚无本项目冻结验收证据。

本次先记录审计与执行顺序，未修改生产代码、未启动CATIA或打包。知识库对应方案尚需按写入门禁同步；该项作为下一步文档工作，不宣称已同步。


## R1逐项初筛完成，证据复核继续（2026-12-08）

migration/remaining-work-audit.json按当前能力目录哈希固定152条逐项记录，保留五轴状态、实现引用、证据引用、原gap、分类和下一动作；另外列出P0迁移、P2边界、P4冻结/输入界面/模型审阅/部署及SOR目标环境，不把知识树清单当全部方案。

初筛发现目录存在历史gap滞后：0116还称完整HTTP和轮圈改参未验收，但c710660已有对应样件证据；0146/0148仍描述旧处理器，不代表当前原生Constant实现；基准/引导/Loft的若干gap仍保留早期未持久化表述。不能按这些文字直接启动开发或重复建模，也不能据此整体提升验证轴。记录明确标为catalog_triage_not_final_evidence_audit，R1仍未结束。下一步核对这些差异与插件输入/模型审阅界面的具体实现，形成最终可执行缺项顺序，再进入R2。


## R1插件交付交互缺项已核实（2026-12-08）

读取完整plugin_panel.py、AiCadCommand.cpp和应用服务请求字段，并核对model_cli已有提案入口。当前CAA只捕获已保存活动文档/PID作为宿主绑定；面板只选择登记流程、填写参数JSON、开始/查询/改单参/确认/读报告。没有设计输入几何选择、业务源路径覆盖或输出目录选择；Application根目录来自服务启动配置，尚未实现交付附件要求的输入目录旁AI_CAD_Output。宿主文档绑定不等于实际设计输入绑定。

自然语言要求、提案预览和确认、拒绝意见及再提案没有接入插件。开发模型CLI虽已验证实际提案/恢复，不证明这些界面已实现。Application也没有拒绝记录命令，不能将resume或未点击确认当作已实现的用户拒绝语义。已更新remaining-work-audit对应P4两项，附源码哈希，归为部分实现但产品交互缺失，不归为单纯待验收。

顺序影响：R1完成后R2先固定部署路径及输入/输出契约；随后完成必要产品入口再冻结验收。可先对基础入口做有限冻结可行性验证，但不能将只有JSON面板的包标为两类交付完整。此轮未改生产行为、未新增接口、未启动CAD或打包。


## R1执行清单盘点收口（2026-12-08）

全部152条要求已有归类、保留的验收轴和下一动作，方案级项目单列。49组实现路径/符号均存在；21份引用证据索引可读并核对声明范围，未将索引存在当作几何完成，也未宣称本轮重新核验全部原始产物哈希。旧基准、引导和分段证据明确限于早期范围，后续完整链证据不能无条件覆盖每个参数轴。98项实现证据复核和34项组织/Body核对作为真实剩余工作保留，非空白占位或已完成声明。

另发现test-inventory漏列13个当前test_*.py文件，详单在remaining-work-audit，P0不能整体关闭。插件输入/输出及自然语言审阅缺失已核实。R1至此完成的是可执行剩余工作盘点，不是全部能力验收；后续按清单推进R2内部路径与启动契约，并将原有业务/接口阻塞保留。不得为清空pending临时增加无意义测试或重复CAD运行。


## R2内置几何资源定位改造（2026-12-08）

section_profile、section_pair_profiles、section_sources、reference_rim_bridges四模块改用importlib.resources.files定位四份固定JSON，与现有capability_catalog方式一致。未新增资源管理类或公共API；清除不再使用的Path导入，保留参数、约束、工序及JSON内容不变。PyInstaller清单仍须明确收录，不能把本次改动当冻结完成。

9项相关测试通过，其中新增独立ZIP资源验证：将生产包代码/JSON放入临时ZIP，以隔离Python从中文/空格临时目录启动，确认模块来自ZIP；把模块__file__改为不存在路径后，两个配置函数和9点build资源读取仍成功，section_sources资源亦可读。测试不执行真实CAD，不能证明冻结COM、CAA或完整发布。R2尚余启动入口、外置配置、可写路径和冻结版本签名；没有启动CATIA、没有生成交付包。


## R2模型客户端显式路径（2026-12-08）

clients/model_cli.py移除仓库ROOT推算及sys.path插入，使用与面板一致的模块/脚本导入。Skill改为必需--skill，模型配置为可选--env-file；不再隐式寻找开发仓.env.local，现有环境变量仍优先。连接、绑定和日志继续显式传入，发布启动器后续须传解析后的绝对路径。README当前示例同步；旧历史命令保留事实，不增加自动回退旧目录的兼容分支。

六项模型契约/显式路径测试通过，新增中文空格目录的Skill和配置读取、进程变量优先及会话路径转交测试；模型与CAD均未调用。源码脚本--help通过。本轮仅改变CLI资源参数，不改变提案协议、执行器或确认策略；尚未形成冻结可执行入口，也未完成插件模型交互。


## R2统一进程命令入口（2026-12-08）

新增clients/entrypoint.py作为源码/后续PyInstaller共同入口，以service/panel/model/cli/configure分派至现有main，不在入口编排工序或复制状态。明确导入便于冻结收集依赖；模块方式和直接脚本方式均不插入开发仓sys.path。原命令函数继续承担参数校验，入口保存退出码、原样转交参数并恢复进程argv。开发包白名单补入口和模型客户端，没有生成新包。

五项入口/开发包/配置测试通过，包含在中文空格临时cwd分别运行五个实际子命令--help、含空格路径转交及退出码保留。未启动服务、GUI、模型或CATIA，也不宣称PyInstaller实际可运行。CAA命令与configure中的解释器/脚本参数仍需下一步迁移；本入口只准备统一命令，不增加独立Agent交付。


## R2 CAA可执行客户端协议迁移（2026-12-08）

AiCadCommand.cpp改为读取AI_CAD_CLIENT并执行客户端的panel子命令，保留原Windows参数转义、PID/文档绑定和请求日志参数。configure移除开发仓repo推算、默认D:/catia及--python，要求显式--client/--catia，生成新变量并清除继承环境中的AI_CAD_PYTHON/AI_CAD_PANEL；标准CATIA原搜索路径和已有设置仍保留。新旧协议不同时维护兼容分支。

七项配置/客户端/入口测试通过，包含中文空格路径、原环境路径保留、旧变量移除及设置原样复制。未执行DLL编译、没有加载新插件、没有启动CAD；客户端EXE尚待PyInstaller构建。旧已验证DLL与新configure不兼容，发布工具后续必须核验新协议的匹配构建产物，不能直接沿用旧runtime。文档已注明此边界。本轮不宣称插件验收通过。


## R2冻结执行签名契约（2026-12-08）

runtime.execution_signature增加冻结分支：从EXE同目录execution-manifest.json读取schema_version=1及files相对路径/SHA256映射，必须包含本EXE，逐项核验实际内容，拒绝越界、缺失或变化；冻结模式缺少清单直接失败，不退回源码遍历或空签名。签名包含模式标识和相对路径内容映射，迁移目录不会改变版本；源码模式原算法保留，旧任务不隐式迁入冻结程序。

13项签名及服务契约测试通过，覆盖模拟冻结环境、移动包目录、EXE改变、更新清单后版本变化、清单缺失及越界。只是签名契约测试，未构建真正EXE。后续一键构建器必须将全部执行代码、Python运行依赖、固定几何JSON及匹配CAA产物纳入该清单；当前运行端验证清单列项，不能独自证明构建器没有漏列。流程/业务规则仍由原flow_signature单独约束，不将用户日志与凭据纳入执行文件清单。

没有新建通用路径类或额外版本管理服务；使用既有签名入口。启动入口、CAA配置和包资源已逐步解除开发仓依赖，外置输入/可写路径及真实冻结构建尚待完成。未启动CATIA或重新打包。


## R2部署输入路径映射（2026-12-08）

server.load_workflows统一解析部署配置：workflows及可选input_paths均以配置文件目录为基准，映射限定已登记流程和external_objects逻辑ID，只可指定非空路径字符串。源流程文件不改写，SHA256、对象绑定、参数和检查保持原定义；应用服务获得完整解析后的流程，原flow_signature会覆盖有效映射。缺文件/指纹不符仍由现有inputs.load处理，不增加启动时CAD操作。

13项部署路径、服务及进程互斥测试通过，覆盖中文空格相对路径、原流程不变、未知流程/输入拒绝、拒绝用对象覆盖指纹以及无映射配置。文档给出结构示例。此处解决同一已登记资产的文件迁移，不支持任意新CAS，也未完成插件输入选择或输入旁输出目录策略；这些缺项继续保留。没有运行建模或生成交付包。

## 提案服务阶段记录（2026-12-08）

新增应用层ProposalService和/proposals、/proposal-reviews路由；异步生成、意见拒绝、引用旧提案重提和接受提交均持久化。模型仍使用model_adapter，接受使用保存的参数及运行revision，不接收客户端替换参数。26项相关测试通过，使用替身模型，没有公网调用或CAD操作。服务可通过显式model-config及allow-cloud配置，默认不启用；面板自然语言字段尚未接入。

用户要求完成Skill/流程和Python运行环境/内部路径两项打包后交人工验收，未回复则暂停。当前停止扩展面板交互，先生成一次最新目录包及ZIP并检查；CAA不具备配套条件按目标保留，不使用旧DLL混包。


用户补充允许第二包包含自然语言提案后继续本项：面板已接入异步生成/查询/接受/拒绝意见/重提，客户端只持久化请求身份；接受后回到原CAD回执查询。31项相关测试通过，包含真实回环HTTP与替身模型完整审阅链。无公网或CAD调用。第一包保持不变，正在生成第二包；两包交付后等待用户验收，不继续扩展。

下一步先完善启动器空闲退出/重新配置并实际检查GUI，再一次性生成含U1–U3的新包；不要重复旧两包验证。CAA缺项继续明确，不声称安装完成。


启动生命周期已补：空闲/shutdown正常关闭服务，CAD/模型忙碌拒绝，关闭接单入口同时锁定两个worker；启动器等待子进程退出后才能重新配置，无terminate/kill。40项相关测试通过（含实际HTTP服务退出）。使用用户指定mcp__cua_repl实际读屏查看源码启动窗口，字段完整可见，Alt+F4关闭，未启动服务、模型或CATIA；窗口ID655552只是当时快照，不可复用。

用户再次强调产品和打包独立。已核对clients/src/skills承载产品行为，build.cmd补齐新建.venv、运行依赖及项目安装，一键调用冻结构建器；未为此重打包。下一步检查面板界面（不建模）并完成一个统一发行包验证。CAA缺项按当前目标保持，不重复探索构建工具链。
