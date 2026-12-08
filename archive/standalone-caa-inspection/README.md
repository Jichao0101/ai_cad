# 已替代的独立CAA读取实验

本目录只保存早期Create_Session读取程序及Python启动脚本，不能作为当前运行入口。历史会话创建和许可失败事实保留于migration/caa-sketch-offset-progress.json。

当前实现通过标准CATIA V5宿主内的AiCadNativeRead命令读取；不启动独立会话、不在失败后回退到本目录。归档脚本保持原字节，内部相对路径没有迁移适配。

迁移逐文件哈希见migration/standalone-caa-archive.json。此次移除生产构建对旧EXE的要求，未重新编译CAA或运行CATIA，不提升原生验收状态。
