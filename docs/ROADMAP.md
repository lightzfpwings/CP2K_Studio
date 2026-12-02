# CP2K Studio 技术路线图（M0 → M5）

## 一、核心架构原则

1. **零依赖输入内核与 GUI 分层解耦**
   - 内置子包 `cp2k_studio.tools`（由原 `CP2K_Tools` 精简迁入）严格维持纯标准库、零第三方依赖（Python `>=3.8`），专注 AST 解析、预处理器、格式化器、静态校验、Presets 规则引擎与 `cp2ktool` CLI，并可继续独立发布 Linux Nuitka 原生单文件二进制与纯 Python `.whl`。
   - `CP2K_Studio`（Python `>=3.10`）通过 `cp2k_studio.core.engine.CP2KEngine` 单点适配 `cp2k_studio.tools.CP2KPlugin`，核心业务层 `cp2k_studio.core` 不依赖 Qt Widgets，可完全无头测试。
2. **单一真相源（SSOT）+ 防循环同步**
   - 所有视图（代码编辑器、AST 树、参数表单、未来 3D 视口）通过 `DocumentController` 读写 `ProjectState`。
   - 每次变更携带 `SyncSource` 标签与可逆 `EditCommand`，接收方按来源定向刷新，避免信号死循环，并默认无损保留注释、`@SET/@INCLUDE/@IF` 及 `&CELL/&COORD` 对齐。
3. **双层参数界面应对 6,700+ CP2K 关键词**
   - **精选表单层（Curated Panels）**：覆盖 85%–90% 高频计算场景（Global、DFT/XC/D3、MGRID、SCF/OT vs Diagonalization、KPOINTS、GEO_OPT/CELL_OPT/MD、KIND）。
   - **Schema 通用层（XML Index）**：离线编译 `cp2k --xml` 导出的 `cp2k_input.xml` 为精简 SQLite/JSON 索引，为其余 6,500+ 关键词动态生成带单位、枚举与官方说明 Tooltip 的控件。

---

## 二、分阶段里程碑

### M0：轻量化可运行骨架（当前版本 `v0.1.0`）
- [x] 独立仓库骨架与 `cp2k-tools` 解耦依赖
- [x] `ProjectState` + `CommandStack` + `DocumentController` 同步中枢（纯 Python）
- [x] `PySide6` 多 Dock 主窗口、明暗主题与布局持久化
- [x] 行号 `.inp` 编辑器（CP2K 语法高亮、防抖校验、行号错误点与波浪线）
- [x] 左侧 AST 导航树（搜索过滤、点击跳行）+ 右侧 `Section Inspector` 无损参数编辑
- [x] 底部 `Diagnostics` 诊断列表 + `PresetsBar` 任务识别 + 彩色 Diff 预览弹窗
- [x] 纯逻辑单测 + `PySide6` 无头冒烟测试

### M1：3D 结构视口与几何双向绑定
- [ ] `core/structure_bridge.py`：解析 `&CELL`（`A/B/C` 与 `ABC + ALPHA_BETA_GAMMA`）、`&COORD`（直角/分数坐标 `SCALED`）与 `COORD_FILE_NAME` 外部结构文件，与 `ASE Atoms` 双向转换。
- [ ] `widgets/viewport/`：抽象 `ViewportBackend` 接口 + `PyVista / pyvistaqt` 默认实现（球棍/空间填充、晶胞线框、周期性超胞显示、坐标轴指示器）。
- [ ] 基础 3D 交互：点选/框选原子、键长/键角/二面角测量、一键写入 `&MOTION/&CONSTRAINT/&FIXED_ATOMS`。
- [ ] 结构导入向导：导入 `CIF / POSCAR / XYZ / EXTXYZ / PDB` 自动生成 `&CELL`、`&COORD` 与 `&KIND` 占位块。

### M2：双层参数表单 + 全量 `cp2k_input.xml` Schema 引擎
- [ ] 离线索引工具：解析 CP2K 2026.x `cp2k_input.xml` → 轻量 SQLite/JSON Schema 库。
- [ ] 精选表单卡片：Global/RunType、DFT/XC+D3、MGRID、SCF（OT 与 Diagonalization 互斥自动切换）、KPOINTS、MOTION 优化/MD。
- [ ] 全量 Schema Inspector：根据选中 Section 动态提供合法子 Section 添加按钮与全量关键词模糊搜索。

### M3：基础结果分析与流式轨迹工作台（L1 闭环）
- [ ] `.out` 流式解析器：提取 SCF 迭代、GEO_OPT/CELL_OPT 能量与受力收敛曲线及报错摘要。
- [ ] `.ener` 解析与交互曲线（温度、动能、势能、守恒量）。
- [ ] 大轨迹流式字节偏移索引器：支持上万帧 `-pos-1.xyz`（及 `.cell`）按帧加载，底部轨迹播放条与 3D 视口 + 2D 曲线光标实时联动。

### M4：基组/赝势生态与周期性建模工具箱（进入 L2）
- [ ] CP2K `data/` 目录索引器（`BASIS_MOLOPT*`、`GTH_POTENTIALS`、`ALL_POTENTIALS`）：按泛函与元素自动筛选组合并校验价电子数 `q`。
- [ ] 周期性建模工具：扩胞（Supercell）、切表面（Slab + 真空层 + 自动固定底层）、基础原子增删改。

### M5：电子结构/光谱后处理与远程集群（L2 完善）
- [ ] `.cube` 后台线程解析与正负等值面 / 切片 / 静电势（ESP）映射。
- [ ] PDOS / 能带（适配 CP2K 2026.1/2026.2 DOS/PDOS 与 `.mokp`）；频率简正模式 3D 动画与 IR/Raman 展宽绘图。
- [ ] SSH / Slurm 轻量作业面板：上传 `.inp`、提交作业、定时拉取 `.out`/`.ener` 实时查看收敛曲线。
