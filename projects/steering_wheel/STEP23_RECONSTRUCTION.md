# step2→step3真实辐板复现

## 2026-11-28资料核对

四个R19后缀阶段CATPart均已在本机V5打开。step2、step3读取原生特征树和参数；step4、step5只检查打开和特征数量。原件哈希未变。外部引用完整性尚未全部核对，不据打开成功宣称输入齐全。

证据：`runs/steering-inspection-20261128-132725-991985/inspection.json`（step2）、`runs/steering-inspection-20261128-132750-771865/inspection.json`（step3）、`runs/steering-step23-source-20261128/availability.json`（step4/5）。

## 本轮构造映射

|来源|构造及实测输入|复现要求|
|---|---|---|
|step2／1.建立基准坐标系|配对中点形成对称面；法线与管柱轴线形成平面；与对称面相交，再与A面底部相交得到原点|保留step2基线的实际原点与轴系，不重新选择公式|
|step3／2.辐板结构创建|辐板中性面引用AxisSystem.2面，偏置7.2mm|保留真实轴系引用；7.2名称说明为3mm+8.4mm半厚，但未发现Relations公式，不能宣称已有公式联动|
|辐板草绘面|六条非构造直线构成半侧轮廓；尺寸45、66、65mm；12个约束|四个顶点引用两个同名“标记.1”派生几何，必须识别来源，不能固化读回坐标冒充关联复现|
|凸台.1|第一、第二限制均4.2mm|重建原生双侧凸台，总厚8.4mm|
|辐板边缘倒圆角|四条竖边，半径5mm，EdgePropagation=1|按对应拓扑边创建原生圆角|
|辐板拔模|10°；中性面为辐板中性面；拉拔方向约(-1,0,0)，实际精确向量见证据|重建指定面的原生拔模，不能省略|
|组合及镜像|step2在轮圈Body内镜像；step3先组合半轮圈及辐板，再在主Body镜像|不仅追加辐板，还要忠实迁移镜像位置，保留未变的半轮圈构造|

详细证据位于`runs/steering-step23-source-20261128/`下的`sketch-structure.json`、`sketch-detail.json`、`feature-references.json`、`finishing-references.json`和`draft-detail.json`。这些为读取证据，尚无默认复现通过声明。

## 参数规则缺项

用户指向的`D:\ai_cad_requirements\AI_CAD\construct_steps-handleBase\construct_steps-handleBase\merged_design_intent.csv`为188条把手底座设计意图记录；包含可变量描述，但没有方向盘辐板条目或对应检查判据。现有已提取的实施文档嵌入表为轮圈知识树/参数记录，也未定位辐板允许范围。默认尺寸来自真实Part；允许改参范围及失败恢复的业务阈值仍缺，不用合成演示条件替代。

## 下一步

识别草图两条派生几何来源后，在step2工作副本重建支撑、关联草图、凸台、圆角、拔模和组合镜像；保存重开并与step3对照。业务参数范围未补齐前不制造检查失败。人工确认不得自动代签。没有读取长视频，没有扩展step4/step5实现。

## 派生几何来源核对的停止点

原生Geometry2D接口只返回通用几何属性，未暴露两条“标记.1”的来源引用。第二种方式尝试读取CATIA定义界面，Computer Use返回“Computer Use was not approved to use cnext”，未取得界面证据。按本轮最多两种方法的限制停止此问题的进一步探查，不绕过工具限制。

继续默认复现需要：两条“标记.1”各自的源对象及生成操作（投影、相交或偏置及其值），可由定义截图或短操作记录提供。现有约束表可确定哪些顶点依赖它们，但不足以证明生成方法。未创建近似替代体，未进行业务改参或自动代签。

## 视频解除来源阻塞（2026-11-28）

用户授权查看辐板长视频，并允许手动选择改参值验证流程。后续测试值仅为用户授权的流程试验，不声明业务范围或DS合格；这替代此前必须先取得业务参数范围才能进行任何改参试验的限制。

已通过Windows.Media.Editing读取视频并抽取关键帧，无需改变执行策略或安装解码库。视频长度5306.556秒。只对前段草图过程深入取帧，后半段不继续分析。

视频10:50（650.jpg）显示Sketch／Use-edges／Intersection.1／Mark.1；11:30（690.jpg）将该相交特征命名为“辐板中性面与A面相交线”；11:50（710.jpg）显示同一Use-edges下另一个Offset.1／Mark.1。结合原CATPart参数“发泡厚度=-3mm”，两条派生几何对应中性面与A面相交及其偏置，而非两个独立猜测的轮廓。该证据替代上节来源未知的停止点。准确偏置方向仍由默认模型几何对照确认，不只依赖正负号推断。

帧证据：`runs/steering-step23-source-20261128/video/650.jpg`、`690.jpg`、`710.jpg`；后续可直接按已识别的关联过程实施，不再全片检索。

## 关联支撑与草图复现通过

`reference_baffle.create_profile`已在step2工作副本实测。中性面必须以实际基准坐标系对象作为BRep解析上下文，使用MainBody上下文会导致更新失败，已修正。原生求交及-3mm平行曲线成功，四个参考顶点到偏置曲线距离均为0。

为保留自动化接口可操作性，偏置改为几何集中的关联平行曲线，再投影入草图；与视频的草图内Offset特征位置不同，此差异明确保留，几何及约束关系需持续对照。新草图使用共享端点、12个原生约束，保存重开后六个起点与step3读回值最大误差0mm。证据为`profile-comparison.json`及`offset-comparison.json`。尚未证明改参后的约束等效性，也未完成凸台、圆角、拔模和最终组合。

## 凸台和圆角实测、拔模接口停止点

已实现`create_solid`中的双侧对称凸台和四个原生竖边圆角。按草图ReportName选择边，未复制最终结果体。参考凸台体积55366.340899879564mm³，重建55366.34089987951mm³；参考圆角后55347.65883198513mm³，重建55347.65883198507mm³。证据`solid-stage-comparison.json`。这仅证明上述阶段体积对照，非完整形状/参数化/工程验收。

拔模的源定义为：底横边对应的侧面、中性面和分型元素均为辐板中性面、10°、源拉拔方向。直接指定面创建及空面创建后设置两种方式均在AddNewDraft报错；按探索上限停止，没有省略拔模或把圆角结果当成完成。原参考拔模后体积为54693.75032499848mm³，当前不能达到该出口。

复现入口：`.venv\Scripts\python.exe -X utf8 tools\rebuild_reference_baffle.py "D:\ai_cad_requirements\streering_wheel\Armature-Safety-step2-create Rim-R19(quankejian).CATPart"`。入口保留技术失败报告和工作副本，passed始终为false，尚未接入完整组合、确认和恢复。模块已实机执行；CLI只做语法检查，避免为相同拔模故障重复CAD运行。当前已保存现场为`runs/steering-step23-source-20261128/solid-working.CATPart`。

继续实体复现所需具体输入：该样件“辐板拔模”的CATIA录制宏（仅此操作即可），以核对AddNewDraft及其域设置的实际调用。业务参数表不再阻止用户已授权的手动改参流程试验，但仍不得宣称业务DS通过。

## 手动宽度改参的约束验证

按用户允许手动选值验证流程的授权，在独立草图副本中将宽度65→64mm。两端X均变为-64mm，Y分别从21.16364158/-43.62790853变为22.65569012/-45.55075685，说明左侧顶点随约束重新求解，而非固定初始化坐标。恢复65mm后最大顶点误差4.21235e-8mm，保存重开仍为65mm且顶点一致。证据为`runs/steering-step23-source-20261128/profile-width-validation.json`。

这只验证关联草图的手动单参更新与恢复，尚未验证实体下游、执行器检查失败重跑或人工确认。64mm为流程测试值，不是客户批准的设计下限；未增加DS阈值。拔模宏仍是继续完整实体复现的直接缺项。


## 历史拔模调用修复与保存重开对照（2026-11-28）

用户补充指向把手底座历史实现。其 `_handlers.py` 的 `create_draft` 表明：独立平面不能直接作为工厂调用的中性面输入；先以空引用创建，再设置 `DraftDomains.Item(1).NeutralElement` 和 `PartingElement`。按此方式修改后，真实辐板拔模已成功创建，替代前述“AddNewDraft持续报错”的接口停止点；此前失败记录保留为历史。

CLI实机输出位于 `runs/reference-baffle-20261128-141852-848847/result.json`，原始step2哈希未变。保存重开后的 `draft-reopen-comparison.json` 证明：辐板保留凸台、圆角、拔模三个原生特征，拔模角10°，中性面及分型元素均为辐板中性面。体积55020.70463864039mm³，参考54693.75032499848mm³，差326.9543136419088mm³。因此接口创建成功不代表默认复现通过，passed仍为false；组合镜像、完整恢复和人工确认尚未接入。

视频29:00–31:00出现Advanced Draft的1st Side/2nd Side和Independent/Fitted选项，但操作中切换值不能直接认定为最终保存设置。当前减少体积约为参考减少量的一半，仅提示双侧配置可能缺失，尚不能据此确诊。历史 `create_draft` 对 `PartingEqualNeutral == 2` 要求可编辑PowerCopy；`create_draft_from_template` 使用InstanceFactory绑定输入、实例化并要求只生成一个Draft。对本目录JSON检索未找到 `native_draft_template`，不能将支持代码当作已提供模板。

下一项明确输入为：原step3“辐板拔模”的完整录制宏（含两侧、分型及拉拔设置）；若录制宏不包含双侧设置，则需要以该辐板为对象的可编辑拔模PowerCopy及输入对应关系。不能套用手套箱几何模板、复制最终结果体或接受当前体积差异来结束默认复现。当前工作副本已重开并保持打开，供检查差异，不标记成功模型。


## 双侧定义与接口资料核对

用户明确补充：限制探索是防止偏离主线，不是阻止查询资料解决主线阻塞。有新依据时可以继续有限验证；此前两种方法停止点不再作为机械次数上限。本轮仍只解决拔模差异。

定向读取原step3工作副本，拔模参数包含第一角10°、Angle2=10°、DraftFittedParameter=0.1mm及活动状态；新建特征只包含第一角及活动状态。历史导出包35个Draft步骤的PartingEqualNeutral均为0，未附native_draft_template。这明确了历史普通拔模案例与当前原件定义不同，但不据这些字段单独推断全部双侧构造语义。证据：`runs/steering-step23-source-20261128/draft-second-side-review.json`。

本机类型库实读Draft、DraftDomain及DraftDomains全部成员，未列出第二侧角度、双侧开关或新增DraftDomain的方法。证据：同目录`draft-automation-members.json`。网络CAA文档镜像的成员列表与此一致：[Draft](https://catiadesign.org/_doc/V5Automation/generated/interfaces/PartInterfaces/interface_Draft_14286.htm)、[DraftDomain](https://catiadesign.org/_doc/V5Automation/generated/interfaces/PartInterfaces/interface_DraftDomain_18876.htm)、[CatDraftMode](https://catiadesign.org/_doc/V5Automation/generated/interfaces/PartInterfaces/enum_CatDraftMode_16809.htm)。Mode表示标准/反射线保持面或边，不能把Independent/Fitted作为该枚举传入。这是公开Automation路径的边界，不是CATIA所有API均无法实现的结论。

PowerCopy仍是候选方案：它保存可重绑定输入的原生特征，历史处理器已有InstanceFactory实例化路径。目前未取得此辐板的模板，也未找到已安装的相关CAA头文件或可直接沿用的模板生成实现；未为此启动CAA工程、替代实体或自动UI操作。缺项仍是能保留原件双侧定义的可编辑拔模模板及输入映射，或能完整生成该定义的录制宏。现有模型不作为默认复现成功交付。


## R2024转换疑问的定向版本验证

用户提出参考件可能由R2024创建后适配。直接读取四个源文件中的LastSaveVersion和MinimalVersionToRead标记，均显示V5R19 SP9 HF106（build 09-19-2013.10.30）及CATIAV5R19；视频画面标题栏也显示V5R19。标记与画面不能证明完整转换历史，不能断言从未经过高版本处理，但当前没有证据将双侧拔模识别为R2024专属定义。本机CNEXT.exe文件/产品版本为5.32.0.21169。

在独立原step3副本中将Angle2从10°改为9°，辐板体积由54693.75032499848变为54726.91002433793mm³；恢复10°并更新、保存重开后体积为54693.75032499852mm³，差3.637978807091713e-11mm³。每次更新均报告拔模up-to-date，源文件哈希未变。这证明当前环境能重新求解原件第二侧定义，不只是显示缓存；不证明任意R2024模型兼容。

证据为`runs/baffle-version-check-20261128-144158/result.json`和`file-version-markers.json`。当前应优先处理新建普通Draft与原件双侧定义的差异，不能将体积不一致归因于版本不支持。这个测试直接修改原件工作副本，仅用于兼容性判断，不冒充从step2重建或参数化闭环交付。


## 自行实现第二侧拔模（替代模板阻塞）

用户要求核对references并在没有公开双侧接口时自行实现。本次读取references/data_0029.py中历史拔模.53的附属记录，确有PullDir、PullDir2、Angle2、DraftFittedParameter和选面Support关联，说明references可用于解释内部依赖。注意历史PartingEqualNeutral=0的对象也保留这些附属记录，因此仅有Angle2不能独立证明双侧开关；不能把内部字段名称视为公开可写接口。

按视频两侧分别设置的几何意图，采用两个原生Draft：第一侧沿原拉拔方向，第二侧沿相反方向；共享辐板中性面及分型面，角度分别为源样件两侧10°。第一侧处理后底边对应侧面分裂为两张，按面质心相对中性面的符号选择第二侧，避免把第一侧重复拔模。实现保留原生历史和参数，不复制最终实体，不依赖外部PowerCopy。

独立对照默认状态：新体积54693.750445232625mm³，参考54693.75032499852mm³，差0.000120234108mm³；表面积差0.000028564848mm²。第二侧改为9°时体积差0.000124219085mm³、面积差0.000029509807mm²。恢复10°保存重开结果保持。证据：`two-sided-draft-comparison.json`。这只是本样件两组角度的对照，不代表任意双侧拔模均适用。

拓扑并不相同：两次Draft产生21张面、30个顶点，原件20张面、24个顶点。新增分割顶点使最近顶点比较最大差37.8199mm，不能据此宣称逐点相同；改做双向顶点到对方表面的最短距离，所有结果均为0，证据`two-sided-surface-comparison.json`。体积、面积及顶点到面距离支持当前样件几何接近，但不构成全部曲面连续域的严格等同证明。后续不得直接复用原件最终面的拓扑编号。

代码已纳入reference_baffle.create_solid及draft_second_angle_deg配置。干净step2重新运行CLI得到同样体积，原件哈希未变：`runs/reference-baffle-20261128-144842-351726/result.json`。这解除此前必须先取得PowerCopy或宏才能继续的阻塞，旧停止点由本节实测替代；无需用户先制作模板。当前入口仍为solid_created_pending_assembly、passed=false；下一步按原step3顺序处理半轮圈/辐板组合与主Body镜像，随后接入参数恢复与人工确认，不把拔模局部进展当作全流程完成。


## 完成组合/镜像及重开对照

已添加assemble_and_mirror：读取step2原镜像平面的BRep名称，以基准轴系重新解析；删除轮圈分支旧镜像，保留六个半轮圈特征；主Body追加Assemble.辐板，再统一镜像。初次AddNewMirror失败保留于`runs/reference-baffle-20261128-145231-773497/result.json`，不是工程检查通过。

排查同时发现CATIA对同名Baffle.CATPart返回了已打开旧文档，初次组合实际影响144842运行的打开副本，不能再把该旧CATPart视为原始辐板阶段快照；此前JSON记录仍是当时的测量。入口已使用每次运行唯一文件名、校验返回FullName并激活目标，避免误操作别的运行。原始资料始终未变。镜像引用与文档绑定两项一起修复后成功，不单独断言哪项是原镜像失败的唯一原因。

最新从干净step2重建入口为`runs/reference-baffle-20261128-145702-890115/result.json`。重开后主Body为Assemble.轮圈、Assemble.辐板、使用XOZ平面镜像轮圈实体，轮圈分支六个特征，与参考树一致。主实体体积205215.7232207122mm³，参考205215.72157899526mm³，差0.001641716954mm³；表面积差0.000057522586mm²。见同目录`assembly-comparison.json`。不以这些数值差异自行定义客户DS容限或宣称严格曲面等同。

已使用既有publications.prepare_display隐藏辅助几何、显示主Body并Reframe，保存后保持模型打开，文件指纹及显隐状态见同目录`display.json`。目前完成从真实step2构造到完整组合/镜像及重开对照；入口仍passed=false，因为执行器中的参数失败恢复、业务检查与人工确认尚未完成。下一步只接入这些现有机制，不扩展step4/5。


## 执行器局部恢复与人工确认完成

真实流程已接入既有runtime的三个工序：reference_baffle_profile、reference_baffle_solid、reference_baffle_assembly。仅第二侧拔模角为本轮可变量，默认10°来自原件；未提供业务范围，配置不伪造min/max，执行器仍拒绝非有限值及非法类型，既有有界参数继续按原范围拒绝越界。流程检查包括12约束求解、实体更新及两个角度请求/读回一致性；最后仍需人工确认。

实测发现重要缺口：该样件请求第二侧90°时，CATIA生成的是默认5°且报告更新成功。初始仅检查up-to-date的运行`steering-d7a5156d3d8745a993a45577cc0ea128`因此到达waiting_confirmation，未获人工签署，不能作为角度生效证据。现加入两侧角度读回检查，数值容差1e-9°只用于执行一致性，不是DS限值；旧流程报告不被新结论静默沿用。

最终主运行`runs/steering-54fc22c29c8b404a8620bdc3f7868d15`：90°读回5°导致solid的check_failed，未执行assembly也无确认节点；独立CLI进程resume到9°，自动保留profile与step2资产及其哈希，仅重跑solid/assembly，固定检查未改变。与同参干净运行`steering-994818e1eaa74410a1cdfb0c4154700b`的实体及最终测量完全一致。旧确认指纹被拒且状态文件不变。证据为主运行failed-state.json、recovery-validation.json及reopen-validation.json。

保存重开后，两侧角度10°/9°，总体积205282.0426273626mm³，面积91653.95959921394mm²；主模型已打开供用户查看。用户明确回复“已肉眼检查，确认本轮流程测试结果”，据此调用现有confirm，绑定revision 9及报告指纹b581af626d5fc66c15e00410f85c5a96b7d50a460ce1f3a803d709d2b71fbcf9，最终state为revision 11、completed，确认范围仅本轮流程测试，ds_status仍not_evaluated。

相关16项单元测试通过，覆盖本流程依赖恢复、参数替换导致检查失败、无业务范围时有限数值校验、既有范围边界及已有版本约束。未全量测试、未打包。运行说明见REFERENCE_BAFFLE_USAGE.md。原目标中的业务范围等待被用户后续手动改参授权替代；本轮真实检查是请求参数必须生效及几何求解状态，不虚构业务阈值。后续业务尺寸范围与DS规则仍待输入，不属于已确认的流程测试结果。
