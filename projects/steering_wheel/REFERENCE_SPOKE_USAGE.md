# 真实 step3→step4 辐条运行

在 CATIA V5 R2022 中，从原始 step3 创建三段定位体、十二条关联样条、十二张 Fill、两段封闭实体，再按原件顺序组合和整体镜像。使用本地脚本执行，不需要模型 API。原始输入只读，执行器为各检查点创建唯一命名副本。

## 默认构建与查看

先打开 CATIA，在 `D:\ai_cad` 的 PowerShell 执行：

```powershell
$python = 'D:\ai_cad\.venv\Scripts\python.exe'
$state = (& $python -X utf8 .\tools\steering_cli.py start .\projects\steering_wheel\reference_spoke_start.json) | ConvertFrom-Json
$state.status
$model = Join-Path $state.run_directory $state.outputs.step4_part.file
$model
```

本样件默认技术检查通过后返回 `waiting_confirmation`。在 CATIA 中打开 `$model`，展开主 Body：顺序应为 `Assemble.轮圈 → Assemble.辐板 → Assemble.辐条 → 使用XOZ平面镜像轮圈实体`。辅助几何隐藏；可旋转模型检查平面内收窄和高度方向过渡，展开辐条下的五个组合分支查看原生历史。

不要将 `waiting_confirmation` 当作人工已确认或 DS 已通过。本阶段尚无业务允许范围和 DS 判据，报告保持 `not_evaluated`。默认件与原件的形状对照及历史表达差异见 [STEP34_RECONSTRUCTION.md](STEP34_RECONSTRUCTION.md)。

## 同一运行改参，只重建受影响阶段

当前开放 `first_spline_start_tension`，对应原件“样条线.1”首端张力，默认 0.8。以下 0.9 仅是已验证的手动流程试验值，不是批准的业务范围。

```powershell
$request = Join-Path $state.run_directory 'resume-request.json'
@{
    run_directory = $state.run_directory
    expected_revision = $state.revision
    parameter_changes = @{ first_spline_start_tension = 0.9 }
} | ConvertTo-Json -Depth 10 | Set-Content $request -Encoding utf8
$state = (& $python -X utf8 .\tools\steering_cli.py resume $request) | ConvertFrom-Json
$state.recovery
$model = Join-Path $state.run_directory $state.outputs.step4_part.file
```

执行器保留 `locators`，重建 `bridges` 和 `assembly`，生成新的输出和确认报告。检查规则及原件保持不变；已试过的参数组合不会重复执行。若运行返回 `check_failed`，先读取 `$state.check`，再根据实际原因提交一个参数；若为 `execution_error`，读取 `$state.error`，不能把接口错误包装成业务检查失败。

本次实测 0.8→0→0.9 均成功。张力 0 被 CATIA 接受，不能用它演示失败。先前默认联调中的 Body 未整体更新检查曾真实阻止下游执行，修复是补齐阶段更新，未修改检查规则；它不是参数恢复案例。

## 执行阶段与检查点

| 阶段 | 实际操作 | 参数变化后的行为 |
| --- | --- | --- |
| locators | 60mm辐板调整；中间/辐板/轮圈段关联轮廓、边界保留及双侧拔模 | 张力变化时保留文件和哈希 |
| bridges | 样条端点与切向绑定、Fill支撑、Join和CloseSurface；逐点读回张力 | 从定位体检查点重建 |
| assembly | 五段组合，插入整体镜像之前；隐藏辅助几何 | 随桥接失效重建 |

源码入口是 `runtime.py` 中三个 `reference_spoke_*` 工序，构造实现位于 `reference_spoke.py`、`reference_spoke_bridges.py`；流程和固定检查位于 `reference_spoke_flow.json`。执行步骤、原件引用、构造差异及视频时间点集中维护在 [STEP34_RECONSTRUCTION.md](STEP34_RECONSTRUCTION.md)。

如需提交人工确认，使用现有 `steering_cli.py confirm`，绑定当前 `revision` 和 `pending_confirmation.fingerprint`。仅在实际检查者确认后填写 `confirmed_by`；本轮自动运行没有代替用户确认。
