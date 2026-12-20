# NahidaGIAStudio Library Pipeline (`v2`)

用于从《原神》解包资源与 `AnimeGameData` 增量或全量构建 `nahidagia-library/2` 素材库的可复用脚本集。

## 脚本清单

1. **`extract_gamedata.py`** — 从 `AnimeGameData`（`.zip` 或解压目录）提取官方 `templateId`、`TextMapCHS` 中文名、分类、地区主题标签、包围盒与别名，生成 `gamedata_index.json`：
   ```powershell
   python tools/library_pipeline/extract_gamedata.py <AnimeGameData.zip> -o .runtime/gamedata_index.json
   ```
2. **`convert_fbx_to_glb.py`** + **`blender_worker.py`** — 多进程调用本机 Blender CLI，将 HarukaGIStudio 导出的 FBX + PNG 批量转换为内嵌贴图的 `.glb`（自动 `global_scale=100`、剔除 `_Col`/`_ColMesh`/`ShadowMesh` 与冗余低 LOD、烘焙骨架为静态网格、接入 Diffuse 贴图并自动判别 `OPAQUE/MASK/BLEND`、实测 Y-up 尺寸与面数）：
   ```powershell
   python tools/library_pipeline/convert_fbx_to_glb.py <fbx_dir_1> [<fbx_dir_2> ...] `
     -o .runtime/library_v2_staging `
     --workers 6 --max-tex 1024 `
     --texture-pool <diffuse_pool_dir_1> [<diffuse_pool_dir_2> ...]
   ```
   也支持通过 `--manifest <manifest.json>` 指定精确的 `{internalName, fbx}` 清单，以及 `--skip-existing` 断点续转。
3. **`build_catalog.py`** — 校验每个 `.glb` 的完整性（glTF 魔数、零外部贴图 URI、SHA-256 与字节数），合并 `gamedata_index.json` 与转换报告，原子生成 `catalog.json`（`schema: "nahidagia-library/2"`）：
   ```powershell
   python tools/library_pipeline/build_catalog.py .runtime/library_v2_staging `
     --gamedata .runtime/gamedata_index.json `
     --reports .runtime/library_v2_staging/convert_report.json `
     --legacy-inventory .runtime/library_v1_backup/inventory.json `
     --carry-legacy-dir .runtime/library_v1_backup `
     --game-version 7.3
   ```
4. **`pack_library.py`** — 将 `library/` 打包为流式安全的 `.tar.xz` 分发包（优先使用多线程 `7z`，并自动执行 `tarfile` `r|xz` 流式回读与 SHA-256 校验）：
   ```powershell
   python tools/library_pipeline/pack_library.py library -o dist/NahidaGIAStudio-7.3.0-261220.tar.xz --level 6
   ```
