# 测试职责与运行边界

从仓库根目录运行 `python -X utf8 -m unittest discover -s tests -q`。当前发现的测试文件均保留：它们保护迁入src的契约，不能按创建日期认定失效。此命令不连接真实CATIA；服务测试启动本机HTTP并替换CAD操作，模型服务测试使用本机模型替身。

| 文件 | 类别 | 保护的行为与限制 |
|---|---|---|
| [verify_rim_guides_readback.py](cad/verify_rim_guides_readback.py) | real_cad_integration | Read saved final reference_rim_guides output, basis and guide measurements at 5mm and 6mm; no DS |
| [test_application_service.py](test_application_service.py) | service_contract | 认证、幂等、互斥、唯一宿主绑定、中断不重放；CAD替身 |
| [test_armature_chain.py](test_armature_chain.py) | workflow_contract | 同运行辐板供辐条消费、阶段确认和失效范围 |
| [test_baffle_profile_measurement.py](test_baffle_profile_measurement.py) | cad_contract | 实际辐板六边轮廓、闭合、有符号尺寸和缺测分类；COM替身。 |
| [test_basis_flow.py](test_basis_flow.py) | workflow_contract | 设计输入隔离、上游种子消费与偏置重跑范围 |
| [test_cad_persistence.py](test_cad_persistence.py) | unit | 保存无效不得让内存测量成为已完成工序的证据。 |
| [test_cad_presentation.py](test_cad_presentation.py) | cad_contract | Empty-body presentation and solid measurement error propagation; CAD mocks |
| [test_capability_catalog.py](test_capability_catalog.py) | catalog | 148步映射、证据维度和实现/测试引用解析 |
| [test_clearance_scope.py](test_clearance_scope.py) | unit | 完整结果Body不能被最后一个镜像半体替代。 |
| [test_client_entrypoint.py](test_client_entrypoint.py) | client_contract | 任意cwd下解析五个真实子命令；不启动CAD/服务/GUI/模型请求。 |
| [test_deployment_paths.py](test_deployment_paths.py) | unit | 业务文件迁移只改变位置，不改输入身份或规则。 |
| [test_design_inputs.py](test_design_inputs.py) | unit | 输入几何位置/尺度保持及绑定契约 |
| [test_development_package.py](test_development_package.py) | packaging_contract | 验证开发包包含真实流程运行资源；不生成包或声称部署验收。 |
| [test_execution_signature.py](test_execution_signature.py) | unit | 源码及冻结签名、搬迁稳定性与篡改/越界拒绝 |
| [test_frozen_client_config.py](test_frozen_client_config.py) | client_contract | 独立CATEnv客户端路径配置；不启动宿主，不证明DLL构建。 |
| [test_generated_armature_flow.py](test_generated_armature_flow.py) | workflow_contract | 新骨架流程的输入闭环和局部失效契约；不以此代替CAD验收。 |
| [test_model_client_paths.py](test_model_client_paths.py) | client_contract | 模型客户端显式资源配置，不调用模型或CAD。 |
| [test_model_service.py](test_model_service.py) | service_contract | 模型协议经真实回环HTTP到服务、恢复和授权确认；CAD替身 |
| [test_multi_extract.py](test_multi_extract.py) | unit | 显式种子与传播、约束数读回；COM替身 |
| [test_native_bridge.py](test_native_bridge.py) | client_contract | 原生命令参数与目标绑定、完成报告及失败不重放；桥接替身 |
| [test_native_datum.py](test_native_datum.py) | unit | 显式方向、交点唯一性及距离构造参数契约；不验证CAD |
| [test_native_sketch_report.py](test_native_sketch_report.py) | unit | CAA失败/截断报告拒绝及单位/引用保留，不证明原生读取 |
| [test_native_symmetry.py](test_native_symmetry.py) | unit | 管柱与对称面的几何一致性；不验证CAD |
| [test_packaged_resources.py](test_packaged_resources.py) | packaging_contract | 从独立ZIP包读取固定资源；不是PyInstaller或真实CAD验收。 |
| [test_plugin_client.py](test_plugin_client.py) | client_contract | 未知请求不重放、版本/指纹确认、CATEnv保留原路径 |
| [test_proposal_service.py](test_proposal_service.py) | service_contract | 服务持有提案与审阅；替身模型不构成Qwen或CAD验收。 |
| [test_qwen_steering_state.py](test_qwen_steering_state.py) | service_contract | 模型上下文省略私有输入、保存产物哈希；不调用Qwen |
| [test_reference_baffle_flow.py](test_reference_baffle_flow.py) | workflow_contract | 双拔模角依赖、参数读回比较与无业务上下限处理 |
| [test_rim_guides.py](test_rim_guides.py) | workflow_contract | 真实轮圈引导绑定、分段方向和改参依赖；不替代CAD验收 |
| [test_section_offset.py](test_section_offset.py) | workflow_contract | 截面工序依赖与业务边界；实际创建证据另存真实CAD报告。 |
| [test_section_pair_profiles.py](test_section_pair_profiles.py) | workflow_contract | 截面宽度依赖、自交与凹轮廓、来源尺寸约束 |
| [test_section_profile.py](test_section_profile.py) | workflow_contract | 真实样件配置的驱动/参考语义及局部重跑契约。 |
| [test_service_instance.py](test_service_instance.py) | process_integration | 实际Windows内核互斥验收；不启动CATIA或提交CAD任务。 |
| [test_setup_launcher.py](test_setup_launcher.py) | client_contract | 启动配置契约；不启动CATIA、模型服务或实际GUI。 |
| [test_spoke_edge_binding.py](test_spoke_edge_binding.py) | unit | 边身份必须唯一；无法确认时在创建切除草图前停止。 |
| [test_stage_artifacts.py](test_stage_artifacts.py) | workflow_contract | 阶段索引与失效输出刷新、不复制CATPart；文件夹具 |
| [test_steering_bridge.py](test_steering_bridge.py) | unit | 桥接端点及截面方向、退化和输入校验 |
| [test_steering_checks.py](test_steering_checks.py) | unit | 数值比较、非法值分类和报告产物绑定；不执行几何测量 |
| [test_steering_confirmation.py](test_steering_confirmation.py) | workflow_contract | 确认指纹、版本、规则及受影响分支失效 |
| [test_steering_datum.py](test_steering_datum.py) | unit | 投影、轴向与轮廓算法及输入校验；不证明真实基准生成 |
| [test_steering_description.py](test_steering_description.py) | workflow_contract | 参数影响描述及外部资产省略；共享HTTP CLI不连接CAD或创建任务 |
| [test_steering_flow.py](test_steering_flow.py) | unit | 依赖排序、参数解析、分支保留及非法图 |
| [test_steering_guide_trim.py](test_steering_guide_trim.py) | unit | 截面和裁剪区间校验；不证明CATIA裁剪结果 |
| [test_steering_handover.py](test_steering_handover.py) | workflow_contract | 开发交付资产哈希、路径与完成状态；临时文件替身 |
| [test_steering_inputs.py](test_steering_inputs.py) | unit | 输入清单和对象唯一定位；COM集合替身 |
| [test_steering_placement.py](test_steering_placement.py) | unit | 局部坐标放置和旋转校验 |
| [test_steering_retry.py](test_steering_retry.py) | workflow_contract | 技术失败预算、既有资产保留与过期拒绝；操作替身 |
| [test_steering_solid_domains.py](test_steering_solid_domains.py) | unit | STEP实体域解析；不替代CATIA几何连通性验收 |
| [test_steering_spoke_layout.py](test_steering_spoke_layout.py) | workflow_contract | 布局依赖、源对象保留和演示/业务区分 |
| [test_steering_surface_spoke.py](test_steering_surface_spoke.py) | unit | 曲面边界缺项和显式容差；不证明真实Fill成功 |
| [test_steering_symmetry.py](test_steering_symmetry.py) | unit | 平移旋转对称平面及配对算法 |
| [test_steering_versions.py](test_steering_versions.py) | workflow_contract | 代码、规则和输入版本隔离 |
| [test_surface_offset.py](test_surface_offset.py) | unit | 显式异常面及Constant桥接、失败不降级；COM/CAA替身 |

真实CAD服务与连续链证据保留在migration中的验收索引及runs原工件；本目录测试通过不替代创建、改参、重开读回或DS验收。tests/cad/verify_automatic_cli.py仍是手套箱真实CAD及打包测试，迁移只修正案例路径，没有重跑或重打包。

test_steering_description已改用clients/cli.py经真实回环服务读取描述，保留不连接CAD、不创建任务和不读取外部资产的契约。40个真实CAD脚本移入cad，历史跨进程CLI已由archive/legacy-direct-cli-tests保存，不再是当前入口；5个早期调查/重建脚本原样归档。静态迁移不增加真实CAD通过证据，历史项目说明已原样归档，旧生成包及实际部署验收仍待收口。

当前自动化测试归属见migration/test-inventory.json，记录职责、方法名及源码哈希。本轮只静态刷新清单，不新增通过证据；tests/cad脚本不由unittest自动执行，也不因列入清单视为当前环境可用。
