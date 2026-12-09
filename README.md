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

迁移完成的能力只维护当前实现：同步删除被替代的兼容分支、旧配置入口及失效测试，不在失败时回落到历史阶段成品或固定坐标。历史运行与源文件保留为只读证据；尚未迁移的能力明确标为待完成，不注册为可用流程。清理范围随对应能力迁移推进，不以删除历史记录代替迁移。

## 目录职责与迁移状态

按以下结构整理代码。目录树同时标明已落地和待迁移部分；“待迁移”表示目标归属，不作为当前运行入口。

```text
ai_cad/
├─ clients/              客户端：CAA插件与调试CLI，共用服务契约
│  ├─ installation.py    已实现：发行部署、受保护凭据、按需服务发现及卸载（冻结待验收）
│  ├─ setup.py           已实现：安装和维护窗口，不拥有设计服务生命周期
│  ├─ cli.py             已落地：HTTP调试客户端，提交、查询和确认任务
│  ├─ model_cli.py       已落地：开发模型客户端，经服务执行和恢复
│  ├─ workflows.json     已落地：服务登记流程的启动配置
│  ├─ plugin_panel.py    已实现：CAA启动的本地任务面板，共用HTTP契约
│  └─ caa/              C++插件、独立CATEnv与方向盘图标；本机四项验收已通过，范围见下文
├─ src/ai_cad/           生产代码：应用服务、执行器、CAD适配、基础步骤及检查
│  ├─ application.py     已落地：任务接纳、幂等回执、串行worker
│  ├─ server.py          已落地：本机HTTP服务和认证
│  ├─ cad_session.py     已落地：宿主/文档绑定及COM连接上下文
│  ├─ model_adapter.py   已落地：Qwen/本地兼容接口，只提出参数建议
│  ├─ capability_catalog.py  已落地：能力目录校验与统计
│  ├─ capabilities.json  已落地：知识树要求、实现关联、验收证据及缺口
│  ├─ cad_native/        CAA补充操作源码；标准V5定位求交、关联投影及内部偏置已用于样件轮圈流程
│  └─ steering_wheel/    已迁入：方向盘执行器、CAD工序、基础步骤及检查
│     └─ workflows/      已迁入：登记流程；仍为局部样件范围
├─ skills/               已迁入方向盘Skill：需求解释、参数决策、检查判读和恢复指导
├─ tests/                已保留：单元、服务契约、真实CAD集成和端到端验收
│  └─ cad/              真实CAD验证及关联基准用例；support仅供历史跨进程测试
├─ examples/
│  └─ glovebox/          已迁入：历史handle_base、离线校验和独立pipeline案例
│                        生产代码不得反向依赖此目录；复用操作先抽入src/ai_cad
├─ archive/              已存在、待整理：已替代实验、旧包及一次性调查脚本
│                        只保留追溯，不作为当前产品入口
└─ runs/                 已落地：运行产物、检查报告和验收证据，按运行隔离
```

迁移期间另保留以下目录，按文件用途处置后再移除旧入口；不因文件名或创建日期直接删除：

```text
tools/                  保留快照白名单构建、只读安装诊断和参考件清单工具
migration/              临时基线、路径处置清单及证据索引；收口时归档必要证据
```

应用服务、串行worker、HTTP入口及临时客户端已实现；真实辐板局部链已通过HTTP完成失败恢复及用户确认，连续辐板/辐条链已通过同运行张力改参及确认。上述迁移以`migration/path-map.json`逐文件登记，架构职责长期维护在本README。

## 当前可用入口

- [登记流程说明](src/ai_cad/steering_wheel/workflows/README.md)：辐板、辐条和连续链的输入与范围；运行方式见下文本地服务操作。
- `clients/cli.py`：统一HTTP客户端；旧直接CLI仅存tests/cad/support，供历史机制回归，不是产品入口。
- `python -X utf8 -m unittest discover -s tests -v`：现有单元与契约测试，不代替CATIA集成测试。
- [手套箱历史案例](examples/glovebox/README.md)：仅供历史复用和迁移，不能作为方向盘验收入口。

## CATIA调试环境约束（长期维护）

所有后续开发与调试只使用标准版CATIA V5。用户已关闭此前学生版窗口；不得再启动或调整学生版继续测试。每次新窗口恢复工作，先核对当前宿主身份、唯一CNEXT进程；新建设计无需预先打开文档，不沿用记录中的旧PID。生产连接入口`src/ai_cad/cad_session.py`要求Application.Caption为`CATIA V5`，再按服务契约核对PID；显式绑定已有文档时另核对该文档；标题检查只是身份筛选，不是许可证授权证明。

插件构建和启动必须遵循[插件说明](clients/caa/README.md)：使用匹配工具链、独立CATEnv，保留CATIA原搜索路径，不改系统全局环境变量。独立设置目录必须从正常V5的实际CATUserSettingPath复制，不能使用空目录。`configure.py --settings-source`保留设置内容并记录哈希，拒绝覆盖已有设置目录。不要通过Dispatch或独立CAA批处理另起一个身份未核对的宿主替代标准V5。

2026-12-05启动对照中，空设置环境出现学生版标题及保存拒绝；继承正常设置的标准版完成了创建点→SaveAs→改参Save→关闭重开→读回20mm。证据见`migration/save-entry-diagnosis.json`。该结果定位到启动配置组合的差异，尚未把原因缩小到某个设置文件，也不代表真实方向盘流程已完成保存重开验收。独立CAA草图读取批处理另有ADDDSLS连接失败，已停止，不能将其与交互宿主保存问题混为一谈。

恢复顺序为：读本节和插件说明→读临时进度的当前恢复点→核对活进程及目标文档→核对服务代码版本→从已授权流程继续。代码变化后重启服务、新建任务，旧运行只读。四项插件验收分别记录构建、宿主加载、界面注册和实际点击；不能以CLI或注册日志替代按钮点击。

CAA/RADE现已具备。[插件说明](clients/caa/README.md)记录本机构建、宿主加载、界面注册及实际按钮点击的四项验收；2026-12-06通过插件面板完成23步样件默认构建及改厚重跑，证据见下文。早期SDK缺失、点击待验收及桌面工具入口不可用是历史状态，不作为当前阻塞。每次恢复仍须核对实际可用工具、唯一CATIA进程；插件新建任务从面板选择输入，不以打开文档为前置条件；多实例拒绝。完整目录整理、知识树剩余能力及工程规则仍未完成，技术流程通过不等于DS通过。

## 实施与证据维护

重构期间从[MIGRATION_PROGRESS.md](MIGRATION_PROGRESS.md)恢复具体进度；该文件是临时实施记录，全部非暂缓项验收并归档后移除本链接及临时记录，未完成的完整能力及正式环境验收仍显式保留。README的架构、接口和使用说明永久保留，并随实际实现更新。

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

## 知识树能力目录

`src/ai_cad/capabilities.json`是机器可读能力目录，保留知识树来源哈希、全部148个原步号、内嵌操作及问题清单。能力按工程语义合并；目录中的参数/引用角色是待实现或待核验的契约，不表示每项已有可调用API。创建、参数关联更新、保存重开、实际流程消费、工程检查分别记录证据。

通过`clients/cli.py --connection runs/service/connection.json operations`查询生成统计及能力定义；流程登记仍使用`capabilities`查询。能力状态只依据有范围和哈希的证据提升，不以测试文件存在或接口静态匹配判定工程通过。目录变更计入执行代码签名，运行中的服务须重启，旧运行不隐式续跑。

## 方向盘基准与连续建模流程

`reference_rim_guides`早期五步版本将六输入隔离、关联基准和轮圈引导连接；当前十六步状态见下方“当前轮圈截面流程”。引导步骤在本运行A面上重新绑定真实边，生成12/9/6点方向的多重提取、外推、比例点及裁剪；改`guide_extension_mm`只失效最后一步。选边测量绑定当前来源版本，不能直接推广为任意新CAS自动选边。

真实A面上12个原生引导特征的创建、外推5→6→5mm及9点分割比例0.20→0.25→0.20已取得内存证据，见`migration/rim-guides-progress.json`。后续标准V5验证已通过五步HTTP流程、保存重开和5→6mm局部重跑，证据见`migration/standard-rim-guides-acceptance.json`。上游四步文件、哈希及确认保持不变；同任务恢复5mm被“已尝试参数组合”规则拒绝，当前结果为6mm，原5mm文件保留。该五步证据不覆盖后续截面和完整轮圈；后续技术进展见当前流程章节，工程检查仍未完成。

新增登记流程`reference_basis`用于补齐上游基准：从样件输入区隔离四个特征点、管柱线和A面，在空Part中生成对称面、距离参考、原点及关联轴系。该步骤不会继承原件轮圈或原基准；原始输入冻结为无外链结果，由来源哈希管理版本。`reference_offset_mm`来自知识树及原件300mm默认值，改动只使距离参考和原点失效，保留输入与对称面。复杂A面先筛选与独立SPA全局最短距离一致的唯一极值点，并保留其顶点引用；并列最近点拒绝，不任取首点。

真实样件的函数构造和参考偏置改参已有内存证据，见`migration/native-basis-inputs.json`；标准版保存对照及包含该基准的reference_rim_guides五步HTTP保存重开均已通过，证据见`migration/standard-rim-guides-acceptance.json`。不能将其视为已接通完整轮圈或DS检查，也不能用该基准流程替代下面已有的连续链证据。

已撤下服务登记、仅供历史追溯的`reference_armature`以真实step2作为唯一外部阶段件，顺序生成辐板轮廓、实体和组合，经阶段确认后，以该运行的step3_part构造三个辐条定位体、两组曲面桥接及最终组合。它仍继承step2的轮圈与基准，不是从CAS开始的全骨架生成。

该流程保留辐板、辐条两处确认门槛。`draft_second_angle_deg`从辐板实体开始使下游失效；`first_spline_start_tension`只使桥接及最终组合失效。实际HTTP验证已完成0.8→0.9张力改参，辐板和定位体文件及哈希不变；证据索引为`migration/armature-chain-acceptance.json`。旧分阶段流程暂保留为对照回归入口，后续分类归档；不能把旧step3输入替换回这条连续链。

2026-12-05用户授权后续开发验证跳过肉眼检查。开发验收可记录`confirmed_by=user-authorized-automatic-technical-confirmation`，仍须核对当前revision、报告指纹及技术检查结果；不将其写成用户肉眼确认。正式SOR阶段确认、DS规则和业务验收要求保持原有边界。当前真实技术验收仍是DS未评估。

## 模型开发入口

`clients/model_cli.py`使用与调试CLI相同的HTTP服务。模型适配器只开放`propose_parameters`，开始时提出参数；遇check_failed时提出一个影响失败步骤的改参候选。流程推进、保存读回、失效计算和检查阈值由服务负责。模型不获得脚本执行、文件修改、确认或COM接口。

先启动上面的服务，在CATIA保留唯一实例和已保存打开的工作文档。准备`runs/binding.json`，字段为当前CNEXT进程的整数`pid`及工作文档绝对路径`document`。以下命令使用服务登记的真实辐板流程：

```powershell
python -X utf8 clients/model_cli.py "首次第二侧拔模角为90度；参数读回检查失败后改为9度，继续同一任务，不改变检查条件。" --connection runs/service/connection.json --workflow reference_rim_baffle --binding runs/binding.json --session runs/model/session.json --skill skills/steering-wheel-design/SKILL.md --env-file .env.local --allow-cloud --auto-confirm-technical
```

这是已授权的技术恢复候选，90度不是批准的工程设计值。`--auto-confirm-technical`仅在获得开发验证授权时启用，回执如实记为自动技术确认。默认停在确认阶段；技术错误和缺输入也会停止模型提参，并返回宿主处理信息。

模型配置优先读取`AI_CAD_MODEL_BASE_URL`、`AI_CAD_MODEL_NAME`和`AI_CAD_MODEL_API_KEY`；兼容现有`QWEN_BASE_URL`、`QWEN_MODEL`和`QWEN_API_KEY`。它们可存于已忽略的`.env.local`，通过`--env-file`显式指定；不再自动搜索开发仓凭据。`--skill`必须指定Skill文件。路径由调用者提供，启动器应传绝对路径；已有进程环境变量优先。公网端点要求HTTPS和`--allow-cloud`，正式本地端点不使用该选项。

`--session`保存客户端请求日志，不另存CAD运行权威状态。观察超时或断线后，用同一session重新执行会先查询原request_id；不要改session路径重新启动。结果未知时停止，不自动重放。任务和报告仍通过服务查询，状态以服务为准。

GET `/model-context/<task_id>`在服务端核验产物哈希后只返回标量决策上下文，省略CAD内容、输入文件路径及绑定信息。模型客户端的真实回环失败恢复/确认/超时契约已测试；Qwen提案接口已用用户明确批准的size=1→2合成协议验证，证据索引为`migration/model-service-acceptance.json`。2026-12-07获用户明确允许发送真实样件标量后，新版Skill/Qwen→模型客户端→HTTP服务→标准V5的23步生成已通过：一次提案将辐板厚度设为9.0mm，三次宿主自动技术确认，最终保存重开体积286357.0662105218mm³，模型保持打开。证据为`migration/qwen-real-armature-acceptance.json`。本次未触发真实检查失败，不将合成恢复测试计为真实CAD失败恢复；不代表DS或正式本地模型验收。


## 当前轮圈截面流程（2026-12-06）

reference_rim_guides现登记十六步：六输入→关联基准/引导→三截面→三段Rib→端面边界→关联Loft→XOZ裁剪镜像。标准V5的十六步HTTP连续构建、最终保存重开及6点宽度13→14mm局部重跑已通过，见migration/rim-http-acceptance.json。首次任务的保存无效失败仍保留在migration/rim-http-progress.json；处理覆盖/热启动对话框后，独立普通Save复测通过，再以新任务完成验证，不据此断言故障根因。

十二步历史HTTP及6点宽度13→14mm重跑证据见migration/sections-http-acceptance.json；当时只重跑末步。新的十六步实测核对了section6_profile及四个实体消费者重建、前十一项输出及确认不变；13/14mm两份最终轮圈保存重开后的体积分别为95827.932783/96823.377280mm³。当前仍使用连续Part快照，不宣称跨分支最小几何更新。该轮圈阶段证据不覆盖全骨架；新的22步骨架验证见下节。来源拓扑变体、Q04/Q05及工程检查仍未完成。

执行签名包含生产Python和固定JSON定义，截面约束或选择器变化同样使旧运行只读。服务须与当前代码一致，不能沿用历史连接或任务；恢复时核对服务及待返回调用，不能据历史PID重放。上游截线拓扑移动后提取失效、6点Q05冲突、偏置方向完整工程对照及DS均未关闭。连续样件骨架状态见下节。插件按钮的后续实际验收见下文，不能用本节轮圈HTTP证据代替。

## 本运行轮圈接入辐板（2026-12-06）

`reference_rim_baffle`登记十九步：从六设计输入生成轮圈，再消费该运行轮圈、A面和关联轴系生成辐板轮廓、实体及组合。`upstream_bindings`明确新链对象路径；原step2子流程仅保留历史数据，不提供兼容运行入口。新链不使用AxisSystem.2固定编号或原件绝对草图坐标，中性面由关联管柱方向/原点建基面后偏置，草图坐标在创建时从本运行轴系推导。全局原点/方向在已有草图上任意修改的关联行为尚未验证。

十九步HTTP默认构建、保存重开和同任务单侧拔模10→9°通过；前十七项输出不变，仅重建辐板实体和组合。最终读回10°/9°、体积205281.753072mm³，证据为`migration/rim-baffle-acceptance.json`。工程检查及DS仍未评估。归档的`reference_armature`是历史阶段件起跑的辐板→辐条验证数据，不再作为服务入口，其辐条轴系、引导和组合引用已迁入下述22步新链，历史验收不替代新链证据。


## 二十二步样件骨架验收（2026-12-06；当前含环境测量入口见下节）

`reference_generated_armature`登记22步：从六设计输入连续生成关联基准、引导、三截面、轮圈、辐板、三个辐条定位段、两组曲面桥接及镜像组合。已通过同机HTTP构建和保存重开；默认体积278836.167982mm³。将首条样条首端张力0.8→0.9后，仅重跑桥接与组合，前20步文件和哈希不变；更新件保存重开体积278703.459301mm³。证据为`migration/generated-armature-http-acceptance.json`。

客户端面板默认选择此流程。旧阶段件流程保持未登记，失败不回落到旧成品或固定草图坐标。本结果仅证明当前样件生成链与技术改参闭环，不证明任意CAS、DS、工程优化或插件按钮点击验收；环境件消费者、工程检查、Q04/Q05和上游拓扑变化仍需完成。


## 当前环境测量入口（2026-12-06）

`reference_generated_armature`现为23步：保留22步生成链，额外绑定提供的开关包络，并在最终组合后测量完整Body到包络曲面的无符号最小距离和最近点。HTTP全流程及报告哈希/骨架重开通过，证据为`migration/switch-environment-consumption.json`。最后产物为JSON报告时，客户端仍展示最近生成的CATPart。

本样件测得0mm，最近点一致，表示接触或相交；未提供业务间隙限值，因此没有添加通过阈值，DS仍为not_evaluated。环境驱动的布局/边界决策仍待实现。修复前末特征仅含镜像半体，95.333522mm属于漏测半体的无效距离，保留在诊断证据中，不用于验收。原22步张力局部重跑证据保持历史范围；新增距离步骤的依赖失效由契约测试覆盖，尚未重新实测23步改参重跑。

当前工序检查统一使用 `checks` 列表，每项明确 `id`、`measurement`、`source`、`version` 和 `unit`。旧单项 `check` 不再接受或自动转换；旧运行只读保留，新代码创建新任务。运行状态中的 `state.check` 是失败报告字段，职责不同，保持不变。

辐板参数 `baffle_thickness_mm` 驱动中性面偏置（样件底部预留3mm＋半厚）及双向Pad半厚，两者均保留CATIA原生公式；不再接受独立plane_offset_mm。厚度变化从辐板轮廓开始重建下游，上游轮圈保留。默认8.4mm和9mm三步保存重开通过；原生参数8.4→9mm后，偏置7.2→7.5mm、半厚4.2→4.5mm、草图法向移动0.3mm已验证。9mm组合遇到同源文档标识冲突，关闭已保存默认副本后从实体继续完成。完整23步HTTP改厚尚未实测。证据见 `migration/baffle-derived-thickness.json`。


当前插件已通过实际按钮验收：修正图标搜索路径并重载标准V5后，方向盘图标可见，点击打开绑定宿主/文档的任务面板。面板提交23步默认骨架并在同任务改厚8.4→9.0mm均完成；前16步保留、7步下游重建，保存重开通过。证据见 `migration/plugin-flow-acceptance.json`，细节见 `clients/caa/README.md`。这替代上文插件点击及23步改厚未实测的当前判断，早期证据保留原范围；DS、完整知识树能力和正式环境仍未完成。


2026-12-07复核插件验收索引的69项证据：68项整文件哈希一致；宿主日志后来追加注册记录，原验收前115字节哈希仍一致，已保存为[migration/plugin-click-trace-20261206.log](migration/plugin-click-trace-20261206.log)。原日志和原索引不改写，固定快照保留原PID的注册、callback及panel_started记录。此次为证据和说明同步，没有重新运行插件或宣称后续代码版本已完成插件验收。


2026-12-07后续真实恢复验收已通过：Qwen首次提出8.4mm，真实体积低于预先固定的技术回归基准后仅改为9.0mm；同一任务保留16个上游步骤对应的18项输出，重跑6步，再首次执行末尾开关距离测量，最终23步完成。保存重开体积286357.0662105218mm³。证据为`migration/qwen-real-recovery-acceptance.json`；它补齐上述真实CAD失败恢复验证，不改变此前生成验收的历史范围，也不代表DS或正式本地模型验收。

2026-12-07独立开发目录的全新venv安装、包内导入、86项清单核验及HTTP能力查询通过，见`migration/standalone-package-acceptance.json`。这不替代包内插件加载/点击和完整CAD交付验收；安装自检已统一使用标准V5连接约束。

服务入口以Windows会话级命名互斥对象限制为单实例，跨工作目录和安装副本启动的第二个新版服务会明确拒绝。服务内仍由串行worker处理任务；这不实现多用户/多会话调度，也不替代中断后的CAD产物核对。历史开发快照未包含此约束，不应与当前服务同时运行。

完整骨架的6点轮圈宽度14→13mm同任务传播已验证：前11步保留、后12步重建，两个最终骨架保存读回一致；见`migration/rim-armature-propagation-acceptance.json`。仅覆盖此样件候选对，不代表任意输入或DS。


统一源码进程入口现为`python clients/entrypoint.py <command> ...`，支持`service`、`panel`、`model`、`cli`、`configure`，各子命令的参数由原模块处理。可先用`python clients/entrypoint.py model --help`查询。它是后续PyInstaller入口，尚未交付EXE；CAA仍待切换到该入口。启动器必须显式传资源和可写位置，不依赖启动cwd。

## 独立构建与路径布局

运行 `build.cmd --output <新目录>` 安装固定版本构建依赖并生成 PyInstaller 目录包；构建机使用本仓 `.venv`，目标机无需 Python。加 `--with-native` 才会从当前源码重新构建 CAA，不接受旧 DLL 路径混入新协议。加 `--zip` 可归档清单列出的文件。构建不会连接或启动 CATIA。

冻结包入口是 `ai-cad.exe`，通过 service/panel/model/cli/configure/check 子命令使用现有服务契约。固定 JSON 由包资源 API 读取；工作流部署到 config/workflows，输入位置放在 config/workflows.json；运行输出由 service --workspace 指定。执行清单覆盖 EXE、_internal 和可选 native 产物，外置流程及规则由任务流程签名单独约束。详见 [交付使用说明](clients/PACKAGE_README.md)。

源码开发入口继续用于开发调试；交付包不再生成安装 venv 的 install.bat，也不通过 python.exe 启动面板。当前冻结包的启动验证与真实 CAD/插件验收分别记录，不能相互替代。


面板新增设计输入文件和任务输出目录选择。输入位置仅覆盖当前任务登记资产，哈希、单位和对象绑定保持原值；宿主活动文档仍只用于会话绑定。产物写入所选目录下的独立ai-cad-任务ID子目录；留空继续使用服务工作区。任务记录持有runtime_root，查询、恢复、报告和展示统一定位；模型上下文不携带输出路径。此变更已通过服务契约测试，尚未完成新界面/真实CAD验收。旧任务记录只读保留，不用新服务续跑；自然语言交互仍待接入。


## 安装维护与日常插件入口（源码已实现，配套冻结待验收）

无参数运行统一入口打开安装维护窗口。安装把发行清单内完整产品复制到用户程序目录，配置持久installation.json和独立CATEnv；Key使用当前用户DPAPI保存。源码目录不当作发行包安装。安装时不启动设计服务，窗口关闭也不退出既有服务。

日常使用配置过的标准V5，点击方向盘插件。插件执行`ai-cad.exe launch --installation <登记文件> --pid <宿主> --document <已保存文档>`；启动器在进程锁内发现并认证当前安装的服务，必要时启动服务，再打开原任务面板。CATEnv只记录稳定产品入口及安装登记，不绑定临时端口或connection.json。忙碌维护、版本不符、活进程无响应均拒绝盲目重启。

`clients/installation.py`负责部署、DPAPI、服务发现和按清单卸载；`clients/setup.py`负责维护界面和启动配置校验；服务与CAD状态归属不变。维护窗口提供安装、模型配置、正常停止和卸载。卸载从原发行包执行，关闭宿主并正常停止服务后，只删除未修改登记文件及专用入口，保留业务文件、改动文件及运行证据。升级目前卸载后重装。无CAA包明确标记插件未安装，临时客户端可走同一launch协议，不等同插件验收。

旧的“安装窗口配置并启动服务”和关闭窗口退出服务路径已移除，新CAA源码需要配套重编译，不能混用旧DLL。详细客户步骤见[交付说明](clients/PACKAGE_README.md)。当前已形成72b6260对应的R1冻结包：离线HTTP、实际安装API/服务复用/正常退出/卸载通过，维护窗口布局已读屏；证据见migration/installer-package-20261209.json。GUI安装操作、插件加载或真实CAD仍待验收。

默认输出已改为主输入旁AI_CAD_Output：多个登记输入时需选择primary_input，单输入自动采用；无外部输入的机制夹具仍使用服务工作区。显式输出目录优先。运行目录下stages/stage-NN/index.json按确认出口归集原产物与报告引用，每次命令后刷新revision；权威状态仍为state.json，不复制零件或把旧索引作为确认依据。此更新未进入先前两包。

阶段待确认或完成后，可勾选“修改当前任务”并用自然语言提出单参数变更；服务记录user_change原因，不伪造检查失败。接受后沿用执行器回退与确认失效规则，重新检查并等待新报告确认；取消勾选才生成新任务提案。技术错误/输入缺失不走设计改参。已通过替身模型与HTTP契约测试，真实GUI/CAD及统一冻结验收待完成。


## 产品程序与一键构建边界

启动设置、独立CATEnv配置、插件面板在clients；服务、提案、执行器、阶段报告和CAD操作在src/ai_cad；模型指令在skills。它们均为产品代码，源码入口可独立运行与测试，不依赖打包时生成界面或流程逻辑。

build.cmd是唯一一键构建入口：缺少.venv时用构建机Python创建，安装运行及构建依赖、项目，再调用tools/build_steering_package.py。构建器只负责编译/冻结、文件白名单、资源部署布局、清单、自检和ZIP；--with-native请求匹配CAA构建，缺工具链失败，不偷偷用旧DLL或另一套绘制流程替代。构建机仍需Python及可选CAA工具链，目标运行机无需Python。

维护窗口可请求空闲服务正常退出，忙碌时拒绝；关闭维护窗口不退出服务。此前试用版本关闭窗口退出服务的行为已被安装/日常入口分离替代，关闭CATIA不由维护操作代办。2026-12-08源码及冻结启动窗口已实际读屏，源码任务面板布局也已检查；冻结资源、HTTP及ZIP校验通过，完整插件和真实CAD交付验收仍待完成。

一键构建当前依据为migration/installer-package-20261209.json：12月9日安装维护版及R1均自动生成目录和ZIP，未手动改名。12月8日WinError 5的失败事实保留于migration/user-startup-package-20261208.json，但不再作为当前必现阻塞；根因仍未确定。现有维护包未包含原生插件，不能证明插件安装或真实CAD链路，含插件版本必须使用--with-native从配套源码构建。


## 工程检查缺项报告

能力目录的engineering_checks登记知识树Q01–Q08，工作流按ID声明范围。运行状态、服务reports和阶段index.json均带出逐项来源、判据文本、缺口及下一动作，绑定当前revision。当前八项仍待实现，actual和pass_rate为空；技术构造完成不改变DS未评估状态。该清单不是完整客户Checklist，也未批准任何业务判据。后续实际测量和判定按项接入现有checks与CAD执行端，不新增独立检查服务。


安装窗口默认只需选择标准CATIA根目录（如D:/catia，或其win_b64）。含插件安装包会匹配该安装的标准CATIA环境文件，并从中继承用户设置目录；高级选项仅用于覆盖或解决多环境歧义，不要求普通用户重复选择。模型配置随首次安装保存，单独保存配置只在安装成功后可用。
