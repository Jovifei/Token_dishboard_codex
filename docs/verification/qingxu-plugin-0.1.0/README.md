# 轻续 Codex 交接插件 0.1.0 · 正式核心验收

2026-11-29，Windows 本机，正式核心验收完成。数据为合成任务，但核心验证在真实 Codex App 中运行；本段以 [release-result.json](release-result.json) 为准。

- 22项 Windows 回归全过：0失败、0异常、0跳过，退出码0。
- 真实 CodexApp：旧聊保存并读回验证；独立新聊在未给予任务值或标记的情况下读取并执行，结果与独立预期一致；跨项目读拒绝（退出1，原输出未动）；正式安装后仅给插件名的 list/read/execute 4条命令退出码全0，结果符合预期。
- 已安装到当前日用 Codex（官方原生 exe，非 Magpie 包装），installed=true、enabled=true，其他配置值保留、本地留有配置备份，安装产物与ZIP一致。
- 包 `install/plugins/Qingxu-Handoff-0.1.0-Codex-Plugin.zip`：18,450字节，SHA-256 `4178a3162fd00ec62208a966a89f3f705fb45d888ebbe188bfe434c87b74cadc`，与受测产物一致。
- 局限（不计通过，也不等于插件执行报错）：额外已安装 SAVE 复测因宿主 usage limit 中断，未产生新交接文件；多来源真实聊天选择未跑（同项目多来源由单测覆盖）；其他平台未实测。不能声称全功能全通过。
- 旧桌面缩放与隔离登录仍暂缓。源码 payload：`775f6d050969215adc1d6a3fb362abee247c68e6`。本条随 PR #5 合入 main 后生效；CI、合并与固定 Tag `qingxu-plugin-v0.1.0` 以对应记录为准。

## 历史候选验收（2026-11-29，已被上方正式验收取代）

# 轻续 Codex 交接插件 0.1.0 · 候选验收

2026-11-29，Windows 本机。该版本是独立插件候选，不是桌面版升级发布。旧桌面版 `0.12.0-ui-rc3`、快捷方式与数据保留，未安装到日用 Codex App。真实新聊天执行尚未验收；不合入 main，不分配正式 Tag。

## 产品与操作

只保留上下文交接：旧聊天选择「保存交接」，当前 Codex 生成短摘要并保存；新聊天选择「继续上次」，读取确切文件并核对现场后继续。没有统计、费用、聊天扫描、Tk、后台服务或随包运行库。宿主能力使用技能形式，不承诺额外侧栏窗口或自动创建新聊天。

入口全名为 `$qingxu-handoff:qingxu-save` 与 `$qingxu-handoff:qingxu-resume`。同项目有多条交接且未指定文件时，先选择来源。缺少真实聊天ID时明确未知；正文哈希不是模型事实或来源认证。

## 本机结果

| 验证 | 实际结果 |
| --- | --- |
| Windows / Python 3.14 文件与命令回归 | 22项通过，0失败、0异常、0跳过，最终退出码0 |
| 技能格式 | 两个 SKILL.md 均通过官方 skill-creator quick_validate，退出码0 |
| 本机官方 Codex CLI | `0.171.0-alpha.13.2`；隔离 marketplace add、plugin add、plugin list 成功 |
| 宿主入口 | 官方 app-server `plugin/read` 返回两个带命名空间的技能，enabled=true |
| 新ZIP解压与独立安装 | 在第二个空 CODEX_HOME 安装成功，全部插件文件与ZIP逐字节一致 |
| 新包脚本流程 | 分别启动 save/read/list 进程均退出0，摘要一致；另一项目read退出1拒绝 |
| 打包 | 11文件，18,450字节；确定性重复构建、无覆盖、越界输出拒绝测试通过 |
| 既有程序 | 旧 work/qingxu、桌面安装及数据无本轮改动 |
| 独立审查 | 无项目绑定、防覆盖、损坏拒绝、统计依赖方面的阻断；已修正授权措辞和Windows E盘条件 |

归档：[JSON摘要](result.json) · [插件包](../../../install/plugins/Qingxu-Handoff-0.1.0-Codex-Plugin.zip) · [完整说明](../../../plugins/qingxu-handoff/README.md)。

ZIP SHA-256：`4178a3162fd00ec62208a966a89f3f705fb45d888ebbe188bfe434c87b74cadc`。

测试覆盖：目录/工作树分离、同项目多任务不自动选择、元数据错绑、正文损坏可见、空/超长/NUL摘要、BOM与CRLF、历史碰撞不覆盖、写失败与读回失败、相对/穿越路径、硬链接与真实Windows目录联接、过期/无时区、schema与来源字段、旧格式拒绝、项目源码不写入、CLI闭环、独立包与维护源IO字节一致、无统计/GUI/网络导入。

## 异常与修正记录

- 首次20项回归出现2项失败/异常：Windows换行使重写后的元数据行带CR，读取边界已规范化CRLF；后续20项及最终22项通过。原失败日志保留，不冒充从未失败。
- 本机 PATH 的 `codex` 是 Magpie 包装，会主动覆盖 CODEX_HOME；最初一次注册写到了包装器配置目录。该次新增插件和marketplace已通过CLI撤回；最终改为直接调用官方 exe，并核对安装路径确在项目 evidence 内。
- `skills/list` 不等于插件目录发现接口。验收使用 `plugin/read` 的两个插件技能结果；单独 `skills/list` 未返回插件技能，并报告一个原有全局技能格式告警，未修改那个全局技能。未将该接口结果冒充实际聊天加载成功。
- Jovi指定执行器后，使用 `qiniu/deepseek/deepseek-v4.1-flash-1017` 处理文档、测试/CI、入口名称和换行规则；父代理独立读diff、运行测试、检查产物。测试/CI第一轮90秒超时，仅Read未写，保留诊断并在新会话重试成功。每次成功任务模型身份核验通过，不以执行器success代替业务验收。

原始本机回执在项目忽略目录 `evidence/plugin-20261129/`；子执行器诊断在 `E:/AI_Tools/Codex/tools/magpie-cli-child/runs/`，不将原始工具上下文上传仓库。

## 仍待完成

- 在日用 Codex App 正式安装，验证新聊天的实际选择/注入、当前上下文摘要生成、另一真实新聊天读回并继续任务。插件目录/CLI测试不能替代它。
- 当前Windows部署需要可写 E:/AI_Tools/Codex/data 与已装Python3.11+。其他系统路径虽有实现，未据本机结果声明全部系统可用。
- 原桌面版实际100%/200%缩放和隔离登录继续暂缓，不由无界面插件验收补算通过。
- 远端CI状态以当前PR检查为准，不能把工作流文件存在当成运行通过。

遵守原顺序：完成插件实际验收后再部署日用环境，然后更新已授权项目知识库。当前不把候选写为知识库的“已安装/已发布版本”，不移除旧桌面程序。
