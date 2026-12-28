# Windows 开发包

构建机使用项目独立虚拟环境、匹配标准 V5 的 CAA API、RADE 和 MSVC。先按 [开发手册](../docs/agent-runbook.md) 安装项目依赖，再安装构建依赖。工程师安装发行包时无需 Python 和编译工具。

```powershell
.\.venv\Scripts\python.exe -m pip install -r packaging/requirements.txt
.\.venv\Scripts\python.exe -B packaging/build.py --version 2.0.3
```

示例版本号按发行计划替换。构建器在 runs 下隔离编译原生插件及 Cython 模块，封装 Skill 和工作流资源，冻结程序，生成中文用户指南并校验压缩包。成品位于 delivery 目录。构建不会安装产品，也不会连接 CATIA。包内资源仍可被有本机权限的人分析，禁止放入密钥、数模和项目运行记录。

验收时将 ZIP 完整解压到安装目录之外，运行 ai-cad.exe。使用独立环境启动标准 V5，点击方向盘按钮，核对服务与宿主绑定以及阶段报告。升级和卸载前保存工作并关闭宿主及面板，再从解压目录启动维护窗口。卸载仅移除登记且未修改的程序文件和专用启动入口，默认保留用户配置及工程产物。
