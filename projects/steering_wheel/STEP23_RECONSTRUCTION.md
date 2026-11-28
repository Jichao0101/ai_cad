# step2→step3真实辐板复现

## 2026-11-28资料核对

四个R19后缀阶段CATPart均已在本机V5打开。step2、step3读取原生特征树和参数；step4、step5只检查打开和特征数量。原件哈希未变。外部引用完整性尚未全部核对，不据打开成功宣称输入齐全。

证据：`runs/steering-inspection-20261128-132725-991985/inspection.json`（step2）、`runs/steering-inspection-20261128-132750-771865/inspection.json`（step3）、`runs/steering-step23-source-20261128/availability.json`（step4/5）。

## 本轮构造映射

|来源|构造及实测输入|复现要求|
|---|---|---|
|step2／1.建立基准坐标系|配对中点形成对称面；法线与管柱轴线形成平面；与对称面相交，再与A面底部相交得到原点|保留step2基线的实际原点与轴系，不重新选择公式|
|step3／2.辐板结构创建|辐板中性面引用AxisSystem.2面，偏置7.2mm|保留真实轴系引用；7.2名称说明为3mm+8.4mm半厚，但未发现Relations公式，不能宣称已有公式联动|
|辐板草绘面|六条非构造直线构成半侧轮廓；尺寸45、66、65mm；12个约束|四个顶点引用两个同名“标记.1”派生几何，必须识别来源，不能固化读回坐标冒充关联复现|
|凸台.1|第一、第二限制均4.2mm|重建原生双侧凸台，总厚8.4mm|
|辐板边缘倒圆角|四条竖边，半径5mm，EdgePropagation=1|按对应拓扑边创建原生圆角|
|辐板拔模|10°；中性面为辐板中性面；拉拔方向约(-1,0,0)，实际精确向量见证据|重建指定面的原生拔模，不能省略|
|组合及镜像|step2在轮圈Body内镜像；step3先组合半轮圈及辐板，再在主Body镜像|不仅追加辐板，还要忠实迁移镜像位置，保留未变的半轮圈构造|

详细证据位于`runs/steering-step23-source-20261128/`下的`sketch-structure.json`、`sketch-detail.json`、`feature-references.json`、`finishing-references.json`和`draft-detail.json`。这些为读取证据，尚无默认复现通过声明。

## 参数规则缺项

用户指向的`D:\ai_cad_requirements\AI_CAD\construct_steps-handleBase\construct_steps-handleBase\merged_design_intent.csv`为188条把手底座设计意图记录；包含可变量描述，但没有方向盘辐板条目或对应检查判据。现有已提取的实施文档嵌入表为轮圈知识树/参数记录，也未定位辐板允许范围。默认尺寸来自真实Part；允许改参范围及失败恢复的业务阈值仍缺，不用合成演示条件替代。

## 下一步

识别草图两条派生几何来源后，在step2工作副本重建支撑、关联草图、凸台、圆角、拔模和组合镜像；保存重开并与step3对照。业务参数范围未补齐前不制造检查失败。人工确认不得自动代签。没有读取长视频，没有扩展step4/step5实现。
