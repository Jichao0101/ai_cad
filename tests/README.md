# 测试职责与运行边界

从仓库根目录运行 `python -X utf8 -m unittest discover -s tests -q`。当前发现的测试文件均保留：它们保护迁入src的契约，不能按创建日期认定失效。此命令不连接真实CATIA；服务测试启动本机HTTP并替换CAD操作，模型服务测试使用本机模型替身。

| 文件 | 类别 | 保护的行为与限制 |
|---|---|---|
| [test_native_sketch_report.py](test_native_sketch_report.py) | unit | CAA中断/失败/计数不一致报告拒绝，保留单位与引用；不证明原生读取成功 |
| [test_rim_guides.py](test_rim_guides.py) | workflow_contract | 唯一有界边绑定、反向比例/双端分割、外推改参保留本运行基准 |
| [test_basis_flow.py](test_basis_flow.py) | workflow_contract | 只从六个设计输入生成基准、消费上游最近点、偏置改参保留输入和对称面 |
| [test_design_inputs.py](test_design_inputs.py) | unit | 导入前后位置/尺度变化拒绝、曲线反向和绑定契约；不替代真实复制验收 |
| [test_application_service.py](test_application_service.py) | service_contract | 认证、幂等、互斥、唯一宿主绑定、中断不重放；CAD替身 |
| [test_armature_chain.py](test_armature_chain.py) | workflow_contract | 同运行辐板供辐条消费、阶段确认和失效范围 |
| [test_capability_catalog.py](test_capability_catalog.py) | catalog | 148步映射、证据维度和实现/测试引用解析 |
| [test_model_service.py](test_model_service.py) | service_contract | 模型协议经真实回环HTTP到服务、恢复和授权确认；CAD替身 |
| [test_native_symmetry.py](test_native_symmetry.py) | unit | 关联对称基准的管柱共面校验；不证明真实特征创建 |
| [test_native_datum.py](test_native_datum.py) | unit | 关联原点/轴系的显式方向、多交点拒绝、偏置与极值侧参数；替身不计为CAD验收 |
| [test_plugin_client.py](test_plugin_client.py) | client_contract | 未知请求不重放、确认指纹及独立CATEnv原路径保留；不替代实际按钮点击 |
| [test_qwen_steering_state.py](test_qwen_steering_state.py) | service_contract | 模型上下文省略私有输入、保存产物哈希；不调用Qwen |
| [test_reference_baffle_flow.py](test_reference_baffle_flow.py) | workflow_contract | 双拔模角依赖、参数读回比较与无业务上下限处理 |
| [test_steering_bridge.py](test_steering_bridge.py) | unit | 桥接端点及截面方向、退化和输入校验 |
| [test_steering_checks.py](test_steering_checks.py) | unit | 数值比较、非法值分类和报告产物绑定；不执行几何测量 |
| [test_steering_confirmation.py](test_steering_confirmation.py) | workflow_contract | 确认指纹、版本、规则及受影响分支失效 |
| [test_steering_datum.py](test_steering_datum.py) | unit | 投影、轴向与轮廓算法及输入校验；不证明真实基准生成 |
| [test_steering_description.py](test_steering_description.py) | workflow_contract | 参数影响描述及外部资产省略；共享HTTP客户端的只读描述用例 |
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

真实CAD服务与连续链证据保留在migration中的验收索引及runs原工件；本目录测试通过不替代创建、改参、重开读回或DS验收。tests/cad/verify_automatic_cli.py仍是手套箱真实CAD及打包测试，迁移只修正案例路径，没有重跑或重打包。

test_steering_description已改用clients/cli.py经真实回环服务读取描述，保留不连接CAD、不创建任务和不读取外部资产的契约。40个真实CAD脚本移入cad，历史跨进程CLI限于cad/support；5个早期调查/重建脚本原样归档。静态迁移不增加真实CAD通过证据，历史项目说明已原样归档，旧生成包及实际部署验收仍待收口。
