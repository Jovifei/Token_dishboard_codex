# 轻续 · Codex 上下文交接插件（0.1.3）

轻续当前方向是一个 Codex 上下文交接插件：手动选择保存或输入 `$qingxu-handoff:qingxu-save`，旧聊完成后到同项目新 chat 粘贴它返回的完整接续句，不要填写摘要/目标。普通讨论、继续或提醒不授权写文件。它只保留保存交接与继续上次两件事，不展示 Token 用量或费用，不启动独立窗口或后台服务。

两步用法：

1. 在旧聊天手动选择保存，或输入 `$qingxu-handoff:qingxu-save`，插件整理并保存交接文件，原样返回带确切项目/工作树目录及文件路径的完整接续指令。
2. 旧聊完成后，打开同项目新 chat，粘贴上一步返回的完整接续句（可附旧聊天给出的确切文件路径），新聊天读取交接后继续原任务。

安装方式、存储路径、边界和验证范围见 [插件 README](plugins/qingxu-handoff/README.md)。

**当前修正版 0.1.3**：Windows接续指令使用`E:/...`路径，避免消息复制重复转义。Windows28项、安装后原生Codex合成新会话实际read及标记核对通过；用户失败原交接只读验证完整。[安装包](install/plugins/Qingxu-Handoff-0.1.3-Codex-Plugin.zip) · [验收](docs/verification/qingxu-plugin-0.1.3/README.md)。

**历史修正版 0.1.2**：脚本在校验成功后生成完整 `resume_prompt`，自动带保存绑定的项目/工作树与文件路径；新聊不再依赖默认父目录。Windows26项、已安装脚本的父目录→子工作树CLI流程及两份用户原交接只读核验通过；真实模型新聊天本轮未额外运行。[安装包](install/plugins/Qingxu-Handoff-0.1.2-Codex-Plugin.zip) · [0.1.2验收](docs/verification/qingxu-plugin-0.1.2/README.md)。

**历史修正版 0.1.1**：两个技能均关闭自动匹配，仅明确调用才执行。Windows 22 项回归、技能格式与已安装缓存核对通过；本轮未额外发起真实模型推理。[下载安装包](install/plugins/Qingxu-Handoff-0.1.1-Codex-Plugin.zip) · [0.1.1 验收](docs/verification/qingxu-plugin-0.1.1/README.md)。

**历史 0.1.0 验收**：插件源码在 `plugins/qingxu-handoff/`，当时版本 0.1.0（实际源码 payload `775f6d0`）。真实 Codex App 中已完成：旧聊天「保存交接」并读回、同项目独立新聊天恢复并实际输出（执行的是合成任务，不是用户生产任务）；跨项目拒绝退出码 1；当前 Codex 官方安装与仅插件名自动加载通过。Windows 合成文件测试 22 项通过。额外已安装保存复测因 Codex 宿主额度限制中断，未生成新交接；多来源真实聊天交互未运行，不计通过；同项目多来源存取已有自动测试覆盖。发布身份与 CI 以 PR #5、[版本记录](docs/版本记录.md)和固定 Tag `qingxu-plugin-v0.1.0` 为准；本条随 PR 合 main 生效。证据见[发布结果](docs/verification/qingxu-plugin-0.1.0/release-result.json)，安装与边界见[插件 README](plugins/qingxu-handoff/README.md)。0.1.0 真实核心验收仍作为历史证据保留。0.1.1 只跑 22 项合成测试、YAML 与宿主配置/缓存检查，无额外真实推理，不表示新增模型行为已实测；新验收见 [0.1.1 回执](docs/verification/qingxu-plugin-0.1.1/README.md)。宿主账户额度、真实上下文与项目阶段约定分别记录。需当前 Codex 可正常发起对话，宿主额度耗尽会暂停生成/接续，插件不提供另一套模型额度。

---

# 历史桌面版：轻续 Qingxu · Codex Token 工作台

> 以下为原 Windows 桌面版说明，按原文保留，仅作历史参考；它不是当前插件方向。版本号、安装包和验收记录均为该桌面版的当时状态，不代表已卸载或已移除。

轻续是一个 Windows 本地工作台。它按项目和聊天呈现本机 Codex 的用量参考，提醒何时整理上下文，并把短交接保存为可在新会话读回的 Markdown。

**候选版本** 0.12.0-ui-rc3 · 优化 Windows 页面响应和高缩放布局；用量统计优先显示请求日志。Windows 自动回归与本机原位更新已完成；实际100%/200%缩放与隔离登录的真实接续暂缓，远端安装包状态以版本记录为准。

[新版界面、交互规则与验收截图](docs/design/quiet/README.md)

[下载 0.12.0-ui-rc3 Windows x64 便携包](install/Qingxu-0.12.0-ui-rc3-Windows-x64.zip)，完整解压后运行 `轻续.exe`；历史包保留在 `install/`。

左侧「用量与费用」汇总本机请求。可运行 `Preview-Billing.cmd` 体验合成数据。[计费使用指南](docs/BILLING-USER-GUIDE.md) · [计费工程交接](docs/BILLING-HANDOFF.md) · [界面验收](docs/verification/0.11.3-rc1/README.md)

本地 Token 成本估算与来源报告金额分开；不等于订阅或供应商实际账单。

这版统一主窗、模板弹窗和悬浮窗的双环标识。按钮通过颜色反馈点击，精简悬浮窗按字体和内容调整大小。设计素材与状态映射见 [Apple UI v2](docs/design/apple-ui-v2/README.md)。

[已发布安装包目录](install/) · [候选本机验收记录](docs/verification/0.12.0-ui-rc3/README.md)

![Quiet UI 实际 Tk 截图，合成数据](docs/design/quiet/screens/01-statistics.png)

## 快速开始

1. 下载并完整解压 `install/` 中的 Windows x64 便携包，双击 `轻续.exe`；也可从源码运行 `Preview-Billing.cmd` 或 `Start-Qingxu.cmd`。
2. 正常启动会列出本机 Codex 项目和聊天。使用自定义数据位置时，可在「设置 → 目录与提醒」调整。无知识库时可以直接接续。
3. 在顶部选择项目和聊天。「当前会话」显示最近请求参考、来源和四条最近活动。按需打开悬浮窗。
4. 在「用量与费用」查看本机日志并选择时间和范围。「全部」显示逐日热力图，其他时间使用柱状图。有已核对的索引时先显示一批请求，随后更新完整统计。
5. 在「会话接续」复制提示词发给旧聊，再粘贴它回复的摘要。复制带摘要的新聊提示词，发送给同项目的新聊即可继续。需要留档或让新聊读取文件时，在摘要页保存为 Markdown。
6. 在「Codex 配置」确认目标文件并选择数值方案，再调整压缩、输出及主/子 Agent。勾选后先预览，再备份并应用。轻续提醒与 Codex 自动压缩参数分别保存。

## 数据与边界

用量统计读取所选 Codex 目录下 `sessions` 和 `archived_sessions` 中的 `.jsonl` / `.jsonl.zst` 逐请求用量记录；供应商和模型取请求记录、会话元数据或当时的轮次上下文，项目和聊天名称由日志与本机聊天元数据关联。缺失字段显示未知，累计上下文快照不会冒充逐请求明细。轻续将结果索引在自己的本地数据目录，价格按本机价目表估算；也支持导入请求数据。

- 最近请求、聊天累计、日志字节、ccusage 快照各有口径。未知、过期、真实零和压缩后待测分别展示。悬浮窗跟随轻续所选或本机记录的最近活动。
- EXE 默认在 `%LOCALAPPDATA%\Qingxu` 保存自己的偏好、备份和日志，源码默认使用 `work/qingxu/data`。可用 `QINGXU_DATA_DIR` 隔离轻续数据，用 `QINGXU_CODEX_HOME` 指定初始 Codex 来源。更换绑定目录无需迁移已有文件。
- 带来源标记的摘要会核对项目和目录；同项目不同来源聊天会提示核对。普通直接粘贴的摘要无法自动验证来源，请自行确认；已保存的交接会读回并校验正文哈希。文件引用要求新会话有读取交接文件的权限。
- 普通 Markdown、Obsidian 和 ccusage 是可选接入。项目知识模板按勾选的分类创建缺失文件。消息由使用者发送，知识更新受实际授权约束。配置备份可能含凭据，应留在本机。
- 侧栏今日金额按本机时区统计当前已加载请求，使用当前本地价目表估算；点击「今日」会切换时间，但沿用统计页面的范围、模型和时区等筛选，两处金额可能不同。较大金额以 `≈` 缩写，鼠标悬停或键盘聚焦时显示完整金额，`*` 表示部分记录未计价。请求表时间显示到分钟，大额估价显示到分；双击或选中请求后按 Enter 可查看原始时间和详细估价。
- 已核对的历史快照可先显示最多 12 条请求供参考，随后同步计算；空快照不代表实际用量为零。统计页的「同步用量」更新计费数据，顶部项目选择器的「刷新」更新项目和聊天列表。

## 从源码运行

在仓库根目录使用带 Tk 的 Python 3.11 或以上版本。双击 `Preview-Demo.cmd` 可先体验标为「合成演示」的窗口，`Preview-Billing.cmd` 体验计费页，`Start-Qingxu.cmd` 启动真实数据入口。

源码运行若使用 Python 3.11–3.13，先执行 `py -3 -m pip install -r .\tools\requirements-runtime.txt` 以支持 Zstandard 压缩日志；Python 3.14 和 Windows 便携 EXE 已自带解码支持。

```powershell
$demoRoot = Join-Path $env:TEMP ('Qingxu-Demo-' + [guid]::NewGuid().ToString('N'))
py -3 -B .\tools\demo-current.py --root $demoRoot --check
.\Test-Windows.cmd
```

Windows x64 构建使用 [锁定依赖](tools/requirements-build.txt)。在已安装该依赖的 Python 环境运行 `py -3 -B .\tools\build-windows.py --output <新目录>`，或使用 `Build-Windows.cmd <新目录>`。

## 项目资料

[贡献与提交规范](docs/贡献与提交规范.md) · [版本记录](docs/版本记录.md) · [本轮统计和接续复审](docs/变更记录/QX-20261126-01.md)

- [使用指南](docs/USER-GUIDE.md) · [计费使用指南](docs/BILLING-USER-GUIDE.md) · [接手入口](START-HERE.md) · [工程交接](docs/ENGINEERING-HANDOFF.md)
- [rc4 Windows 验收](docs/verification/0.11.0-billing-rc4/README.md) · [0.11.1 Windows 验收](docs/verification/0.11.1-rc1/README.md) · [0.11.2 Windows 验收](docs/verification/0.11.2-rc1/README.md)
- [验证记录](docs/VERIFICATION.md) · [本机清单](docs/LOCAL-ACCEPTANCE.md) · [界面与交互规范](docs/UX-SPEC.md)
- [UI2 增量交接](docs/UI-REVISION-HANDOFF.md) · [rc3 本机复验](docs/verification/0.10.0-rc3/README.md)
- [rc1 远端 UI 截图与设计对照](docs/ui-handoff-0.10.0-rc1/index.html) · [0.9.3 冻结基线](docs/ui-handoff-0.9.3/index.html)
- [rc2 源码与本机验收包](https://github.com/Jovifei/Token_dishboard_codex/blob/main/releases/Qingxu-0.10.0-rc2-Local-Acceptance.zip)
- [0.9.3 Windows x64 便携版](https://github.com/Jovifei/Token_dishboard_codex/blob/main/releases/Qingxu-0.9.3-Windows-x64.zip) · [MIT 许可](LICENSE) · [源码来源](work/qingxu/provenance.json)
