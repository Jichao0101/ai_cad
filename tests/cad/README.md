# 显式运行的真实CAD验证

## G3、G4 自动识别与完整构建

先用带 AI CAD 插件的标准 V5 启动唯一测试会话。下列命令在代码仓根目录执行，PID 和变体路径按实际替换。用 G4 时选择 c936 开头的变体。两次任务之间关闭已保存的上一件阶段窗口，避免同源文档标识冲突。

```powershell
$env:PYTHONPATH='src;.'
$trial=(Get-Item runs/v031-real-G3/*/*/state.json).FullName
.\.venv\Scripts\python.exe -X utf8 tests/cad/verify_automatic_variant.py <PID> (Get-Item runs/geometry-G3-298*).FullName $trial
```

服务从变体 empty.json 的文件和对象角色起步，实时读取 A 面和求交。仅在等待指定试验值时按同名键使用历史任务参数和 migration/g3-derived-centers.json 中的试验值，四次阶段确认仅用于技术验证。检查 automatic.json、bridge.json、latest.json、verified.json 及最终版本的工程报告。缺少试验值会暂停，保持相同宿主和输入时可在命令末尾追加本次输出目录继续。技术错误、检查失败、执行结果未知均停止，禁止把试验值当成业务标准。

## 历史手动对照（G3、G4 从空选区验证）

在独立的标准 V5 测试会话中，使用已完成候选采集的变体目录。先设置 `$env:PYTHONPATH='src'`，再运行 `.\.venv\Scripts\python.exe -m tests.cad.verify_variant_flow --pid <标准V5进程号> --fixture <变体目录> --panel-selection --auto-confirm-technical`。文件及七个对象角色已经绑定，依次在产品选区窗口中选择轮圈引导边、辐条边界与锚点、截交曲线。取消会停止提交。运行目录保留两个候选目录及选择进度。该入口仅自动确认技术测试阶段，未覆盖 CAA 按钮和客户新件验收。

轮圈暂停时先核对本次端面和桥接文件的哈希、端面重开标记及四个闭合点的关联记录，再将该阶段的任务版本和测量保存到 `rim-bridge-evidence.json`。完成辐板改参恢复后再次核对文件和记录是否保留。桥接文件在此处只核对文件哈希和创建记录，改宽后的真实重开另验。

G4 保留切口专项可在生成变体时使用 `--separate-datums`，验收时追加 `--require-retained-split`。重开后须找到跨切口的唯一两段，且与十二点引导链前两段一致。已知变换对照另用 `--oracle <对照文件>` 替换 `--panel-selection`，两种结果分开记录。

本目录保留原tools中的几何验收脚本，便于按能力缺项选择已有用例；不由默认unittest发现执行。脚本直接调用CAD适配或历史执行器，属于开发集成测试，不是产品客户端，也不代表完整SOR或DS验收。

运行前先查migration/cad-script-current-audit.json。原盘点49份脚本中35份包含直接GetActiveObject，4份依赖归档流程（后续逐项迁移记录以清单为准）；这些用例尚需迁移或复核宿主/文档绑定，不能仅因位于tests/cad就直接运行。仅在需要相应证据且入口核对完成后，从仓库根目录使用源码虚拟环境显式执行；不批量重跑已通过用例。

旧support/steering_cli.py及其4个直接运行时流程测试已归档至archive/legacy-direct-cli-tests，不再维护旧JSON入口。日常任务统一使用clients/cli.py或模型客户端，经本地服务核对宿主与文档。恢复、确认和移交契约测试保留；归档不代表当前服务已通过这些旧脚本的全部真实CAD几何检查。

迁移按实际模块调用、测试断言及输入路径登记于migration/cad-script-move.json；修复了verify_steering_retry对已拆出runtime.baffle的引用。verify_v5_line和reset_v5_part仍分别负责创建并保持可见、恢复自己生成的空Part。verify_automatic_cli仍会构建手套箱并测试打包，只有需要该验收时才执行。

本次只核对语法、引用、路径和服务描述契约，没有重新执行这些CAD脚本，不将静态迁移记作真实几何通过。

`verify_native_symmetry.py`现包含对称面、原点/轴系和距离参考的连续夹具流程。首次输入SaveAs失败后未重跑全流程；同一未保存Part内的生产函数创建/改参证据见`migration/native-symmetry-progress.json`与`migration/native-datum-progress.json`。须先解决保存问题再执行保存重开验收；不能将单函数实测记为持久流程消费。

`verify_native_basis_inputs.py --manifest <已绑定的来源清单> --in-memory`从真实样件只导入六个设计输入，再生成基准；保留工作文档、原件不保存。省略`--in-memory`才执行保存重开，目前未通过该部分。当前样件实测经历极值侧和非共面平面设置的有界恢复，原始失败与成功报告均由`migration/native-basis-inputs.json`引用；不得重写为首次全流程一次通过。

`verify_rim_guides.py --document <本运行基准文档名> --reference-report <参考引导线测量报告>`只对明确指定且尚未包含B30的工作Part运行。它创建12/9/6点引导线并验证外推、比例点及裁剪的更新，恢复参数后保持文档打开；当前不执行保存重开。首次搜索引用被多重提取编辑接口拒绝，改用当前A面有界拓扑引用后通过；9点比例改参另在同一已建模型完成，避免重复创建。原报告与后续报告由`migration/rim-guides-progress.json`分别绑定，合并后的脚本未重新整套运行。

早期独立会话的读取启动脚本及AiCadSketchInspect.m已移至archive/standalone-caa-inspection，仅保留调查历史，不作为运行入口。当前读取使用标准V5宿主内的原生命令，见src/ai_cad/cad_native/README.md；报告解析测试直接依赖ai_cad.native_report，不经归档脚本导入。

轮圈引导读回脚本已改用task.json的runtime_root，支持与服务任务目录分离的业务输出路径。文件夹具已验证外置目录发现与哈希校验后到达被替换的CAD连接边界；未执行真实重开或几何测量。

2026-12-09：合成曲面主演示demo_steering_surface.py已归档到archive/legacy-steering-project，当前产品使用插件/服务登记流程；不再运行旧演示补充产品验收。其steering_surface_demo_flow.json夹具仍供test_steering_spoke_layout单元回归使用，历史CAD结果保留。
