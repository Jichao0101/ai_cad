# 历史直接CLI流程测试

本目录按原字节保存4个早期流程测试及其support/steering_cli.py。这些脚本绕过应用服务直接调用runtime，不再作为当前客户端或兼容入口；原相对路径没有修改，不能直接运行。

当前客户端是clients/cli.py和插件任务面板，通过本地服务处理绑定、任务及确认。tests/test_application_service.py、test_model_service.py及恢复、确认、移交单元测试继续保护对应契约，但不替代旧脚本中的真实几何检查。

历史runs产物和验收事实保留。迁移前后哈希及当前路径见migration/direct-cli-archive.json；migration/path-map.json和cad-script-move.json同时保留之前的迁移位置。此次没有运行CAD，没有提升服务真实流程验收等级。
