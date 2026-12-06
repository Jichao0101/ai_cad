# CAA补充操作

本目录实现串行CAD执行端需要的原生操作，不编排设计流程、不管理任务或文档保存。Python通过`native_bridge.py`向当前唯一的标准CATIA V5宿主发送固定命令；命令核对文档身份，返回带宿主PID和结束记录的JSONL报告。独立读取程序的早期会话实验不再作为当前调用入口，也不作为失败时的备用路径。

## 当前操作与边界

- 草图偏置读取：读取关联源、有符号单位值及投影/求交模式。
- 外部求交偏置：在空草图内关联真实轴系、原点和方向，创建面求交偏置。
- 内部曲线偏置：在ZX定位草图内创建关联投影和内部偏置。
- 空草图定位：复用同一定位实现，支持YZ（Y/Z）及XY（Y/−X）方向，不附带创建偏置。中间段YZ毛坯、XY关联切除及双侧拔模已在标准V5中保存重开验证，第二侧拔模10°→9°改参读回通过。完整辐条尚未接入连续服务流程。

当前创建调用必须提供明确对象身份，不回退到历史阶段文件、旧BRep支撑或固定坐标。原生操作不承担完整业务验收；报告结束不代表工程检查通过。失败后先检查产物，不自动重放。

## 构建与运行

`clients/caa/prepare_build.py`及`build.cmd`构建客户端和原生框架。C++源码使用UTF-8 BOM，生成物放入隔离构建目录。使用保留CATIA原有路径的独立CATEnv启动标准V5；不得由独立会话创建或COM Dispatch启动学生版。更新DLL后须核对宿主实际加载路径，再运行CAD验证。

本次构建目录为`runs/caa-spoke-position-20261206/build/win_b64`。构建、宿主加载、界面注册、按钮实际执行分别验收，直接原生命令调用不能替代插件按钮验收。

## 验证依据

既有偏置证据见`migration/caa-positioned-section-acceptance.json`和`migration/internal-section-offset-acceptance.json`；它们记录此前版本结果，不自动证明新DLL的全部回归。当前中间段证据见`migration/generated-middle-spoke-acceptance.json`，未完成工序见`migration/generated-spoke-progress.json`，毛坯保存重开、宿主和DLL路径见`runs/spoke-middle-native-20261206/blank-readback.json`。共用定位实现更新后的两类偏置创建仍需实际回归，不沿用旧版本结论。

早期独立读取会话失败事实保留于`migration/caa-sketch-offset-progress.json`。它是历史调查证据，不能覆盖上述当前宿主调用状态。
