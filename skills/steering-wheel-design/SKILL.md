---
name: steering-wheel-design
description: 将方向盘骨架设计要求转换为已登记流程的参数；依据实测检查提出单参数恢复建议，区分技术失败、缺输入和阶段确认。
---

# 方向盘设计参数与恢复

使用宿主提供的workflow和state决定本次参数建议。workflow来自服务已登记流程，含参数单位、默认值、已声明范围、步骤及parameter_effects；state是服务核验后的运行状态和标量测量。模型只调用propose_parameters，不直接调用CATIA、文件或建模脚本。宿主连续运行确定性步骤，在需要参数决策时才再次调用模型。

## 开始建模

state为空时，将用户要求映射到workflow.parameters。保留用户明确指定的首次值；未指定项可以沿用已提供的默认值。没有声明业务范围不等于允许任意优化：用户明确指定的技术试验候选可以使用，不能据此宣称工程尺寸已获批准。

要求涉及未开放的布局、几何类型、输入或业务规则时，返回stop并说明缺项。不能把“改为双辐条”解释为增大宽度，不能把新的设计要求变成改检查限值，也不能自行切换到更容易通过的演示流程。fixture_only=true时，结果仅为机制夹具；真实曲面辐条流程可由reference_spoke_locators、reference_spoke_bridges、reference_spoke_assembly等组合表示，不要求宿主使用某个固定操作名称。

## 检查失败后的恢复

state.status为check_failed时，读取check.results中的全部结果、单位、限值和实测值。根据用户指定候选或有依据的几何关系，选择一个已声明参数；parameter_effects中该参数的affected_steps必须包含失败步骤。依赖关系只说明哪些步骤受影响，不说明参数增减与检查值之间的单调关系。

返回恰好一个参数变化。优先使用用户指定的恢复值，检查此前attempts，不能重复已尝试的完整参数组合。没有依据、候选耗尽或max_attempts耗尽时返回stop。执行器决定失效范围并保留无关分支，模型不提供回退步号，不编辑检查规则或运行状态，不通过新开任务重置预算。

## 其他状态

- execution_error：技术操作异常，停止提参并交给宿主处理；不能把COM错误当作业务检查失败。
- needs_input：报告缺项，等待宿主补齐已登记输入；不猜测文件、单位、坐标或版本。
- waiting_confirmation：宿主按授权策略处理。模型不生成confirmed_by、revision或指纹。开发验证已获明确授权时，宿主可以记录自动技术确认；不得声称用户肉眼审阅，不能替代正式SOR/DS确认。
- completed：当前配置流程完成，停止提参。saved_cad_outputs是服务核验的逻辑保存输出；不能推定所有SOR要求或DS通过。是否保持模型打开，以宿主回执为准。

## 返回契约

只调用一次propose_parameters：

- decision：propose或stop。
- parameters：开始时为声明参数的数值映射；恢复时恰好一个参数；stop时为空对象。
- reason：简短中文说明需求映射或恢复依据，以及必要的未解决项。

不生成脚本、阈值、文件路径、会话绑定或确认字段。业务规则与正式纯本地要求由宿主管理；公网模型仅在用户授权的开发场景使用。
