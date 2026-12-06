# 登记的方向盘流程

当前入口以clients/workflows.json为准，只登记从允许设计输入开始的新链。调用方提交登记名称和宿主绑定，不提交任意脚本路径。原阶段件流程的参数与证据归档于archive/steering_workflows，不再提供兼容执行入口。

| 登记名称 | 生成范围 | 实测与未完成项 |
|---|---|---|
| reference_basis | 六输入→关联对称、距离参考、原点/轴系 | 已有样件构造和保存证据；不等同CAS工程检查 |
| reference_rim_guides | 六输入→引导/三截面→完整轮圈，十六步 | HTTP、保存重开及6点宽度局部重跑通过，见migration/rim-http-acceptance.json |
| reference_rim_baffle | 六输入→轮圈→辐板，十九步 | HTTP、保存重开及双侧拔模参数局部重跑通过，见migration/rim-baffle-acceptance.json；完整骨架见下行 |

| reference_generated_armature | 六输入→轮圈/辐板→三定位段/曲面桥接→镜像组合→开关距离测量，二十三步 | HTTP、保存重开及张力局部重跑通过，22步生成/局部重跑见migration/generated-armature-http-acceptance.json；23步环境消费见migration/switch-environment-consumption.json，零距离仅表接触/相交，无业务判据或DS批准 |

参数缺少业务范围仍不表示业务批准；Q04/Q05、上游拓扑更新、环境消费者及DS尚未关闭。各工序消费同运行上游Part；较早工序改变会使依赖其Part快照的下游失效，不宣称跨分支最小几何更新。

标准V5需加载已验证定位草图和内部偏置命令的CAA DLL。服务、宿主和目标文档须核对；代码或固定JSON变更后旧任务只读。重复请求查询原回执，禁止在未知结果下重放。

此前五/六/七/十二步及保存故障的阶段说明保存在archive/steering_workflows/README-before-retirement.md；验收索引及runs原产物不删除。这些历史范围不覆盖当前二十三步样件流程，也不代表DS通过。
