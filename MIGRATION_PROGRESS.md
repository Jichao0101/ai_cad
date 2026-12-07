# 统一架构实施进度（临时恢复入口）

更新：2026-12-05。整体实施中。此文件只维护当前状态；此前恢复记录保存在archive/migration/PROGRESS-through-armature-chain.md，历史事实和runs证据保留。README长期维护架构和实际入口。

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
