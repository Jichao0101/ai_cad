# 历史CAD实验

此目录保存原脚本字节和迁移前哈希，供追溯，不作为可运行入口。目录移动后原有相对路径不再成立，不应直接运行。

- probe_loft_accuracy：解析曲面识别设置与体积误差调查；没有将实验结果提升为工程阈值。
- probe_steering_union：早期跨Part复制/组合实验，后续由组合模块和对应CAD验收覆盖。
- investigate_steering_connectivity、investigate_steering_volume：原生分域与测量差异调查，保留未解决口径。
- rebuild_reference_baffle：早期直接创建辐板的入口，已由本机服务登记的reference_baffle流程替代。

当前生产入口为clients/cli.py与ai_cad.server。逐文件替代关系及哈希保存在migration/cad-script-move.json，运行证据仍保存在runs原位置。
