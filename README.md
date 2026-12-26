# AI CAD 2.0

产品仓分支 `v2/develop`，独立工作树 `D:\ai_cad_2.0`。基线来自 `8edcfba`，只继承配置保护约定和 Git 历史。旧版本仅用于测试对照。新版本独立安装、运行和验收。

## 架构

```text
clients/
  cli/                      离线装配检查
  caa/                      标准 V5 插件入口边界，待实现
  panel/                    设计任务面板边界，待实现
src/ai_cad/
  bootstrap/                显式装配后端与授权清单
  application/              Controller 接纳任务、限制权限
  contracts/                工具、任务与图状态的数据契约
  agent/                    根据观察提出下一项操作
  workflow/                 确定性操作和评价节点
  runtime/                  LangGraph 父子图编译与统一调度
  core/                     Capability Executor 校验及受控调用
  operators/                可复用工程操作，待迁入
  backends/
    model/                  模型适配边界
    knowledge/              本地知识检索边界
    catia/                  CAD 操作及标准 V5 接口适配边界
  domain/steering_wheel/    原始面、修复面与发泡设计面身份
skills/cad_design/           唯一通用 CAD Skill 草案
tests/                      架构约束、控制行为与后续工程验证
packaging/                  产品构建边界，待实现
runs/                       本地证据和缓存，Git 忽略
```

客户端 → Controller → 共享图运行时 → 能力执行器 → 后端。模型节点只提交结构化请求，工程节点通过受控接口取得证据。CAD 后端向上提供观察、构造、测量和工作区操作，向下由适配层串行调用 COM 或 CAA。图状态不保存宿主对象。静态注入取代动态插件发现。每次运行只有一个调度者，禁止导入原产品模块、调用旧 HTTP 服务或把旧 Runtime 包进节点。

## 本地复现

在工作树根目录使用 Windows x64 Python 3.13。依赖按锁文件安装。以下命令仅检查架构，使用静态替身，无需打开 CATIA、模型或任何产品服务。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py313.lock
.\.venv\Scripts\python.exe -m pip check
$env:PYTHONPATH = (Resolve-Path .\src).Path
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B -m clients.cli
```

当前只开放只读替身路径。尚未完成持久等待、完整授权、实机写入及验收。阶段记录见 [进度](docs/progress.md)。正式环境纯本地，禁止自动读取其他目录的配置。参见 [开发约定](AGENTS.md)。
