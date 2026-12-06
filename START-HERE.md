# 轻续 Qingxu · 新聊天接手

## 当前入口：Codex 上下文交接插件（0.1.3）

当前方向是 Codex 上下文交接插件，入口文档为 [插件 README](plugins/qingxu-handoff/README.md)，清单为 [plugin.json](plugins/qingxu-handoff/plugin.json)。用法只有两步：旧聊天手动选择保存或输入 `$qingxu-handoff:qingxu-save`，旧聊完成后到同项目新 chat 粘贴它返回的完整接续句，不要填写摘要/目标；普通讨论、继续或提醒不授权写文件。不展示 Token 用量或费用，不启动独立窗口或后台服务。

两套源码位置：

- 新插件源码（当前方向）：`plugins/qingxu-handoff/`
- 旧 Windows 桌面版源码（历史，仅作参考）：`work/qingxu/`

当前 0.1.3：Windows消息路径改为正斜杠，保存以代码块返回，接续不把整段Markdown当JSON预验；28项Windows回归和已安装原生Codex合成新会话read/标记核验通过，原报错文件未损坏。见[验收](docs/verification/qingxu-plugin-0.1.3/README.md)。

历史 0.1.2：脚本生成含确切项目/工作树及文件路径的完整接续指令，技能原样返回并优先采用显式工作树；26项Windows回归、安装后CLI及两份原交接只读核验通过，真实模型新聊本轮未额外运行。见[验收](docs/verification/qingxu-plugin-0.1.2/README.md)。

历史 0.1.1：两个技能关闭自动匹配，只在明确调用时执行；Windows22项、格式和安装缓存核对通过，未额外运行真实模型推理。

历史 0.1.0 已验证：真实 Codex App 中旧聊天「保存交接」并读回、同项目独立新聊天恢复并实际输出（执行的是合成任务，不是用户生产任务）；跨项目拒绝退出码 1；当前 Codex 官方安装与仅插件名自动加载通过；Windows 合成文件测试 22 项通过。额外已安装保存复测因 Codex 宿主额度限制中断，未生成新交接；多来源真实聊天交互未运行，不计通过；同项目多来源存取已有自动测试覆盖。发布身份与 CI 以 PR #5、[版本记录](docs/版本记录.md)和固定 Tag `qingxu-plugin-v0.1.0` 为准；本条随 PR 合 main 生效。详见[插件 README](plugins/qingxu-handoff/README.md) 与[发布结果](docs/verification/qingxu-plugin-0.1.0/release-result.json)。0.1.0 真实核心验收作为历史证据保留；0.1.1 只跑 22 项合成测试、YAML 与宿主配置/缓存检查，无额外真实推理，不表示新增模型行为已实测，新验收见 [0.1.1 回执](docs/verification/qingxu-plugin-0.1.1/README.md)。宿主账户额度、真实上下文与项目阶段约定分别记录。

下方为旧 Windows 桌面版的接手与验收历史，原样保留。

---

## 历史：Windows 桌面版接手（0.12.0-ui-rc3）

当前候选版本是 **0.12.0-ui-rc3**，源码与测试在 `work/qingxu/`，入口 `launch.pyw` 加载 Tk `Workbench`。先核对当前分支、源码版本、所选 Codex 项目和授权范围。

四页布局和时间筛选见 [交互规范](docs/UX-SPEC.md)、[使用指南](docs/BILLING-USER-GUIDE.md) 与 [本机验收](docs/verification/0.12.0-ui-rc3/README.md)。计费口径见 [计费交接](docs/BILLING-HANDOFF.md)。

| 本次任务 | 入口 |
| --- | --- |
| 安装、演示和构建 | [README](README.md) |
| Windows 与真实 Codex 验收 | [UI2 本机复验](docs/verification/0.10.0-rc4-ui2/README.md) · [rc2 完整验收](docs/LOCAL-ACCEPTANCE.md) |
| 代码入口及下一阶段 | [工程交接](docs/ENGINEERING-HANDOFF.md) · [UI2 增量交接](docs/UI-REVISION-HANDOFF.md) |
| 当前 UI 结构与历史截图 | [交互规范](docs/UX-SPEC.md) · [UI2 设计交接](docs/design/apple-ui-v2/README.md) · [rc1 远端界面](docs/ui-handoff-0.10.0-rc1/index.html) |
| 用户目标与 0.9.3 来源 | [项目背景](docs/PROJECT-BACKGROUND.md) · [0.9.3 冻结报告](docs/ui-handoff-0.9.3/index.html) |

恢复任务时先看当前项目和短摘要，遇到不一致时核对现场。真实配置、长期知识和发布按本次授权处理。修改后按受影响的入口验证，写入有回执的内容需读回。历史截图和合成测试、真实新会话、运行时参数采用分别记录。

本轮 UI 变更与回归入口：[Quiet UI 设计与接手](docs/design/quiet/README.md)。本轮候选基于 PR #4 的 74ff38b，当前发布状态以版本记录为准；旧数据逻辑保留。
