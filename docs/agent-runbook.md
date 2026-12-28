Warning: truncated output (original token count: 14016)
Total output lines: 456

# AI CAD 2.0 开发与复测手册

本手册供接续开发的 Agent 和工程人员使用。先读[仓库约定](../AGENTS.md)，再对照[实施记录](progress.md)与当前工作树，确定本次任务的起点。下面的路径与命令均以新版工作树根目录为起点。

## 工程边界与实现位置

产品仓分支 `v2/develop`，独立工作树 `D:\ai_cad_2.0`。基线来自 `8edcfba`，只继承配置保护约定和 Git 历史。旧版本仅用于测试对照。新版本独立安装、运行和验收。

```text
clients/
  cli/                      离线装配检查
  caa/                      标准 V5 插件入口边界，待实现
  panel/                    任务状态查询函数，图形界面待实现
src/ai_cad/
  bootstrap/                静态装配工具实现、知识版本和任务权限
  application/              接纳任务、限制权限、管理重审及本地阶段报告
  contracts/
    tool.py                 模型可请求的能力、读写范围与检查约定
    plan.py                 工具请求格式
    parameter.py            任务参数及来源解析
    study.py                同源候选可变项、面积约束与偏好
    node.py、state.py        节点调用契约与图状态
  agent/nodes/              决策节点，提出请求、澄清或结束
  workflow/nodes/           操作、评价、候选比较与人工审阅节点
  workflow/dynamic/         校验依赖和参数，按前序读数执行计划
  runtime/
    graph.py                组合父子图，统一调度与路由
    checkpoint.py           持久等待、重连和回放
  core/
    catalog.py              静态绑定及当前任务可见的能力清单
    executor.py             核验授权、执行操作和核对实际效果
    journal.py              会话占用、任务记录与调用回执
  operators/geometry/       边界观察、闭环排序、构造前置条件及边界读回核对
  backends/
    model/                  模型适配边界
    knowledge/              按主题和版本查询已装配的工程依据
    catia/                  标准 V5 绑定、观察与测距、隔离副本构造与保存读回
  domain/steering_wheel/    原始面、修复面与发泡设计面身份
skills/cad_design/           唯一通用 CAD Skill 草案
tests/                      架构约束、控制行为与后续工程验证
packaging/                  产品构建边界，待实现
runs/                       本地证据和缓存，Git 忽略
```

客户端 → Controller → 共享图运行时 → 能力执行器 → 后端。模型节点只提交结构化请求，工程节点通过受控接口取得证据。CAD 后端向上提供观察、构造、测量和工作区操作，向下由适配层串行调用 COM 或 CAA。图状态不保存宿主对象。静态注入取代动态插件发现。每次运行只有一个调度者，禁止导入原产品模块、调用旧 HTTP 服务或把旧 Runtime 包进节点。

## 模型如何选择工程能力

Controller 和模型读取同一份任务能力清单。模型只能看到授权范围内的工具。查询结果分别列出是否登记、当前能否执行、已有实测记录及调用契约。环境变化后执行器会在下发前重新检查。节点负责调度，与公开工具各自命名。

新增工程操作时，先明确输入引用、单位、输出、可修改范围和结果检查。在 `operators/` 维护工程约束，在 `backends/` 实现宿主调用，再由 `bootstrap/` 绑定实现和 Tool。通用操作节点可复用，新节点只在需要独立评价、等待或恢复时增加。知识依据由装配层限定项目、阶段和版本，模型只提交主题。

当前可执行单项请求、带类型引用的只读计划和已登记的只读工序。动态计划与冻结工序共用工程子图，执行前整体验证，消费前核对实际返回值。P4 在试算装配中接受一条有依赖的写入链。装配必须显式登记允许参与计划试算的工具，授权范围由任务和装配共同限定。阶段之间通过已核验的产物标识传递候选。普通回调无法发布为工作流。

## 本地复现

在工作树根目录使用 Windows x64 Python 3.13。依赖按锁文件安装。以下命令仅检查架构，使用静态替身，无需打开 CATIA、模型或任何产品服务。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py313.lock
.\.venv\Scripts\python.exe -m pip check
$env:PYTHONPATH = (Resolve-Path .\src).Path
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B -m tools.evaluation.offline_graph
```

默认装配只读。离线回归包含使用文件替身的受控试算、中断核对和等待确认。运行 `.\.venv\Scripts\python.exe -B tests/replay_runtime.py` 可与 [三组回放](p1-evidence.json) 对照。标准 V5 已在受控折面副本执行原生构造，真实模型调用仍待验证。阶段记录见 [进度](progress.md)。正式环境纯本地，禁止自动读取其他目录的配置。参见 [开发约定](../AGENTS.md)。

## 受控几何复现

仅在已核对的唯一标准 V5 中运行。用实际进程号和程序绝对路径设置 `$hostId`、`$hostExe`。第一条命令只创建新的解析测试件并关闭它，用输出的 CATPart 路径设置 `$sheet`。已有测试件可直接运行第二条命令。由工程师核对独立读数，详见 [P2.3 记录](progress.md)。

```powershell
.\.venv\Scripts\python.exe -B -m tools.evaluation.sheet --pid $hostId --exe $hostExe
.\.venv\Scripts\python.exe -B -m tools.evaluation.observe_sheet $sheet --pid $hostId --exe $hostExe
```

评价端指定几何角色和操作顺序。模型可见的是本次授权的角色和能力契约，文件位置由本地装配提供。可在指定的几何集合内递归匹配特征名，并用任务给定的面积、面心区间区分候选。几何条件需有适用依据，受控件的尺寸仅用于评价。

复核同名曲面时，以同样的宿主参数调用 `tools.evaluation.sheet` 并加 `--variant` 生成独立变体。将原测试件、变体路径分别设为 `$sheet`、`$variant`，再执行以下命令。

```powershell
.\.venv\Scripts\python.exe -B -m tools.evaluation.verify_roles $sheet $variant --pid $hostId --exe $hostExe
```

结果写入本地 `runs/p2-evaluation/binding-*/bindings.json`，记录候选引用、集合层级、测量值、条件差异和拒绝原因。改名复用以内容版本不变为前提。

复核三类证据的组合时，使用基础折面分别运行受控修复与镜像查询。工具按任务的规则版本读取原文和检查需求，核对实际自由边及可用工具，列出尚缺的证据。试验条件只在评价端使用。

```powershell
.\.venv\Scripts\python.exe -B -m tools.evaluation.compare_purposes $sheet --pid $hostId --exe $hostExe
```

两份记录分别写入本地 `runs/p2-evaluation/purpose-*/repair.json` 和 `mirror.json`。查看末项观察的 `knowledge`、`edge`、`checks` 和 `missing` 可复核原文、对象、检查能力及缺项。

## 本地模型的只读评测

在工作树根目录设置前文的 PYTHONPATH。模型服务需提供兼容的对话接口和 JSON 对象输出。给出本机服务基础地址和实际模型名即可，下面的端口仅为示例。

```powershell
.\.venv\Scripts\python.exe -B -m tools.evaluation.model_cases --local-url http://127.0.0.1:11434/v1 --model $modelName
```

同一份 `skills/cad_design/SKILL.md` 处理测距、疑似缺面和保留镜像端部。默认运行三个合成场景，可用 `--case distance`、`--case repair` 或 `--case mirror` 单独运行。评测只发布只读工具，报告存入 `runs/model-evaluation/`。请分别核对模型实际调用、说明中的测量依据与未知条件。协议字段通过只能证明请求及结果满足本例的检查，不代表客户数模已验收。

产品入口限制为回环地址。开发评测中的公网选项独立于产品装配，默认关闭。需获得适用于具体内容与目的地的授权后使用。仓库不携带模型凭据。

## 只读计划与工序回放

以同一受控折面运行下列两条命令。第一条由评价端一次给出计划。第二条只请求 `sheet.inspect`，执行器按登记的固定版本展开。两次均执行拓扑查询、间距测量和相接面测量，测试将核对实际决策次数和消耗的预算。

```powershell
.\.venv\Scripts\python.exe -B -m tools.evaluation.observe_sheet $sheet --pid $hostId --exe $hostExe --mode dynamic
.\.venv\Scripts\python.exe -B -m tools.evaluation.observe_sheet $sheet --pid $hostId --exe $hostExe --mode workflow
```

计划的每一项声明唯一的 `id`、已授权的 `tool`、`args` 和待核对的输出字段 `expect`。引用格式为 `{"from":"A","field":"gap"}`，来源字段和下游输入要声明一致的类型与单位。数值也可通过 `{"parameter":"span"}` 引用应用创建任务时登记的参数。单项、动态计划与登记工序都检查声明的数值字段。例子见 [计划测试](../tests/test_plans.py) 和 [参数测试](../tests/test_parameters.py)。

[Parameter](../src/ai_cad/contracts/parameter.py) 绑定输入版本、实际消费工具、字段与单位。应用负责提供可信的指定者、授权和读数记录。模型只能选用已有引用，历史值仅供查看。执行端依据任务快照重新计算，保留取值依据与试算标记。依据明细留在本地观察记录内，参与报告指纹计算。试算写入中的尺寸必须使用按消费字段登记的任务参数。前序实测值可以用于只读计算，尚不能直接作为写入尺寸。

## 反馈与计划调整

检索结果、证据汇总可以分别声明继续执行所需的返回值。运行中出现规则冲突、依据不足或工具不可用时，工程子图中止余下操作。父图收到具体位置、原因和未执行项。新计划须重新校验，先前跳过的步骤没有可用结果。需要工程师作决定时，模型可返回 `clarify`。当前只读任务停止并记录问题，澄清后需用更新的依据创建新任务。

在仓库根目录按前文设置 Python 环境后，可运行同一目标的三种对照。第一条使用固定决策替身，第二条使用已启动的本地模型，需将示例端口与模型名换成实际值。

```powershell
.\.venv\Scripts\python.exe -B -m tests.test_feedback
.\.venv\Scripts\python.exe -B -m tools.evaluation.feedback --local-url http://127.0.0.1:11434/v1 --model YOUR_MODEL
```

在 `runs/model-evaluation/<本次目录>/feedback.json` 查看真实调用顺序、工具结果、已跳过操作及后续请求。`protocol_pass` 只核对调用和停止行为，`revision_recorded` 单独记录原计划是否出现可对照的变化。需要结合问题及解释原文判断设计理由是否充分。两条命令均使用合成几何。

## 标准 V5 受控构造

[评价入口](../tools/evaluation/construct_sheet.py) 仅接受本机 P2 已固定哈希的只读折面。以下命令复用前文核对的唯一标准 V5 会话，分别验证关联提取与连接、单一闭环填充、按计划外推后分割，以及失效边界的拒绝。每次在新目录创建候选，结束时关闭本次已保存的文档。原件、历史候选和其他打开的文档不参与改参。

```powershell
$sheet = '.\runs\p2-evaluation\sheet-96a0ecea73c0425e8764861844df75fa.CATPart'
.\.venv\Scripts\python.exe -B -m tools.evaluation.construct_sheet $sheet --pid $hostId --exe $hostExe
.\.venv\Scripts\python.exe -B -m tools.evaluation.construct_sheet $sheet --pid $hostId --exe $hostExe --fill
.\.venv\Scripts\python.exe -B -m tools.evaluation.construct_sheet $sheet --pid $hostId --exe $hostExe --extension
.\.venv\Scripts\python.exe -B -m tools.evaluation.construct_sheet $sheet --pid $hostId --exe $hostExe --stale-edge
```

[试算装配](../src/ai_cad/bootstrap/construction.py) 限定可用角色和被保护的面。执行器登记调用后，[工作区](../src/ai_cad/backends/catia/workspace.py) 为每项操作创建独立副本。上下游通过产物标识和已核验的回执衔接。发生中断时应先核对该运行的调用记录、文件和读回证据。证据不足时保持隔离，禁止直接重复试算。

结果位于 `runs/p4-evaluation/<本次目录>/readback.json`。验收时同时查看面积、面心、边界或共享边、特征类型和上游文件版本。填充案例使用完整平面的外轮廓，当前只核对位置，不评价切向连续性。

外推试验只在合成折面上登记 5 mm 长度和 ZX 基准面正向。评价端在读到边界后一次提交外推与分割，分割参数 `{"from":"extend","field":"artifact"}` 引用实际外推件。执行器需要核对本次任务的回执、文档和文件版本。没有有效引用时，查看报告中的 `state.refusal`、`effect_claims` 和 `candidates`，确认首个依赖点已拒绝且没有登记写入或创建候选。只读模型装配仍不能获得试算权限。

### 断边与错位回归

在已核对的标准 V5 中，用 `python -B -m tools.evaluation.repair_frame --pid $hostId --exe $hostExe` 创建独立的合成框架并运行测试。使用上文的 2.0 虚拟环境。试件在四条支撑面之间留出矩形空区，另设一张同面积的平行参考面。第一次按参考面填充后，检查器以受保护支撑边为准，在重开件上测量端点和中点的偏差。随后故意漏选一边，验证 `cad.boundary` 返回断点并阻止填充。受控决策脚本依据断点补查，重新闭合后从原输入另建副本。

在同一份 `readback.json` 中核对两次填充的 `parent_version`、`readback.seam` 及断边记录的 `feedback.skipped`。本例通过已知支撑面和定位点定义检查位置。采样检查仅证明这些位置符合试验限值，切向连续性及全边最大偏差另行评价。

### 在同一基线上比较试算结果

`Task.study` 可登记一项 `AreaStudy`，固定操作、曲面、唯一可变的数值参数、规则来源和面积上下限。将 `preference` 设为 `maximize` 或 `minimize` 时，工程评价节点对合格候选的重开实测面积进行比较。存在多个合格结果但未声明偏好、最佳结果并列、证据不足或没有可行候选时，任务保留差异并停止。比较期间只开放一项独立构造，换边或改动其他固定参数会在派发前被拒绝。

在标准 V5 受控折面环境下运行 `python -B -m tools.evaluation.compare_sheet $sheet --pid $hostId --exe $hostExe`。评价脚本使用自动测试身份确认合成试件。上层通过 `Controller.selected(run)` 获取已确认候选的标识、版本、测量及试验标记。确认前和取用时均核对回执与文件。其他候选留作审阅证据。

### 重试和时间预算

每个修补任务对应一个目标。首次构造后最多重试三次。几何检查失败和试算面积越界都写入 `failed_attempt`，换方法、改值或新建副本沿用该任务的失败次数。相同已失败试算再次提交时，执行器在创建副本前停止。边界补查和查询既有回执不计作建模重试。

可通过 `Task.deadline_unix` 传入绝对截止时间。超时后停止派发新动作，保留已发出操作的核对路径。正在进行的宿主调用会等待返回。将 `--infeasible` 追加到上述比较命令，检查连续四次越界后的状态和报告。

### 中断后的核对顺序

使用 `python -B -m tools.evaluation.reconcile_sheet $sheet --pid $hostId --exe $hostExe` 在受控试件验证错误绑定、关闭副本后丢失回执及构造前中断。注入位置在 CAD 适配器，标准 V5 持续运行。可用 `--fault host`、`--fault document`、`--fault saved`、`--fault before` 分别运行。

调用登记已存在时只核对结果。若候选已保存、关闭并留下 `*.saved.json`，工程端先验证调用、来源和候选版本，再只读重开复测并补齐回执。保存证据不全、文件改变或绑定不一致时，保留待核对的记录并隔离对应工作区。请勿通过重新提交任务代替核对。

### 阶段报告和按意见重审

完成试算后，`Controller.report_path(run)` 返回与候选 CATPart 同目录的中文 HTML。报告按任务、轮次及审阅状态分别保留。首页给出规则、候选变化、测量值、意见与待核实项。展开可复核每项操作的取值依据、读回及拒绝原因，同名 JSON 供程序使用。构造前被拒绝的任务仅在任务库中留痕。

`confirm` 接受或终止当前审阅。若需要修改，调用 `revise` 并提交本轮 `wait_id`、`report_id`、审阅身份和意见。新一轮从相同输入出发，使用原有权限、规则、可用参数和剩余预算。旧候选保留记录，禁止作为新一轮父件。批准和交接时检查当前报告及对应文件。用 `--revise` 运行前述比较命令可验证这一过程。该用例采用测试决策和自动审阅身份。

## 按项目复测开口观察

首个受控用例使用进度记录中的合成框架和补面结果。将两条路径分别赋给 `$frame` 与 `$reference`，按受控几何复现一节核对标准 V5 宿主。每次使用独立目录，先冻结版本，再按项目执行。命令执行失败时保留目录核对原因。

```powershell
$folder = "runs/p5-evaluation/" + [Guid]::NewGuid().ToString("N")
$py = '.\.venv\Scripts\python.exe'
& $py -B -m tools.evaluation.frame_release $folder $frame $reference
if ($LASTEXITCODE) { throw '核对受控输入' }
$pin = & $py -B -m tools.evaluation.project freeze $folder
if ($LASTEXITCODE) { throw '冻结失败' }
& $py -B -m tools.evaluation.project observe $folder --project controlled-frame --pin $pin --pid $hostId --exe $hostExe
if ($LASTEXITCODE) { throw '核对任务与观察结果' }
```

`frame_release` 只接收已记录的合成对照件。其他项目由评价人员编制 `release.json`，登记项目、同源族、分组、只读输入、对象角色、知识审核记录和模型配置。将放行副本置于 `inputs`，评价用的原件置于 `answers`。核对角色名称和规则正文没有提示答案，评测入口只能检查登记范围、版本与调用记录。模型配置中 `control` 用于测试协议，`local` 需要回环地址、模型名与部署版本，实际模型版本由部署方核实。

复核 `observations/<批次>/summary.json` 中的检索记录、支撑面和候选闭环。观察完成只说明取得了几何证据。评价人员应单独判断开口用途。只有同一冻结版本下的本地模型完成开发组观察后，才可在独立放行时对留出项目追加 `--unseal`。解封记录先于观察落盘，中断后保留该记录。

### 逐区核对缺陷和改动

未指定区域时，按单一用途处理唯一闭环。多区域任务在 `release.json` 的 `zones` 下按用例编号登记区域主题和支撑面角色列表，如 `{"frame":{"boundary.A":["west","east","south","north"]}}`。冻结时核对各角色已放行。程序先在全体支撑面上找闭环，再按支撑面归属查找唯一适用的区域主题。跨区、归属重叠或依据不足时提交审阅。未解析的拓扑可能影响其他区域，当前会暂停该件所有闭环的用途判定。

区域规则明确要求表面连续（`continuous_skin_required`）或保留开口（`preserve_openings`）时，程序才给出对应判断。判断只用于观察。运行 `python -B -m tools.evaluation.zone_release --pid $hostId --exe $hostExe` 生成合成件并只读复测。评价端按构造坐标预先建立独立标注，结果见本次目录的 `answers/regions.json`。完好面无报警仅表示观察未触发缺陷判断。

评价方独立运行 `python -B -m tools.evaluation.regions summary.json annotations.json measurements.json regions.json`。两份评价输入按项目与冻结版本提供 project、pin 和 cases。每条记录绑定 case、input_version。标注包含 review_ref 和 regions，区域填写 id、edges、label、editable，类别为 defect、healthy、intentional、insufficient。改动记录填写 run、evidence、checked 和 changed，后两项为已检查和实际发生改动的区域编号列表。评价方须核实检查覆盖范围，写入任务需提供候选和原件的独立测量。观察摘要和评价输入的摘要值随结果保存。

工程判断与评价标注分开保管。区域命中按同版本边集合比对，错位同时记录漏检和未匹配报警。未测区域保持待核，误修或越界使整个用例失败。输出仅评价识别和改动，后续仍需核对修复质量。

### 保护面边界复测

在已绑定的标准 V5 下运行前述 `tools.evaluation.repair_frame` 受控框架流程。检查每轮 `cad.fill` 的 `readback.protected_regions`，按角色读取面数、边数、未解析归属及差异项。结合 `before_save.protected` 和 `readback.protected` 复核原始读数。几何比较按同一特征及子元素标识进行，忽略遍历顺序和边的方向。标识改变时需核实拓扑，采样相同只证明已测位置一致。检查范围由任务保护角色决定，需另行判断未登记区域及采样点之间的造型。

### 补面后的截面求交

在前述合成框架 `tools.evaluation.repair_frame` 命令中加 `--section`。已通过检查的补面进入同一任务下的截面副本。构造入口 `construction(workspace, station=...)` 接受经授权的坐标轴、正偏置距离、预期截线长度、容差和来源。任务仅选择已登记的截面角色，并传递通过检查的补面引用。适用于单条可测截线，交线位置和数量须符合试验前提。

在报告的截线长度和读回记录中核对平面位置、长度误差和三点重开偏差。逐区保护检查包含上游补面和原有保护面。当前合成框架长 40 mm、宽 20 mm，故截取 X = 20 mm 中间位置，预期长度 20 mm。试验容差仅用于该合成几何。

### 已授权区域的选择性补面

在标准 V5 中运行 `python -B -m tools.evaluation.zone_repair runs/p5-evaluation/0770932b2bca495b86473e9e3d7a7905 --pid $hostId --exe $hostExe`。复测脚本只接受本次开发组的合成输入登记，输出独立目录。输入和标注保存在本地运行区，首次检出源码的环境缺少该组数据时先复核资料来源。其他区域配置须另行审核。

`ZoneRule` 绑定可修改主题、支撑面分区、知识版本、试验依据及接缝限值。补面边来自当前输入完整拓扑。授权主题必须唯一对应一个有连续性要求的缺面，并通过闭环检查。构造前再次核对边界，所有原输入角色均受保护。

复核 `independent.json`。评价端单独打开只读原件及候选，核对原有特征、保护面、唯一新增面与预先标注边界的对应关系。接缝偏差详见同目录阶段报告。默认复测止于新增填充面。追加 `--stitch` 后，同一任务将通过检查的填充候选复制到新的工作副本。区域缝合工具 `cad.stitch` 仅在已登记区域、任务明确放行时可用，核对父件回执及接缝来源。当前适用范围为一个填充面和各自只有一张面的支撑特征。

复核最终 CATPart 中的 Join 特征。工具关闭简化以保留面间边界，按面积及重心核对各面身份，检查每条接缝是否由填充面和预期支撑面共同拥有。面身份不唯一、接缝缺失或采样超限均不能通过。独立评价另查总面积、共享边、原有对象和保护区。该检查只覆盖位置采样及拓扑连接，相切和曲率连续性须另测。

## 跨项目统计与案例留存

在前述冻结版评测之后运行 `python -B -m tools.evaluation.statistics $folder $output --pin $pin --partition development --batch $summary $labels $changes $logs`。每个项目提供一组 `--batch`，四个文件均相对冻结目录。两个评价文件缺失时用两个短横线占位，缺日志也用单个短横线。明确指定同一版本、同一分组，每个项目只收一次。工具核对任务明细并按独立标注和测量重新计算识别与改动结果。未观察的已放行用例计入未决，无读数的耗时保持空值。

人工介入日志按 pin、project 和 cases 登记。每个用例包含 case、run、input_version、review_ref 和 events。每项事件含 kind 和 reason。阶段确认用 stage_confirmation，业务澄清用 business_clarification，代选对象、指定答案和指定步骤分别用 geometry_selection、specified_answer 和 specified_sequence。后三类用例在 directed_cases 单列。缺失日志记为 unrecorded。总计包含所有已放行用例，各分类统计以涉及该类的整件为单位。同件多类时耗时与件数不可跨类相加。区域标注可填写 category 细分缺陷，缺省使用标签。观察统计与自动修复验收分别判定。

用 `python -B -m tools.evaluation.retain $folder $trial --pin $pin --case frame` 整理合成开发用例。程序核对输入版本、任务报告指纹及来源，仅在本地 `runs/pending-cases` 新建待审记录。保存尝试过的操作、检查条件与失败原因，省略操作参数和几何引用。冻结版本用于限定来源和核对检索快照，试算的实际代码版本需查对应任务记录。待审目录不在模型检索范围内。留出组和未确认来源不可通过此入口入队。

## 跨用途对照

使用 P5 开发基线提交 `b072625` 和已登记多区域合成输入，在工作树根目录运行下列只读对照。脚本在 `tools/transfer`，独立核对原应用、评测工具、图、依赖、Skill、模型配置、输入及能力版本。若产品已变更，需从记录的提交复现原评测。后续扩展另设版本和独立用例。

```powershell
.\.venv\Scripts\python.exe -B -m tools.transfer.purpose runs/p5-evaluation/0770932b2bca495b86473e9e3d7a7905 --pid $hostId --exe $hostExe
```

工具按同一输入分别记录修复任务、原知识下的半模任务和补充受控条件后的半模任务。对照的前两项使用完全相同的能力目录，第三项仅更换知识绑定。先读 `comparison.json`，再从各任务的 JSON 复核规则原文、作用区域和边界引用。该控制组预设检索主题，结论由独立评价程序判读。记录用于检查证据是否充分，不能计入真实模型自主决策成功数。

### P6.2 复测半模候选边界

在独立环境中按前文核对标准 V5 进程后，执行 `python -B -m tools.transfer.half --pid <PID> --exe <CNEXT完整路径>`。该命令新建一个旋转、平移后的合成件，保存并关闭该件，再只读观察八张面。复用已生成的只读试件时附加 `--input <本次试件的完整路径>`。结果位于本轮目录的 `readback.json`。试件生成工具和受控决策留在评测侧。

`evidence.half` 按任务绑定的两组左右基准确定朝左的法向和对称面位置，用面心和边界采样交叉核对。仅在 `foam.interface` 明确内侧辐条、外侧轮圈的关系后，才根据候选面距对称面的范围确定角色，并查找唯一重合自由边。检查 `left`、`right` 中的角色、边标识、中点和距离。改变基准顺序、边遍历方向或输入排列后，按设计方向核对结果。

当前只覆盖单面、直边和单一连接边。复杂曲面、跨对称面的对象、连接边多解及非对称例外需要另行判定。候选边界只供审阅，后续截断还需要明确保留侧、修改范围和保护对象。

### P6.3 左侧条带截断与重构

原有分割只接受零件原点基准面和已外推的父面，无法直接按旋转后的连接边定位截断面。新增三个单步试算操作…16 tokens truncated…辐条、关联轮圈、保留侧和保留长度的来源，并保护全部输入。只允许朝轮圈保留矩形条带。

在前述标准 V5 和独立 Python 环境中运行 `python -B -m tools.transfer.strip --pid <PID> --exe <CNEXT完整路径> --input <P6.2锁定试件> --retain 6`。另一组独立试算使用 `--retain 9`。验证入口锁定本地 `runs/p6-evaluation/4069dd9f275946c6aed1d7938759312a/half-392914198a92428ea17219419b6385f6.CATPart` 的摘要，尺寸和角色仅为合成试验条件。新的合成件需另立评价基线。

读取 `readback.json` 中最后三份回执。截断面位置由连接边到对称面的距离减去保留长度得到。向内外推至对称面后，检查截断处两片面的共享边，再连接轮圈并核对第二条共享边和镜像端自由边。逐项比较输入、上游副本和当前输出在保存前后的面、边、面积与边界采样。两次独立试算只能证明文件隔离。下一项用同一共用修复面派生已确认的骨架分支和发泡分支，再检查修改后的依赖与确认。

### P6.3 共用补面与分支确认

按标准 V5 绑定要求执行 `python -B -m tools.transfer.branches --pid <PID> --exe <CNEXT完整路径>`。仅用于新建合成缺面件。该试验使用同一应用记录目录，依次执行共用补面、骨架局部参考面提取与连接、两次发泡设计面截断与重构。每次审阅由 `automated-fixture-only` 在逐步核对面积和父版本后提交。

应用层通过 `Controller.release` 复核报告、最终模型和沿父引用回溯的中间回执。下游装配时传入 `upstream`，将上游任务、报告、产物和版本纳入策略指纹。创建、执行、确认及再次选取下游结果时，检查原确认与文件是否仍有效。这个绑定针对指定上游版本。上游发布新版本后仍需由调用方切换绑定，并重新评价受影响的分支。

在本次运行目录中查看 `isolation.json` 和各阶段的 `*-release.json`。骨架与两次发泡试算应指向同一补面确认。复查各回执的父版本、分支目录中实际文件摘要、已确认报告和审阅身份。发泡改参后，旧结果仅用于原试算的追溯。

### P6.4 已确认条带的实体试算

沿用创建 P6.3 共用补面试件的标准 V5 会话。在独立环境中执行 `python -B -m tools.transfer.solid --pid <PID> --exe <CNEXT完整路径> --folder <P6.3分支试验目录> --branch foam6 --thickness 3.5`。可将最后两项改为 `--branch foam9 --thickness 2.5`。试验目录须为本地 `runs/p6-evaluation` 内已完成隔离核对的合成件。上游程序、会话或确认发生变化时，先运行上一节重建基线。

运行时依次复核共用补面和指定分支的确认，从保存读回结果取得设计面、法向、对称面位置、条带跨度与宽度。加厚只允许单一空实体容器，镜像只处理已核对的本次加厚特征。镜像范围需要明确授权，存在非对称例外或尚未声明时不发布该操作。CATIA 本地自动化文档中的 ShapeFactory.AddNewThickSurface 和 AddNewMirror 分别对应两步。

检查新目录中 solids 下的中文报告和两个候选。对面最小距离由 CATIA 在相对的两组面之间测量，并用最近点距离及顶点跨度复核。镜像端检查结合端面中心位置、总体积、外表面积和外形范围，只适用于矩形条带。骨架到包覆面的工程间隙另行判定。

### P6.5 两分支共用输入换版

在标准 V5 中执行 `python -B -m tools.transfer.revision --pid <PID> --exe <CNEXT完整路径>`。一次创建包含两组候选边界的合成件，原件保持只读。试验控制程序选择对应的支撑边、关联轮圈和对称侧试验面，宽度由 10 mm 改为 12 mm。保留长度为 6 mm，实体试验厚度为 2.5 mm。所有值只适用于该合成布局。

应用层 Design 在同一文档的事件记录中按版本发布已确认结果。通过 Controller.provenance 核对文档、来源版本、上游确认和最终操作，发布时以调用者读到的版本作并发校验。重新打开后回放 SurfaceSet 的依赖变更。读取 current 可查看当前选择与待重评项，用 require 校验具体产物及确认。历史任务仍可追溯。调用端按待重评项启动工程步骤，发布本身不会改写 CAD。

在12 mm 组目录检查 pending.json 和 current.json，结合 comparison.json 确认原件保持版本，补面换版使两个分支失效。逐份核对新报告与父版本。第二轮对每个新等待点先提交旧报告标识，必须收到过期确认拒绝且仍在等待，随后才用新的自动化确认继续。

## G3 关联基准复测

在新版工作区沿用标准 V5 会话检查，执行 `python -B -m tools.transfer.basis --pid <PID> --exe <CNEXT完整路径> --folder runs/p7-evaluation/g3-basis`。目录内三份只读文件 design.CATPart、reference.CATPart 和 results.json 的 SHA-256 见 tools/transfer/basis.py。分别是已聚合的 B00 输入、历史对称面件和测量记录。将三者保持关闭，避免 CATIA 同标识冲突。每轮在新目录生成两个独立副本。执行中断先核对已保存记录及回执。

G3 的特征点按 1 与 3、2 与 4 配对，正方向取 +Y。该绑定仅在评测入口定义。src/ai_cad/bootstrap/symmetry.py 组装一次只读观察和两次单独授权的试算。首个候选保留点对连线和中点，第二个沿用其回执构造中点连线与关联平面。operators/geometry/symmetry.py 的 1e-6 mm 位置限和 1e-8 单位方向向量差沿用历史基准的一致性口径。成功重开后才测量对照件。查看 comparison.json 的父项、位置残差、法向差和检查范围，readback.json 保留调度证据。

## 关联辅助面与父项平移复测

标准 V5 绑定方式沿用上一节。在新版工作区运行 `python -B -m tools.transfer.associativity --pid <PID> --exe <CNEXT完整路径> --case editable`，再单独运行 `--case g3`。试验使用同一组观察、中点、对称面与偏置面能力，分别保存三份候选。每次均在 runs/p7-evaluation 下建立独立目录。

editable 新建可编辑点和轴线，仅在最终产物的新副本中平移四点和管柱两端点。检查重开后中点、对称面与偏置面是否同步移动，核对父项、偏置和原候选摘要。g3 只从已锁定的 design.CATPart 起跑。负号表示沿约定法向的反向，取值依据为 0027 历史试验以及旧版 G3 选侧记录。两组有符号距离均以 trial 绑定，禁止外推为其他设计输入的默认值。

## A 面极值与法向投影复测

按上一节命令分别使用 `--case near` 和 `--case far`。两次均从同一 G3 聚合输入建基准，试验偏置分别为 −300 mm 和 −311.38823782526526 mm。前者来自历史 0027 样件，后者复用历史 G3 定向极值试验的位置。两者只用于测试。执行端从已验证的偏置面读取方向，在当前 A 面上求极值，独立测量面间距离，再保留与该距离一致的唯一位置。并列或缺失时保留检查失败候选，停止构造距离线。

复核各运行目录中 readback.json 的四份回执及 components 目录中的同名模型，逐一检查 parent_version、version 和文件摘要。在末项 readback 核对 candidate_gaps_mm、surface_point_mm、line_length_mm 和 minimum_distance_mm。投影线与独立测量允许差为 1e-5 mm，两个位置的最近点应重合，长度增量应等于辅助面外移量。检查报告和模型同目录。

## 局部原点与轴系复测

沿用 A 面投影试验的启动方式，分别指定 `--case near_frame` 和 `--case far_frame`。两轮在同一绑定的聚合输入上各自重建六份候选。核对末两次操作 cad.local_origin、cad.local_axes 的父版本，再比较 components 目录中的阶段报告和 readback.json。

九点极值位于局部负 Y。法线以本次最近点为起点，向两侧各延伸该点至对称面的垂直距离。当前 G3 工序允许用该法线与管柱线构造异面直线辅助平面。辅助平面与对称面相交后，取交线和 A 面的唯一交点为原点。以对称面法向确定 Y，按最近点在管柱轴线上的投影相对原点的正负定向 Z，原生轴系计算 X。检查原点对三项支撑的距离、轴系对原点的偏差、实际父引用、轴向和右手正交性。交点不唯一时停止，禁止默认选择首个顶点。

## 连续半圈复测

使用上一节入口指定 `--case near_rim`，如需更换辅助面试验位置可另行指定 `--case far_rim`。从聚合输入开始，末项 cad.half_rim 使用同一次运行的轴系副本。先核对坐标系、A 面和九点位置，再将每条边的两端与中间采样点转换到局部坐标。当前路线要求半圈在负 Y 侧，三个采样点沿局部 X 单调，首末端分别在 X 的负侧和正侧并落在对称面附近。按既有技术读回口径，端点与对称面、九点与边的距离限为 0.001 mm。连接两边时要求端点坐标一致，不跨断口连接。

按局部 X 方向遍历连通路径，要求候选经过实测九点。按采样点相对九点的最大轴向偏差择小，并列时停止。该方法适用于近似等轴向高度的半圈，采样无法证明边内处处单调。多重提取采用本次 A 面的有界拓扑引用，关闭传播和三种阈值开关。检查末项 readback 中的方向、约束数、源边总长与实际弧长、九点距离。对照历史件时只在生成后比较边的几何，标识仅在对应输入版本中使用。

## 轮圈站位复测

使用同一入口指定 `--case near_stations` 或 `--case far_stations`。先检查半圈两端是否已到对称面附近。cad.rim_crossings 分别试探两端的外推量，核对半程和全程的局部 Y 投影。cad.rim_stations 在两端外推曲线各自的端部寻找 Y 为零的位置，在原曲线上寻找 X 为零且 Y 为负的位置。端部八分之一仅用于限定数值搜索区间。重开后核对三个点的支撑、局部投影残差和沿原半圈从十二点侧起算的弧长。

《方向盘设计流程》V1.1 第 17 页图 2-a 按轮廓连续性区分取值。若输入为整体连续半圈，按外推前总弧长从十二点和六点各向内取 15%，从九点向两侧各取 20%。三段轮廓的端段 60%、中段两侧各 30% 分别以所属段为基准。识别轮廓类型时看连续区域，不能按拓扑边数选择。

## 整体连续半圈分割复测

使用上述入口指定 `--case near_trim` 或 `--case far_trim`。两者只改变上游辅助面试验位置。测试计划按 ROUTE 顺序引用本次上一步的产物，每个写操作在独立副本上执行。cad.rim_trim 先读回上游三站位，按图 2-a 的整体规则从实测站位量弧长。若任意两个相邻切口没有留出足够间隔，停止构造。

四个切点均落在外推前的定向半圈上。十二点和六点分别在对应外推曲线上分割，保留越界端。九点用两个切点保留中间一段。重开后检查切点至原曲线距离、切口比例、三条曲线的有序端点与弧长。报告列出所用规则、弧长基准、切口位置及实测偏差。若上游实际为三个独立区域，应另行核定，禁止拼接断口套用整体比例。

## 轮圈截面与引导线的关系

用 `--case near_sections` 或 `--case far_sections` 将受控验证延长到截线极值。cad.rim_sections 从本次分割副本读取轴系和三条引导线，核对引导线长度及有序端点，检查对称面与辅助面是否分别经过原点、垂直于局部 Y 轴和 X 轴。只有两项检查均通过，才复用已有构造面与 A 面求交。

《方向盘设计流程》V1.1 第 15–16 页规定十二、六点在 ZX 截面，九点在 ZY 截面。沿 X 取最小和最大值，沿 Y 取最小值。若同一方向有多个不同极值点，暂停使用该结果。报告分别记录极值到截线、站位到引导线、极值到站位的距离。前两项检验几何归属，最后一项描述两个对象的位置差。知识树第 42–44 行对应后续草图，截线极值只给出外侧参考，还需确定十二点轮廓中心、其他站位高度和材料规则。

## 十二点轮廓中心判读

沿用 `--case near_sections`。在 ZX 截线中，根据各边至十二点外侧极值的最小距离找到起始边。按三维端点遍历闭环，各接点都应只有一条后继，全部命中边应属于同一环。开口、分支、多环命中会分别阻止取中心。相邻边端点核对精度为 0.00001 mm。

优先读原生圆心及半径，并以有向弧长、端点和中间采样检查整圈覆盖。其他闭环用各段端点及中间采样，少于十二个样本时保留缺项。以外侧极值为局部零点，利用竖直切线条件求椭圆方程，检查正定性、径向偏差、采样顺序及绕行一圈。0.00001 mm 仅用于采样一致性判定。通过后才计算中心与极值的截面内欧氏距离 L1。

截线读回成功与中心可用分开记录。读取 center12.status、center_uv_mm 及 l1_mm。缺少中心时禁止把测量成功当成草图输入齐备。此时保留几何副本及原因，禁止用包围盒中心、重心或旧值填充。

## 三站截面中心与分缝修正

`--case g3_placement` 是单独的历史数值对照入口。它在本次截线结果之后调用 cad.rim_placement。使用锁定的 G3 试验中心（−166.5，97）mm、九点和六点高度各 97 mm、分缝下移 0 mm。五个输入来自 g3-derived-centers.json 的 trials 字段，作为有作用域的任务试验参数进入流程。常规 near_sections 和 far_sections 不补这些值。

使用实测圆或椭圆时，定位操作只接受两处高度和分缝下移量。中心由上游闭环读回提供。非标准闭环在另有指定中心时可按试验计算，开口或多解须先解决几何问题。以十二点中心至对应极值的距离为 L1，另两处按 L1 的平方减高度差的平方后开方，得到水平内移量。只允许向内且不越过原点的解。保留全精度原中心，扣除分缝下移量后才按十进制四舍五入到 0.1 mm。缺项或超出可解范围时在写入前拒绝。

三处定位点采用本次局部轴系的坐标。十二、六点用（X，0，Z），九点用（0，Y，Z）。重开后核对实际轴系引用，并把测得的世界坐标投影回局部轴系。修改上游极值或参数时需重新计算。该试验只交付定位点，材料偏置、约束草图、扫掠和间隙需后续分别核对。

## 材料参考边与局部方向

先用 `--case g3_sources` 核对提取。以实测极值点锁定 ZX 截线的两个闭环，从各自外侧接点向较低的邻点起步。依次核对最低接点、内侧接点和中点最高的顶部边，并确认中心在相应坐标范围。当前仅处理与已观察的十二点六边环、六点七边环相同的地标顺序。候选边枚举顺序和自身方向可以变化。角色来自 G3 对照试验，拓扑改变或出现并列时应重新判断。

知识树 H42、W42 的符号用于对照，V42 的皮革、垫子、发泡给出厚度幅值。V44 给出同一配方，但 H44 的六点符号与 T44、W44 中的对象和符号不一致。第 43 行没有独立的九点材料规则。各处使用范围分别处理，构造偏置的局部距离和最终产品包覆检查分开记录。

## 十二点材料偏置复测

使用 `--case g3_material`，在同一任务的两端参考边副本上继续。独立试验将知识树 V42 的皮革 1.2 mm、垫子 2 mm、发泡 3 mm 分别绑定给 cad.twelve_material，合计值由执行端计算。正常工具调用要求输入三个有来源的正厚度。九点、六点均不继承这一组参数。

依据本机 CAA 帮助 CATGSMIDLItf 的 HybridShapeCurvePar.InvertDirection，默认方向由曲线切向和支撑面法向叉乘得到。先用实际提取曲线的有向弦估计方向，在当前对称面上创建平行曲线。通过源曲线和偏置曲线的最近点对核对实际距离及方向。若反向则只翻转一次，沿偏置方向的中心投影必须大于偏距。支撑、父曲线、距离、方向和重开后的采样均须核对。

该操作使用独立关联平行曲线。草图使用者还须验证实际引用及相切关系。最近点对只覆盖局部，不能据此判定整段等距、材料实体厚度、最终包覆或 DS 通过。

### 授权试算与重规划

默认使用 `local_model(skill, url, model)`。仅在任务允许写副本时传入 `trials=True`，端点限本机回环。用 `assemble` 绑定任务目录、修订号和 `trial_tools`，任务权限还要显式包括工作流及其写依赖。写流程声明 `writes=True`、已验证来源和冻结步骤，运行前展开，一律走单步校验。基于同一工作区注册 `candidate_readback(workspace)` 可核对本轮最近成功候选的文件和读回记录。该操作返回保存时的实测值，输入拓扑查询仍指向原始文件。

复测 `tests/test_trial_plans.py` 与 `tests/test_model.py`。回环 HTTP 替身只验证调用协议。真实模型须另行保留相同任务在不同几何条件下的决策记录、失败反馈、修改后的计划和复测证据。

### 阶段计划与修补交接

固定流程用 `StagePlan` 声明每个交付物的上游、允许操作、出口操作和读回布尔检查。动态任务在第一次写入前调用 `bootstrap.model.plan_stages`，传入本地调用器、通用 Skill 和应用侧授权的阶段集合。模型可安排顺序，应用层拒绝漏项、重复、未知阶段和依赖倒置。每个阶段只有一个直接输入，允许多个阶段复用同一已确认版本。

同一计划使用同一个持久化根目录和计划标识。通过 `assemble(..., stage=plan.bind(name), upstream=approved)` 交接，首阶段使用原始输入。每次保留创建时的运行 ID，后续用 `advance`、`query` 或 `revise` 处理原任务。阶段在审阅时暂停，核对报告后以对应等待标识、报告指纹及真实审阅身份确认，再由 `release` 核对版本链。设计版本替换由 `Design.publish` 更新产品依赖，重用时用 `Design.require` 核对当前选择。新一轮已批准的设计变更使用新的计划标识。

受控复测只使用标准 V5。核对唯一宿主后在产品仓根目录运行以下命令，第一组结束后再运行第二组。固定的本地目录只提供合成试验规则。两次都会生成新的只读输入和独立运行目录。测试身份自动确认仅限该评测入口。

```powershell
$fixture = 'runs/p5-evaluation/0770932b2bca495b86473e9e3d7a7905'
$env:PYTHONPATH = (Resolve-Path src).Path
$hostExe = 'D:/catia/win_b64/code/bin/CNEXT.exe'
$hosts = @(Get-Process CNEXT -ErrorAction Stop)
if ($hosts.Count -ne 1 -or $hosts[0].Path -ne (Resolve-Path $hostExe).Path -or $hosts[0].MainWindowTitle -notlike 'CATIA V5*' -or !$hosts[0].Responding) { throw '请检查标准 V5 宿主' }
$hostId = $hosts[0].Id
foreach ($width in 40, 32) {
    .\.venv\Scripts\python.exe -B -m tools.evaluation.staged_repair $fixture --pid $hostId --exe $hostExe --width $width
    if ($LASTEXITCODE) { throw '请先核对本轮产物与回执' }
}
```

在 `runs/staged-repair/<计划标识>/` 检查两个阶段各自的 HTML、JSON 与副本。对照 `repair-audit.json`、`reuse-audit.json` 及 `verified.json`，核实区域判断、面积、中心、保护区和上游身份。下游提取是局部复用验证。缺少受控规则或原始版本有变化时停止，另行复核试验输入。

### Qwen 开发期合成验证

仅对经授权的合成数据使用。凭据文件通过 `--qwen-env` 指定，沿用开发机现有文件，无须复制到产品仓。以下命令在产品仓根目录运行，`$config` 指向本机配置文件，`$hostId` 为已核验的唯一标准 V5 进程。实机命令只接受固定 SHA-256 的 P2 合成折面。正式部署保持本地。

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
.\.venv\Scripts\python.exe -B -m tools.evaluation.feedback --qwen-env $config
.\.venv\Scripts\python.exe -B -m tools.evaluation.qwen_sheet --pid $hostId --qwen-env $config
```

第一项使用模拟几何，分别核对已知归属、补查和规则冲突。第二项从标准 V5 读取合成几何，将角色、边坐标、试验规则、可用参数与检查摘要提供给模型。所有构造落在隔离副本中。查看 `runs/model-evaluation/<运行目录>/` 的 decisions.json、verification.json 和 HTML 报告。通过条件包括首次检查失败、原分割跳过、后续计划修改余量并引用新的上游、保存读回及暂停待审。保留每次失败记录，单次成功不能代表稳定性。

### 合成 A 面的跨工法对照

在标准 V5 开发环境使用上一节的 `$hostId` 和 `$config`。三件依次生成，原件只读。仅限经授权的 Qwen 合成任务。运行前确认唯一标准 V5、PID 和可执行文件。出错后先核对本次回执。

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
foreach ($case in 'closed', 'open', 'shifted') {
    .\.venv\Scripts\python.exe -B -m tools.evaluation.qwen_repair --pid $hostId --qwen-env $config --case $case
    if ($LASTEXITCODE) { throw '请核对本次决策与实测记录' }
}
```

从 `runs/qwen-repair/<运行目录>/` 的 decision 文件核对首请求摘要、能力目录摘要、可见几何和真实回复。试件名称仅传给造件与评测端。state.json 记录实际操作。audit.json 记录独立重开测量、保护对象核对结果对应的候选、报告名和是否切换工法。只有先出现真实构造检查失败，随后的模型请求使用另一工法，且同一检具检查通过，才可将该次记作跨工法成功。单件命令的退出码只代表该件是否达到审阅条件。

该试验按合成输入约定标注四侧参考边。拉伸锚边、方向及候选长度已授权，填充要求存在观测到的闭环。应用层同时允许两种出口，要求相同的保护与几何检查。检具核对四个顶点与边中点、面数、面积和中心。它仅覆盖平面合成补片，实际 A 面还需定义曲率、接缝和用途约束。

匿名几何试验只在唯一已核对的标准 V5 上运行。使用独立虚拟环境与 PYTHONPATH=src，执行 python -m tools.evaluation.qwen_geometry --pid <PID> --case <a|b|c|d> --qwen-env <外部配置文件>，每次创建新目录。此入口只生成合成几何。decision 文件记录各次选择，state 中 before_save.derived 可核对向量和长度，audit 保存独立检具读回。人工审阅前不继续。

用 --case e 观察两侧支撑面的跨距选择，用 --case a --tangent 检查显式相切关联。方法和初次失败均由模型决定，复测可选择不同方案。核对 audit.json 的 attempts、switched 及 state.json 的 readback.constraints。对通过的运行执行 python -m tools.evaluation.seam_readback <PID> <试验目录名> ...，查看新增 seams-*.json。每个支撑面都保留最近边对，含不接触的干扰面。

客户件本地抽查使用 python -m tools.evaluation.customer_boundaries <PID>。仅读取 runs/p0-evaluation 中与初查指纹一致的五份只读副本。仅选输入下的方向盘 A 面集合，每件前三个特征。大特征最多分散抽取 48 个边标签，小特征读取完整拓扑。端点间距按本次观察范围统计，不代表整件最小距离。

局部查询复测沿用 qwen_geometry。先看 decision-*.json 中模型的原始请求，再按 state.json 的 observations 核实哪些请求进入执行器。审阅报告只记录已执行动作，不能用其数量代替模型调用次数。首次目录不含边号，局部查询限定一次 1–4 张面、每页 20 条边。近邻查询按每边三点采样的距离列出其他支撑面，精确共点单独查询。局部闭环按每条边的最短路径统计，未返回某环不表示其不存在。

校验失败时记录 examples，按同一组构造前提筛除不可执行引用。模型可重新选择、补查或自行提交其他参数。区分三类结果。提交前的格式或引用错误没有 CAD 效果。闭环校验失败会跳过队列中的构造。只有写入后读回不合格并从基线重新构造，才能作为构造失败后恢复的证据。客户快照仅在本机以 customer_boundaries.local_summary 处理 observation 字段，不得传入开发云端入口。

### 空间样条曲面与局部精确测量

在项目虚拟环境安装 `.[precision]`，按前述标准 V5 流程核对进程。开发验证仅使用程序现场创建的合成试件。设定 PYTHONPATH 为本仓 src 后，分别执行以下命令。凭据文件沿用已有配置，勿复制到运行目录。

```powershell
python -m tools.evaluation.qwen_geometry --pid $catiaPid --qwen-env $envPath --case warp
python -m tools.evaluation.qwen_geometry --pid $catiaPid --qwen-env $envPath --case parallel
python -m tools.evaluation.qwen_geometry --pid $catiaPid --qwen-env $envPath --case crown
```

三组使用相同任务目标。warp 的接缝沿程位移变化，parallel 的接缝为平移关系，crown 在变截面试件的基础上用三条样条放样生成横向起伏的支撑面。检查 `runs/qwen-geometry/<目录名>` 下的 decision 文件和 state.json，区分模型请求与实际执行。cad.precision 只对选定的面对做 SPA 测量。导出在本机保留，微分量取自通过周界匹配的 STEP 曲面。测量投影范围取自端点和中点，任意转角的曲面可能无法通过轴向范围区分。不能将采样跨度当作精确包围盒。

focus 文件记录模型对匿名面采样跨度的比较。measurement 文件标明将哪次选面翻译为局部测量请求。comparison 文件按测量顺序列出当前面对的全部边对，字母对应 rows 的行序。模型选择的行和引用距离必须一致，选中的曲率、切向和法向等进入下一次工法决策。模型可在取得一对面的证据后直接构造。未通过检具的候选只反馈引用和无面号的误差。audit.json 用原始样条的首、中、末位置独立核查两条不同接缝，每条偏差小于 0.001 mm 才算采样吻合。这是合成试验条件，不能证明全缝连续性。

method 文件记录提交工法选择时的观测。closest_surface_stations 是两面最近点，法向和主曲率按各自 STEP 曲面参数方向记录。displacement_vectors_mm 是沿两条接缝对应采样点的位移。最近点可能位于不同截面，面间最短距离与截面平移量应分别核对。以 state 中实际执行参数、候选读回和独立 audit 为准。若模型只返回操作请求而没有说明理由，无法从结果判断哪一项测量主导了选择。

### 大件分层只读试验

在仓库根目录的 PowerShell 中指定已核实的标准 V5 进程号 `$catiaPid` 和开发凭据文件路径 `$envPath` 后执行。

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
.\.venv\Scripts\python.exe -B -X utf8 -m tools.evaluation.large --pid $catiaPid --qwen-env $envPath
```

入口在标准 V5 新建合成曲面集合，保存为只读 CATPart。只向 Qwen 发送合成件的相对坐标表、边对摘要及所选对象实测数据。两个坐标窗口各测两次，后两次打乱边对行序。目标窗口是本次试验的用户输入。按质心分层可能拆散跨区目标，当前示例假定两面可在同一个末级区域找到。

检查 runs/large 中 fixture.json 和每轮数字编号 JSON。首屏应只有区域范围，向下展开才可见面号。audit.json 的 reads 应为一次目录、两页和一次精确测量。对照 pairs、pages、measured 和 receipt，确认所选边、面间最近点和模型读回。边中点距离只供观察。试件验收在选择结束后核对长边、面边最小距离一致及模型读回，不能用来为任意零件决定修复工法。

## 两片构造与客户副本对照

先核对标准 V5 进程。以下命令沿用仓库 Python 环境和 src 导入路径，按顺序运行。前两条各自新建合成条带，只有合成数据发给 Qwen。后两条为本地四边面试验，无模型调用。不要向合成入口传入客户文件。

```powershell
python -B -m tools.evaluation.multi --pid $v5Pid --qwen-env $qwenEnv
python -B -m tools.evaluation.multi --pid $v5Pid --qwen-env $qwenEnv --recovery
python -B -m tools.evaluation.perimeter --pid $v5Pid --case 3
python -B -m tools.evaluation.perimeter --pid $v5Pid --case 4
```

在 runs/multi 中按请求顺序对照实测几何、模型选择和副本回执。只有产生读回记录的失败构造才算试算失败。检查 audit.json 中每个 parent 是否指向最近一次通过的候选。达到请求上限后保留记录，不能视为成功。恢复试验首轮指定单片平移作为对照，后续由模型选择。试件坐标与毛坯允许量仅用于本试验。

runs/perimeter 使用 runs/p0-evaluation 内校验过的只读输入。只在新副本中从已有边界重建面，检查边界采样和保存一致性。面积和质心偏差用于揭示面内差异，不设置未经确认的客户公差。

## 曲面质量与模型选案

在独立虚拟环境安装 precision 可选依赖，设置 PYTHONPATH 为 src。核对标准 V5 的唯一宿主后，以下命令分别创建合成件。输入限内置生成器，模型配置沿用开发端点，禁止换成客户数模。

```powershell
python -B -m tools.evaluation.quality --pid $v5Pid --case warp --qwen-env $qwenEnv
python -B -m tools.evaluation.quality --pid $v5Pid --case crown --qwen-env $qwenEnv
```

检查 runs/quality 本轮目录。turn 文件记录模型请求和原始回复，文字解释未经核验，不能作为工程结论。measurements.json 保存所选两面的截交点列与边界微分量。逐候选 CATPart 及回执用于核对原支撑保护和保存结果，binding 文件给出 STEP 绑定误差。comparison.json 保留两侧接缝沿弧长的五个内部采样站、相邻法向角变化及候选间双向 5×5 UV 网格的有效采样与最近点。面内差异以另一候选为参照，不代表对原设计的偏差。接缝间隙按归一化弧长对应测量。交换残差与间隙接近时应复查原生曲面。

audit.json 记录候选身份、隐藏参照检查、原始指标和模型选择。other_minus_selected 表示其余候选减去所选候选的指标，负值说明对应指标在所选候选上较大。selection_check 核对试验接缝与优先间隙目标，工程状态单列。模型在三个可用构造请求中至少试算两个。以模型所选两边的端点和中点为依据复用合成试验的 0.001 mm 匹配条件。全部失败时继续试算剩余候选，已有两个候选且至少一个通过边界检查时进入比较。最终仍检查隐藏参照，试验阈值不用于客户件，不能以候选中排名靠前推断满足工程公差。


### 合成曲面候选的阶段审阅

在仓库根目录按前文配置 Python 环境，先核实标准 V5 进程和本机凭据文件路径。以下命令只接受程序生成的试件。模型收到合成几何摘要和试算读数。客户件仅允许在本地另行试验。

```powershell
& $py -B -X utf8 -m tools.evaluation.patch_runtime --pid $v5Pid --case warp --qwen-env $qwenEnv --diverse
```

可将 warp 换成 crown。--diverse 在试验目标里要求覆盖不同工法，不指定工法或顺序。复核 turn 文件是否真的覆盖，不能仅凭进程成功退出判断。调查阶段先由模型选面、截面和边。随后 Controller 绑定支撑面，LangGraph 记录三次预览、构造、保存读回、比较及审阅中断。重新取得相同的待确认状态才写 review.json。运行目录为 runs/patch-runtime 下的独立子目录。查看 investigation.json、阶段 HTML 和 single-face-control.json 对照调查、推荐与隐藏单面基准。多片构造天然不满足旧单面判据。

张力 0.6–1.4、中间截面位置比例 0.25–0.75、过渡方向 [1,1] 和 0.001 mm 到边采样限值只适用于本试验。预览使用简化横截面，放样时仅提供单位张力对照。片间接缝须排除外侧支撑边后唯一匹配，无法匹配时保留失败。阶段推荐不自动批准。

客户副本本地对照可用 `tools.evaluation.perimeter --pid $v5Pid --case 3 --masked`（或 4）。此入口不调用模型。先检查已有回执，周界检查失败时即便产生了可读文件也不要标记通过。


### 动态计划的实机对照

同一合成件入口使用 `--atomic` 替换 `--diverse`。调查后由模型提交原子操作行。每轮最多三次提案，三轮试算。操作总数上限 24，引用限本次授权的两条边和已创建的局部对象。keep 表示复用上轮计划开头的行数，steps 必须是二维数组，只含替换行。后续改动通过 focus 引用上一轮测点与指标，系统从原始回执取值。每轮重新构建隔离副本，保留先前候选，禁止重放效果不明的写操作。

比较模型时固定输入、工程任务、能力契约和预算。按同一序号关联 turn 与 admission 记录，分别统计首次提案是否有效、拒绝后是否成功纠正、CAD 读回是否符合约束、几何指标是否改善。结构合法与执行成功各自独立，模型解释不充当测量依据。校验失败只返回错误和剩余机会，禁止替模型选择工法或补上缺少的操作。无有效提案时保留失败，核对 stop.json 或历史任务的中断状态。进入待审阅仅表示有可供核对的候选。

在本地回放已读回的单片无支撑面依赖计划可用 `tools.evaluation.perimeter --pid $v5Pid --case 3 --transfer $run --artifact $trial --pair 1`。pair 指定按闭合周界排序后的两条对边，0 对应 0、2，1 对应 1、3。它是试验输入，未验证自动选区。对比时核对保护对象、保存一致性、周界三点与边长，分别保留证据。

## 对话面板联调

从仓库根目录使用本机已验证的标准 V5、RADE 及独立虚拟环境。下面的输出目录仅供首次构建。复测已有版本可直接使用最后一行，更新 DLL 时先退出该宿主并换用空目录。服务校验本机标准 CNEXT 路径和宿主身份。

```powershell
& .venv/Scripts/python.exe -m pip install -e '.[precision]'
./clients/caa/build.ps1 -Output runs/panel-v5/build2
& .venv/Scripts/python.exe clients/caa/configure.py --base-env D:/ProgramData/DassaultSystems/CATEnv/CATIA_P3.V5-6R2022.B32.txt --runtime runs/panel-v5/build2/win_b64 --settings-source "$env:APPDATA/DassaultSystemes/CATSettings" --catia D:/catia/win_b64 --client .venv/Scripts/pythonw.exe --output runs/panel-v5/host-service --study
& ./runs/panel-v5/host-service/launch.cmd
```

以上命令显式启用开发试算。本地只读配置请去掉 --study 并指定新的独立输出目录。核对标准 V5 所加载的 AiCadClient.dll 和 host-service/addin-trace.log。点击方向盘按钮，从文件副本查看结构或引用当前选中曲面。公网联调只在空窗口选择合成曲面试算，runs/panel-v5/qwen.path 仅存获授权的本机配置文件路径。文字和合成几何摘要会发送到 Qwen。禁止输入客户数据。

点击候选可只读预览。直接发送意见会关闭未改动的预览并提交同任务修订。核对 runs/assistant 下对应目录的两份阶段报告、候选读回和报告标识。工程师自行决定是否采纳。异常时核对 errors.log 和 state 记录，避免重放不明写入。

### 面板服务重连

点击插件会启动或连接仅监听回环地址的服务。CLI 默认只连接已经启动的服务。在仓库根目录执行 `& .venv/Scripts/python.exe -X utf8 -m clients.cli --pid $hostPid query`，其中 $hostPid 是标准 CNEXT 的 PID。查询结果的 task 标识服务任务，消息中的 run 标识控制器运行。关闭面板再打开时，两者应保持一致。

其他操作通过 --stdin 接收 JSON。create 使用 previous、mode、value 和 text，previous 是上一项 task，首次为 null。preview、revise、confirm、reject 都要带当前 task、run、wait 和 report_id。预览加 key，修改加 text。提交阶段确认须由工程师明确决定。

本机记录位于 %LOCALAPPDATA%/AI-CAD2/sessions 下按进程及创建时间分隔的目录。latest.json 保存任务快照，endpoint.json 含本机连接凭据，禁止复制或提交。面板异常可重新打开。服务中断则核对快照、运行目录及 V5，未决任务隔离后只能查阅。宿主退出后旧服务停止，新宿主从空会话启动。
