# 登记的方向盘局部流程

服务启动配置为clients/workflows.json。调用方提交登记名称和宿主绑定；不提交任意脚本路径。永久架构和HTTP操作示例见仓库README。

| 登记名称 | 输入和生成范围 | 保留边界 |
|---|---|---|
| reference_baffle | 原step2→关联辐板草图、实体、双侧拔模及组合 | 继承轮圈及基准；不是从CAS生成 |
| reference_spoke | 原step3→定位体、关联样条/Fill/封闭、组合镜像 | 对照回归流程，不作为连续链上游 |
| reference_basis | 六个真实设计输入→关联对称、距离参考、原点与轴系 | 输入来源按哈希绑定；不等同完整CAS检查 |
| reference_rim_guides | 本运行六输入到完整轮圈，十六步定义 | 四个实体工序独立实测；十六步HTTP待通过，首任务停在基准保存缺失；Q05及拓扑限制保留 |
| reference_armature | 原step2→本运行辐板→定位体→曲面桥接及组合 | 真实轮圈/基准输入链和完整工程检查仍未实现 |

参数范围缺项不能解释为业务批准。辐板90°→9°是已有技术失败恢复试验，张力0.8→0.9是局部改参试验，不是DS优化目标。执行器按依赖决定回退；检查失败与技术错误分开，自动技术确认依用户授权绑定版本/指纹。

这些JSON包含当前本机输入清单及哈希，业务Part不随源码/开发包分发。新环境须准备相同输入或经审核登记新输入版本，不能简单忽略哈希。改变流程或代码后旧运行只读保留。

旧直接CLI请求、独立源对象定义、早期实施记录及局部操作说明已移入archive/legacy-steering-project，保留原字节用于追溯；不能将其历史状态当当前事实。


### 轮圈引导流程扩展：9点关联求交偏置

`reference_rim_guides`当前定义在引导输出之后增加`section9_offset`，使用本运行A面和轴系。`section9_offset_mm`默认-6.2mm来自原件原生参数，允许范围尚未提供；技术扰动不能解释为业务批准。该工序要求标准V5加载包含定位草图命令的AiCadNativeCommands/AiCadNativeRead DLL，中文生成曲线名按当前实测绑定。

CAD执行端单步创建和保存重开已通过，证据`migration/section-step-acceptance.json`；后续六步HTTP链、保存重开及-6.2→-6.3mm局部重跑已通过，见`migration/section-http-acceptance.json`；上游五步及原点确认保持不变。原五步HTTP证据保持原范围。更新后必须重启服务、新建任务，不能续跑旧代码签名任务。完整约束截面及完整轮圈仍未生成。


当前流程另已追加第七步`section9_profile`，消费同运行偏置件并创建25项约束轮廓。`section9_width_mm`默认13mm来自原件，业务允许范围未提供。七步HTTP及13→14mm局部重跑已验证，上游六步和确认保持不变，见migration/profile-http-acceptance.json。该结果仅覆盖9点样件轮廓，不能视为12/6点或完整轮圈完成。


### 12/6点截面接入（2026-12-06）

在原七步之后顺序登记section_sources、section12_offsets、section12_profile、section6_offsets、section6_profile。所有工序消费本运行上一工序的Part，不使用原阶段截面成品。新增section12_width_mm和section6_width_mm，默认13mm来自原件，业务允许范围未提供。五处偏置值按知识树与原Part技术复现；6点T44/W44冲突仍未关闭，不能称作业务方向批准。

十二步历史验收采用连续Part快照：6点宽度只使当时最后一步失效，前十一项输出和确认保留；修改较早步骤会重建所有消费其Part的后继步骤。这是目前文件资产依赖边界，不宣称跨分支最小几何更新。完整轮圈与DS不在本截面流程的通过范围。运行要求加载含AI CAD create internal section offset命令的新版CAA DLL；服务与宿主均核对当前绑定。

十二步真实HTTP已完成，6点宽度13→14mm仅重跑最后一步，前十一项工序产物与确认不变；三处轮廓和11项原生偏置保存重开一致。证据migration/sections-http-acceptance.json。验收后版本签名补入固定JSON，旧任务只读，后续必须启动新服务、新建任务。


### 完整轮圈工序接入（十六步，HTTP待验收）

在section6_profile之后顺序追加rim_segments、rim_end_sections、rim_bridges、rim_finish，依次消费上一工序Part，使用统一执行端保存关闭。固定构造工序参数必须为空，宽度与关联引用来自上游，不由客户端另传一套值。端面输出保留四项详细测量，并增加数值end_count用于现有规则比较器；不把布尔更新状态冒充数值检查。

6点宽度变更会失效这五步，前十一项保持；依赖回归通过。新HTTP任务8406fa4c3de64ec0b31e6151971a9bcc在reference_distance停止，原因是上一对称面工序内存检查通过但磁盘产物缺少容器，尚未执行新实体步骤。当前不能声称十六步贯通或给该任务续跑旧签名。保存核对及窗口处理状态见临时进度，原十二步证据不变。
