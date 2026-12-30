## 改动概述

<!-- 请简明扼要说明本次 PR 解决了什么问题，或新增了什么能力 -->

- 关联 Issue（如有）：`Fixes #` / `Related to #`

## 改动类型

<!-- 请在对应项括号中填入 x -->
- [ ] Bug 修复（Bug fix）
- [ ] 新功能（Feature）
- [ ] 三渲二 / 视口与交互优化（Rendering / UI）
- [ ] MCP 外部 AI 协作相关（MCP）
- [ ] 千星 GIA 导入导出相关（GIA）
- [ ] 文档、注释或工程配置（Docs / Chore）

## 验证方式与截图

<!-- 请说明你在本机如何验证了这次改动；涉及界面、渲染或 GIA 导出的改动请尽量附前后对比截图 -->

- 运行过的检查命令：
- 实机验证步骤与结果：

## AI 辅助说明

<!-- 允许使用 AI 辅助开发，但提交者必须亲自审查并实机验证 -->
- [ ] 未使用 AI 辅助，或已由本人逐行审查并完成本机实测验证

## 提交前自检清单

- [ ] 一个 PR 只聚焦一件事，未混入无关代码格式化或重构
- [ ] 修改 `frontend/` 时已通过 `pnpm --dir frontend run build`（含 TypeScript 类型检查）
- [ ] 修改 `backend/` 时已通过 `python -m compileall -q backend` 并在本机运行验证
- [ ] 未提交游戏素材、贴图、大型二进制文件或 `web/` / `dist/` 构建产物，且未随意修改 `vendor/`
- [ ] 未引入未经说明的联网请求或遥测代码
- [ ] 确认本次贡献符合项目 **GPL-3.0** 协议及 [CONTRIBUTING.md](CONTRIBUTING.md) 规范
