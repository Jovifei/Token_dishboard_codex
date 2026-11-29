# 轻续 Windows 安装包

当前版本：**0.12.0-ui-rc3**。完整解压后双击 `轻续.exe`，无需安装 Python。历史安装包均保留。

[下载 Windows x64 便携包](Qingxu-0.12.0-ui-rc3-Windows-x64.zip) · [校验值](SHA256SUMS.txt) · [本版本清单](Qingxu-0.12.0-ui-rc3-manifest.json) · [验收结果](../docs/verification/0.12.0-ui-rc3/README.md)

修复日期反复开窗、密集纹理平铺与重复刷新的停顿，保留功能和键盘。Windows官方524项及5项权限补测通过；真实鼠标、分钟输入与键盘、新EXE隔离运行和压缩日志读取已验。实际系统100%/200%与隔离认证的真实Codex接续暂缓，不计通过。

桌面既有源码安装已原位更新34文件，14个data文件和原快捷方式保留；ZIP为同源冻结EXE，通过源码核对一致，不能把两种形态称为二进制相同。EXE默认数据在 `%LOCALAPPDATA%\Qingxu`；`QINGXU_DATA_DIR`可指定已有目录，更换位置不自动迁移数据。

ZIP SHA-256：`b8fd6f13ff2fc9b593371da3886d1be4a825f835fdb0d6ae342a51ee46cec71e`。本目录更新随PR #4合入main后生效。

[使用指南](../docs/USER-GUIDE.md) · [版本记录](../docs/版本记录.md)。
