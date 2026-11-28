# CP2K Studio Examples / 示例文件说明

Open any file in this folder via **File → Open / Import** (or drag-and-drop into the 3D viewport):
在 CP2K Studio 中可通过 **文件 → 打开 / 导入** 直接打开本目录中的任意示例文件（支持直接拖拽）：

| File | Description / 说明 | Suggested Features to Try / 推荐体验功能 |
| :--- | :--- | :--- |
| `01_water_molecule.xyz` | Isolated H₂O molecule (3 atoms) / 水分子结构 | Auto cubic cell prompt, bond & angle measurement |
| `02_benzene_molecule.xyz` | Planar C₆H₆ benzene ring (12 atoms) / 苯环分子 | Ball-and-Stick / CPK / Stick models, high-DPI image export |
| `03_ethanol_molecule.xyz` | C₂H₅OH ethanol molecule (9 atoms) / 乙醇分子 | Dihedral angle measurement (select 4 atoms), Alt+Drag |
| `04_silicon_diamond.cif` | Diamond-cubic Si crystal ($a=5.431\text{ Å}$) / 单晶硅 | Supercell $2\times2\times2$, periodic bond completion |
| `05_graphene_sheet.cif` | 2D hexagonal graphene sheet / 二维石墨烯片层 | Supercell $3\times3\times1$, $a/b/c$ axis views |
| `06_nacl_rocksalt.cif` | Rocksalt NaCl ionic crystal ($a=5.640\text{ Å}$) / 氯化钠晶体 | Periodic crystal display, CP2K `CELL_OPT` template |
| `07_pt111_slab_co.vasp` | CO adsorbed on Pt(111) slab (VASP POSCAR) / 铂(111)表面吸附 CO | Fixed bottom slab atoms (`&FIXED_ATOMS`), smearing / diagonalization |
| `08_water_geo_opt.inp` | Ready-to-run CP2K `GEO_OPT` input (Multiwfn layout) / 水分子几何优化输入 | Bidirectional `.inp` ↔ GUI sync, Predefined templates, Undo/Redo |
| `09_silicon_cell_opt.inp` | Ready-to-run CP2K `CELL_OPT` input for bulk Si / 单晶硅晶胞优化输入 | Analytical stress tensor, All Parameters (CP2K) schema browser |
| `10_water_orbitals.molden` | H₂O STO-3G MOLDEN wavefunction (HOMO / LUMO) / 水分子轨道波函数 | 3D orbital isosurface viewer, grid resolution tiers, dual-lobe translucent rendering |
