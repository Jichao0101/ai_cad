# AI CAD 方向盘骨架用户手册 | Steering wheel armature user guide

[打开离线手册 / Open PDF](AI_CAD_User_Guide.pdf)

## 安装与启动 | Install and launch

### 准备标准 V5 | Prepare standard V5

完整解压带插件的安装包，运行 check.bat 完成离线自检，保留解压目录供后续维护。保存工作并退出 CATIA。运行 ai-cad.exe，选择标准 V5 的安装根目录或 win_b64 目录，确认其中有 win_b64/code/bin/CATSTART.exe。电脑需已安装并许可标准 V5，程序自带 Python 运行环境。

Extract the whole plug-in package and run check.bat offline. Keep the folder for maintenance. Save your work and exit CATIA. Run ai-cad.exe and select the standard V5 installation root or its win_b64 folder. Check for code/bin/CATSTART.exe inside win_b64. You need a licensed standard V5 installation. Python is bundled.

### 设置模型 | Connect a model

本地模型只需模型服务的回环地址和 Model 名称。先启动本机模型服务，按实际配置填写，例如 http://127.0.0.1:11434/v1。仅在获准外发设计要求时选择“开发公网模型”，填写 HTTPS 地址、名称和 API Key。密钥由当前 Windows 用户加密保存。

Start the local model service. For 本地模型, enter its loopback Base URL and model name. Use http://127.0.0.1:11434/v1 only if it matches the service. Select 开发公网模型 only for approved external processing. Enter an HTTPS URL, model name and API key. Windows protects the saved key for your account.

### 安装产品 | Install the product

点击“安装产品”保存配置并部署到当前用户目录。首次安装时 CATEnv 和设置目录留空，程序会继承标准 V5 环境。若提示无法唯一匹配，在高级选项中选择能正常启动标准 V5 的环境文件和设置目录。等待插件配置成功后点击“启动已配置CATIA”。

Click 安装产品 to save the settings and install for your account. Leave CATEnv and the settings directory blank for automatic detection. If detection is ambiguous, select the environment file and settings used by standard V5 in the advanced options. Once configured, click 启动已配置CATIA.

### 日常入口 | Start a design session

下次在资源管理器打开 %LOCALAPPDATA%/AI-CAD，双击 CATIA - AI CAD.lnk。保留一个标准 V5 窗口，在空白界面点击方向盘图标。插件会连接或启动本机服务。原 CATIA 快捷方式仍使用原环境。

For daily use, open %LOCALAPPDATA%/AI-CAD in File Explorer and run CATIA - AI CAD.lnk. Keep one standard V5 instance open. Click the steering wheel icon with no document open. The plug-in connects to or starts the local service. Your original shortcut keeps its original environment.

## 准备设计输入 | Prepare design inputs

### 选择工作模式 | Choose the workflow

第一次查看样件流程可选“流程演示（临时）”，按默认参数执行。要用文字指定尺寸或根据报告改参，开始前选择“AI驱动设计”。本开发版覆盖样件侧辐条骨架。其他平台、发泡、CAE 加料和完整 DS 仍待验证。

Choose 流程演示（临时） for a demonstration with sample defaults. Choose AI驱动设计 before starting if you want to specify dimensions or request changes in text. This development build covers the sample side-spoke armature. Other layouts, foam, CAE additions and full DS acceptance remain open.

### 添加一个或多个零件 | Select one or more parts

保存输入零件后点“添加文件（多选）”。A 面可以位于包含其他构造的 CATPart 中。每个文件至少提供一个角色，同一文件可提供多个角色。先确认所有零件均使用毫米和同一设计全局坐标系，叠放时位置与方向一致。

Save your input parts and click 添加文件（多选）. The A-surface can belong to a CATPart with other geometry. Each file must supply at least one role and can supply several. Use millimetres and a common global design frame. Check that the parts align when overlaid.

### 核对七个对象 | Bind seven objects

若文件尚未识别，点“选择对象角色”。从构造树选择 A 面、管柱轴线、开关包络曲面和四个特征点。点 1 与 3、点 2 与 4 分别配对，两对点应确定同一对称面，管柱直线位于面内。按实际几何选择，尤其注意区分包络曲面和实体。

For unrecognised files, click 选择对象角色. Bind A面 (A-surface), 管柱轴线 (column axis), 开关包络 (envelope surface) and four feature points. Pair points 1 and 3, then 2 and 4. Both pairs must define the same symmetry plane containing the straight column axis. Select the envelope surface itself.

### 确定输出位置 | Locate the output

默认在 A 面零件旁的 AI_CAD_Output 内为每个任务新建目录。需要改位置时，在“高级设置”中选择已有且可写的输出目录。开始后保持输入与阶段文件原样，另存副本用于手工试改。

Each task gets its own folder under AI_CAD_Output next to the A-surface file. To override it, choose an existing writable directory under 高级设置. Keep the source and stage files unchanged once work starts. Use separate copies for manual experiments.

## 核对新件选区 | Review the geometry

### 轮圈引导线 | Rim guides

新件先核对左半轮圈。三栏为空时点“建议分组”，检查 YZ 投影中 12、9、6 点的实际位置和每段连续性。整体翻转 180° 后仍可能满足对称条件。点击线段定位候选，再次点击切换重叠候选。同端点的边可对照中间采样点和长度。

For new parts, click 建议分组 with all three lists empty. Check the left rim at 12, 9 and 6 o'clock in the YZ view and verify continuity. A 180° flip can still satisfy symmetry. Click a line to locate its entry and click again to cycle overlaps. Compare midpoints and lengths for edges with common ends.

### 辐条切除边界 | Spoke cut boundaries

点“查看中间段候选”，选择两条不同的边，为每条边指定一个约束端点。两个端点应分开。再点“查看辐板段候选”，同样核对两条边和端点。建议与实际几何不符时手动选边，逐栏确认后点“确认选区”。

Click 查看中间段候选. Select two different edges and one constraint endpoint on each. Use distinct endpoints. Click 查看辐板段候选 and repeat for the web. Select manually when a suggestion does not fit the part. Check each entry and click 确认选区.

### 截交曲线 | Section curves

在 XZ 投影中点“建议截交角色”。样件的 12 点闭环有六段，6 点闭环有七段。每组确认五条曲线，合计十条不同的曲线。走向会影响偏置正负号，核对投影位置与顺序后再确认。

In the XZ view, click 建议截交角色. The sample loops have six segments at 12 o'clock and seven at 6 o'clock. Confirm five curves per loop, ten distinct curves in total. Check position and order because curve direction affects the sign of the offset.

### 缺边或多解时 | Resolve selection issues

取消后在同一窗口点击“选择对象角色”。选“是”复核输入并继续，选“否”重新绑定。候选变化须重选。若执行中提示某条边缺失或有多个匹配，按提示核对原文件版本和该组边。纠正输入后新建任务，保留原任务供核对。若显示文档释放失败，先按第 6 页处理。

After canceling, reopen role selection in the same panel. Yes rechecks inputs and resumes. No rebinds roles. Changed candidates require reselection. For a missing or ambiguous match during construction, check the source version and the named edge group. Start a new task with corrected inputs and keep the old record for comparison. For document release errors, see page 6.

## 开始与阶段审阅 | Start and review

### 开始任务 | Start a task

输入就绪后，演示模式直接点“开始任务”。AI 模式先填写“设计要求 / 本阶段修改意见”，再点“开始任务”。例如“使用已绑定的输入构建骨架，辐板厚度为 8.4 毫米。”请明确参数、数值和单位。

When inputs are ready, click 开始任务 in demo mode. In AI mode enter your request first. Try this Chinese request. 使用已绑定的输入构建骨架，辐板厚度为 8.4 毫米。 This requests an 8.4 mm web using the selected inputs. Specify the parameter, value and unit.

使用新输入时，程序根据 9 点选边和对称面确定搜索距离。遇到缺少依据的值时，按面板提示填写本次试验值。引导线余量指越过对称面后沿曲线保留的长度。程序分别计算 12 点和 6 点的外推总长。分割比例按外推后的全长计，12 点和 6 点从跨面端起算，9 点从靠 12 点端起算并保留两个分割点之间的区段。

For new inputs, the search distance comes from the selected 9 o’clock edges and symmetry plane. Enter trial values when prompted. The guide allowance is the arc length beyond the plane. The two extensions are solved separately. Measure the retained fraction from the crossing end at 12 and 6 o’clock. At 9 o’clock, measure both fractions from the end nearest 12 o’clock and keep the middle segment.

### 第 4 步和第 16 步 | Steps 4 and 16

每个阶段完成后任务暂停。点“阅读报告”，对照 CATIA 中的当前模型。第 4 步检查基准原点、轴向和对称面。点击“继续下一步”后构建轮圈。第 16 步检查引导线、截面和轮圈连接，留意有向偏置和最终轮廓的差异。

The task pauses at each review. Click 阅读报告 and compare the report with the current CATIA model. At step 4 check the origin, axes and symmetry plane. Click 继续下一步 to build the rim. At step 16 review guides, sections and rim joins. Distinguish signed offsets from final profile distances.

### 第 19 步和第 23 步 | Steps 19 and 23

第 19 步检查辐板厚度、中性面和组合结果。继续后构建辐条。第 23 步检查组合骨架与开关包络的最近点。确认当前报告后查看任务是否显示“流程完成”。阅读报告或关闭提示均保持暂停。

At step 19 inspect web thickness, the neutral plane and the combined result. Continue to build the spokes. At step 23 check the closest points on the armature and switch envelope. Confirm the current report and check for 流程完成. Reading or dismissing the review prompt keeps the task paused.

### 核对报告版本 | Match the revision

在任务的运行目录打开 engineering-checks.html，按运行编号和版本核对 PDF、Excel 和 JSON。阶段索引指向原始产物。若任务在别处已更新，先读取最新报告，再决定是否继续。

Open engineering-checks.html in the run folder. Match the run ID and revision to the PDF, Excel and JSON files. Stage indexes point to the original outputs. If another action has updated the task, read the latest report before deciding whether to proceed.

## 改参与检查 | Change a parameter

### 样件练习 | Try a controlled change

在 AI 模式用受控样件另建测试任务。输入“首次辐板厚度必须为 9.0 毫米。”按第 4 页确认基准和轮圈。若该值被接受并执行，辐板实体检查应因样件固定目标为 8.4 mm 而停止。

Start a separate AI test with the controlled sample. Enter 首次辐板厚度必须为 9.0 毫米。 This requests a 9.0 mm web. Review the datum and rim as on page 4. If the request is accepted and built, the web check should stop at the fixed sample target of 8.4 mm.

### 按意见重新执行 | Rerun with feedback

在同一任务中将意见改为“将辐板厚度改为 8.4 毫米”，点击“按意见重新执行”。一次只修改一个参数。执行器计算回退位置。此例应保留前 16 步，从辐板草图开始重建。再核对端面厚度和更新后的阶段报告。

In the same task replace the text with 将辐板厚度改为 8.4 毫米 and click 按意见重新执行. Change one parameter at a time. The executor determines where to resume. This example should retain steps 1–16 and rebuild from the web sketch. Review the end-face separation and the updated report.

### 判断哪些检查已完成 | Interpret the checks

查看工程组、子规则和独立测量三类结果。12 点带符号偏置和辐板端面厚度有样件检查依据。9 点草图和轮圈端面面积只能辅助定位。区域最小截面仍待定义。平面侧壁倾角也只覆盖部分表面。

Read engineering groups, individual rules and measurements separately. The sample has checks for signed offsets at 12 o'clock and web thickness. The sketch area at 9 o'clock and rim end areas are observations. The regional minimum section remains open. Planar wall angles cover only some surfaces.

### 零距离如何处理 | Investigate zero distance

在设计全局坐标中定位骨架和开关包络的最近点。距离为零时还需要工程师区分接触与穿透。报告中的“待判定”“部分覆盖”和“未评价”均保留为待核实项。技术流程完成后仍需单独进行 DS 验收。

Locate both closest points in global design coordinates. A zero distance still requires engineering review for contact or penetration. Treat 待判定, 部分覆盖 and 未评价 as open findings. Technical completion leaves DS acceptance as a separate decision.

## 故障与维护 | Recovery and maintenance

### 插件或服务未出现 | Missing plug-in or service

确认使用第 1 页的专用快捷方式，安装状态应显示插件已配置。仅服务包无法显示方向盘按钮。若连接中断，在原标准 V5 会话中重新打开插件，先核对任务编号、当前阶段和报告。状态未知时保留现场。

Use the configured shortcut on page 1 and check that installation shows the plug-in is configured. A service-only package has no toolbar button. After a disconnect, reopen the plug-in in the same V5 session. Check the task, stage and report before taking action. Preserve the session if its state is uncertain.

### 导出或构建失败 | Export or build failure

报告被占用时关闭相应文件，点“重新导出报告”。若零件展示失败，核对同名文档及未保存的修改后点“重新展示零件”，随后单独确认阶段。构建失败时按报告核对文件，再按提示“核对并保留失败文件”。排除故障后可按提示“按原参数重试”。

Close locked reports and click 重新导出报告. For display errors, check names and unsaved edits, then use 重新展示零件. Approve separately. For build errors inspect the files, use 核对并保留失败文件 if offered and fix the cause before using 按原参数重试.

### 更换模型 | Update model settings

从解压目录打开 ai-cad.exe。任务结束后点“正常停止服务”，修改地址或名称后点“保存模型配置”。本地模式不读取公网密钥。公网地址相同可留空复用，首次升级旧凭据或更换地址需重新填写。关闭面板或维护窗口后后台服务仍可运行。

Open ai-cad.exe from the extracted package. Once the task finishes, click 正常停止服务, edit the model details and click 保存模型配置. Local mode skips cloud keys. Leave the key blank only for the same URL. Reenter it after changing the URL or upgrading an unbound key. Closing a panel or the maintenance window can leave the service running.

### 卸载或升级 | Remove or upgrade

保存工作，关闭设计面板并退出 CATIA。从原解压目录运行 ai-cad.exe，正常停止服务后点“卸载产品”。按需勾选清除模型配置和密钥。业务模型和报告保留。检查提示中保留的文件，再用新包安装。

Save your work, close the design panel and exit CATIA. Run ai-cad.exe from the original extracted package, stop the service and click 卸载产品. Optionally clear model settings and credentials. Models and reports are retained. Review any files left behind before installing an update.
