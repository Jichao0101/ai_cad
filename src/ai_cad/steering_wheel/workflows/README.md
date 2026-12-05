# 登记的方向盘局部流程

服务启动配置为clients/workflows.json。调用方提交登记名称和宿主绑定；不提交任意脚本路径。永久架构和HTTP操作示例见仓库README。

| 登记名称 | 输入和生成范围 | 保留边界 |
|---|---|---|
| reference_baffle | 原step2→关联辐板草图、实体、双侧拔模及组合 | 继承轮圈及基准；不是从CAS生成 |
| reference_spoke | 原step3→定位体、关联样条/Fill/封闭、组合镜像 | 对照回归流程，不作为连续链上游 |
| reference_armature | 原step2→本运行辐板→定位体→曲面桥接及组合 | 真实轮圈/基准输入链和完整工程检查仍未实现 |

参数范围缺项不能解释为业务批准。辐板90°→9°是已有技术失败恢复试验，张力0.8→0.9是局部改参试验，不是DS优化目标。执行器按依赖决定回退；检查失败与技术错误分开，自动技术确认依用户授权绑定版本/指纹。

这些JSON包含当前本机输入清单及哈希，业务Part不随源码/开发包分发。新环境须准备相同输入或经审核登记新输入版本，不能简单忽略哈希。改变流程或代码后旧运行只读保留。

旧直接CLI请求、独立源对象定义、早期实施记录及局部操作说明已移入archive/legacy-steering-project，保留原字节用于追溯；不能将其历史状态当当前事实。


### 轮圈引导流程扩展：9点关联求交偏置

`reference_rim_guides`当前定义在引导输出之后增加`section9_offset`，使用本运行A面和轴系。`section9_offset_mm`默认-6.2mm来自原件原生参数，允许范围尚未提供；技术扰动不能解释为业务批准。该工序要求标准V5加载包含定位草图命令的AiCadNativeCommands/AiCadNativeRead DLL，中文生成曲线名按当前实测绑定。

CAD执行端单步创建和保存重开已通过，证据`migration/section-step-acceptance.json`；后续六步HTTP链、保存重开及-6.2→-6.3mm局部重跑已通过，见`migration/section-http-acceptance.json`；上游五步及原点确认保持不变。原五步HTTP证据保持原范围。更新后必须重启服务、新建任务，不能续跑旧代码签名任务。完整约束截面及完整轮圈仍未生成。


当前流程另已追加第七步`section9_profile`，消费同运行偏置件并创建25项约束轮廓。`section9_width_mm`默认13mm来自原件，业务允许范围未提供。七步HTTP及13→14mm局部重跑已验证，上游六步和确认保持不变，见migration/profile-http-acceptance.json。该结果仅覆盖9点样件轮廓，不能视为12/6点或完整轮圈完成。
