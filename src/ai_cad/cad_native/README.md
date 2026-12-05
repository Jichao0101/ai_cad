# CAA补充操作

本目录存放CAD适配层所需的原生C++源码，和客户端插件职责分开。当前AICADNative只实现指定Part的草图偏置读取器：独立只读会话中获取关联源、带单位的偏置值、转角与外部投影/求交模式。它不编排工序、不管理任务状态、不连接交互宿主，也不包含偏置创建功能。Python包发现排除此CAA工程，原生生成物由隔离构建目录管理。

`clients/caa/prepare_build.py`和build.cmd负责构建两个框架。源码以带BOM的UTF-8保存，避免本机编译器默认936代码页误解析中文注释。产物为win_b64/code/bin/AiCadSketchInspect.exe；参数为输入CATPart和不存在的报告路径。报告采用逐行JSON，末条complete=true且进程正常退出才表示读取结束；它不代表指定业务对象一定存在或已经通过工程检查。程序拒绝覆盖既有报告，来源文档按只读打开，禁止保存。

显式集成入口为`tests/cad/inspect_native_sketch_offsets.py`，参数为`--source`、`--runtime`、`--run-dir`、`--base-env`。运行目录必须为新目录；它生成独立CATEnv、保留CATIA搜索路径、记录原调用PID并核对来源前后哈希。超时后观察原进程，不自动重放。当前仅构建与已有文件保护已通过，Create_Session返回0x80004005；完整读取、对象引用身份和偏置创建均待验证。证据索引为migration/caa-sketch-offset-progress.json，不作为生产可用入口。
