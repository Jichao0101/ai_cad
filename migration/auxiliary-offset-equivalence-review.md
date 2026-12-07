# 辅助曲面偏置等效性核对（2026-12-07）

当前任务是解释新建偏置与参考特征的结果差异。默认创建及保存重开成功，不代表几何等效；执行器恢复也不能替代偏置结果检查。实际试验仍以 `auxiliary-offset-validation.json` 引用的报告为准。

## 历史实现能借鉴什么

本次直接读取用户指定目录 `D:/ai_cad_requirements/AI_CAD/construct_steps-handleBase/construct_steps-handleBase` 的 `_handlers.py` 与 `step_0651_GSMOffset_BSurface_Handle.json`。

`create_offset` 先用 AddNewOffset 创建，再比较结果几何；比较失败且模板存在时，`create_offset_from_template` 粘贴原生特征并替换支撑引用。这提供了“显式参数之外还可能有原特征配置差异”的诊断方向，但不能作为已验证的重建方案：该 JSON 的 native_offset_template 为 null，replay_verified 为 false，导出错误明确为模板期望复制两个对象、实际只有一个。其原生配置为常量类型 0、偏置 4 mm、反向、SuppressMode=false、异常面数 0，与当前含异常面列表的两项偏置也不同。

因此不迁入模板回退，不将复制原件包装为生产生成能力。后续若使用模板，仅用于隔离算法配置差异的对照。

## 已排除与待核对的设置

本机 `D:/catia/CATGSMIDLItf/PublicInterfaces/CATIAHybridShapeFactory.idl` 的 AddNewOffset 文档明确：iPrecision 已不再使用，改变其值不影响输出。因此历史 0.001 与当前 0.0 不应作为调整方向。

`D:/catia/CATGSMUseItf/PublicInterfaces/CATIGSMUseOffset.h` 提供 GetOffsetType、GetOffsetDeviation、GetRegularizationType、GetSuppressModeValue，以及原生异常面列表。当前 COM 创建路径没有读取前三项，布尔 SuppressMode 也不能表达 CAA 的全部模式。尚未读回原件及新建件这些值，不能宣布设置遗漏就是面积残差的根因。

[曲面偏置帮助](https://catiahelp.azurewebsites.net/English/GsdUserMap/gsd-t-Surface-Offset.htm)说明：异常子元素列表在更新时稳定，但重新创建时可能不同；在定义窗口修改输入会重新初始化列表，而修改树中偏置参数不会。平滑还区分 None、Automatic、Manual；正则化用于后两者。这说明人工操作与参数赋值的路径也需要区分，并不证明当前零件具体采用哪种模式。

## 下一项有限验证

复用宿主内 CAA 边界，只读比较两项参考偏置及重建偏置的类型、偏差、正则化、整数抑制模式和异常面数量。若设置不同，先对同一支撑、同一距离做一次明确设置对照；若一致，再比较实际结果面域及特征更新版本，不能继续盲试距离或精度。面积一致也不足以单独证明面域等效。

保留既有控制结论：底罩 3→3.1 mm 在原件上同样失败，不能把此失败独归于新原子；桥接 6.2→6.3 mm 的新建特征保存重开通过，但与参考面积仍不同。暂无生产选区和检查对象资料是用户已确认的业务缺项，与本次可继续调查的原子等效性问题分开维护。0145–0148 不升级为完成或 DS 通过。
