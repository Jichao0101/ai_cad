# 旧模型直接CLI入口（归档）

2026-12-05由clients/model_cli.py和src/ai_cad/model_adapter.py替代。这里保留旧代码和当时操作说明供追溯，旧相对路径不作为现行运行入口。原模型状态隐私及文件哈希测试已迁到服务model_context，契约仍受tests/test_qwen_steering_state.py保护。

当前实现只向模型开放参数提案；执行、轮询、授权确认和错误处理经HTTP服务完成。旧脚本中的subprocess/COM调用不再用于生产或当前开发模型验证。
