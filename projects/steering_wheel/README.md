# 方向盘流程配置

当前架构、服务和模型客户端操作见[仓库README](../../README.md)。本目录暂存已登记流程配置；生产Python实现已迁入src/ai_cad/steering_wheel，Skill已迁入skills/steering-wheel-design。

- reference_baffle_flow.json：step2→辐板局部链。
- reference_spoke_flow.json：原step3→辐条局部链，保留作对照回归。
- reference_armature_flow.json：同运行辐板→辐条连续链，外部阶段输入仅为step2。
- REFERENCE_BAFFLE_USAGE.md、REFERENCE_SPOKE_USAGE.md：历史直接CLI局部验证说明，待目录整理时分类归档；当前调用统一服务。

旧模型入口和旧操作长文已归档到archive/legacy-model-cli，仅用于追溯，不作为当前启动入口。历史验证事实不变。当前流程仍继承step2中的轮圈与基准，不是完整SOR或DS验收。
