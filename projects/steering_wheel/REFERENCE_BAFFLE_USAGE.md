# 真实 step2→step3 辐板流程

本入口从给定 step2 原生历史重建关联草图、凸台、圆角、两侧拔模、组合及镜像。两侧拔模通过两个原生单侧 Draft 实现，较参考件多一个特征及局部分割面；本样件已完成默认值、第二侧 9° 和保存重开的对照。它不是整个方向盘或 DS 验收入口。

先打开 CATIA V5。以下命令在 `D:\ai_cad` 的 PowerShell 执行；不调用模型 API。输入路径和 SHA256 记录在 `reference_baffle_flow.json`，默认第二侧角度 10° 来自原件，业务允许范围尚未提供。省略范围意味着只校验有限数值，并继续进行实际 CAD 与参数读回检查，不代表任意数值都能用于设计。

## 默认重建

```powershell
$python = 'D:\ai_cad\.venv\Scripts\python.exe'
$state = (& $python -X utf8 .\tools\steering_cli.py start .\projects\steering_wheel\reference_baffle_start.json) | ConvertFrom-Json
$state.status
```

正常结果为 `waiting_confirmation`。每阶段资产、检查报告和状态均写入返回的 `run_directory`。草图、实体、组合镜像三个步骤由执行器按固定依赖执行，不需要模型逐步调用。

## 演示真实检查失败和局部恢复

这里的 90° 只用于重现已观察到的 CATIA 参数替换行为，不是业务设计值：该样件创建第二侧拔模时，请求 90° 被 CATIA 替换为 5°，即使更新成功也必须判失败。固定规则要求两个请求角度与读回值在 1e-9° 数值容差内一致；此容差只服务执行一致性，不是 DS 设计容差。

```powershell
$request = Get-Content .\projects\steering_wheel\reference_baffle_start.json -Raw | ConvertFrom-Json
$request.parameters = @{ draft_second_angle_deg = 90 }
$request | ConvertTo-Json -Depth 10 | Set-Content .\runs\baffle-request.json -Encoding utf8
$state = (& $python -X utf8 .\tools\steering_cli.py start .\runs\baffle-request.json) | ConvertFrom-Json
$state.status  # check_failed，停在solid，不生成最终组合或人工确认

@{
  run_directory = $state.run_directory
  expected_revision = $state.revision
  parameter_changes = @{ draft_second_angle_deg = 9 }
} | ConvertTo-Json -Depth 10 | Set-Content .\runs\baffle-request.json -Encoding utf8
$state = (& $python -X utf8 .\tools\steering_cli.py resume .\runs\baffle-request.json) | ConvertFrom-Json
$state.recovery
```

恢复自动保留 `profile`，只执行 `solid` 和 `assembly`；输入 step2 也保持不变。调用方不能在续跑时改变检查条件或指定任意回退位置。9°是用户授权的流程试验值，来源于原件第二侧角度这一真实可变量，不是已批准的业务下限。

## 肉眼检查与人工确认

```powershell
$model = Join-Path $state.run_directory $state.outputs.step3_part.file
$model
$report = Join-Path $state.run_directory $state.pending_confirmation.report
$report
```

在 CATIA 打开 `$model`，检查主 Body 的轮圈/辐板组合及镜像。辅助几何已隐藏，原生历史仍保留。此时状态必须为 `waiting_confirmation`。阅读 `$report` 后，由人明确确认再执行：

```powershell
@{
  run_directory = $state.run_directory
  expected_revision = $state.revision
  fingerprint = $state.pending_confirmation.fingerprint
  confirmed_by = '填写实际确认人及确认范围'
} | ConvertTo-Json -Depth 10 | Set-Content .\runs\baffle-confirm.json -Encoding utf8
$state = (& $python -X utf8 .\tools\steering_cli.py confirm .\runs\baffle-confirm.json) | ConvertFrom-Json
$state.status  # completed；ds_status仍为not_evaluated
```

确认绑定模型、输入、参数及报告版本。模型变更后旧确认不能复用；不能由 Skill 或模型代填人的确认。不要保存或编辑执行器已登记的检查点文件，改参通过 `resume` 进行。

## 本轮实测

主运行：`runs/steering-54fc22c29c8b404a8620bdc3f7868d15`。90°检查失败后改为9°，保留输入和草图，测量与独立同参干净构建一致。保存重开后两侧10°/9°，总量205282.0426273626mm³，面积91653.95959921394mm²。用户已在当前对话肉眼检查并确认本轮流程测试，最终revision 11、completed；不是DS批准。

证据：该目录的 `failed-state.json`、`recovery-validation.json`、`reopen-validation.json` 和 `state.json`。默认10°与原step3对照见 `runs/reference-baffle-20261128-145702-890115/assembly-comparison.json`。构造差异及失败历史见 `STEP23_RECONSTRUCTION.md`。
