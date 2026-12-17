# 本机 ComfyUI 版本

本机实际使用 **ComfyUI 0.42.1**，核心提交 [`63be2f9b`](https://github.com/Comfy-Org/ComfyUI/commit/63be2f9b82ad0dac88a7ceaa28a9cf3154125a18)。核心和本机安装的 11 个节点以 Git 子模块固定到实际提交，避免把上游版本跟随到最新。[版本清单](source-lock.json) 记录了全部来源、提交、主要 Python 版本及 Studio 所需文件摘要。LTXVideo 使用 Git LFS；涉及其跟踪文件的本地状态未能完整复核，其上游提交已核验。

## 获取同一版源码

已有仓库时从仓库根目录执行：

```powershell
git pull --ff-only
git -c core.autocrlf=true submodule update --init --recursive
git submodule status
```

不建议在正在使用的 ComfyUI 上直接覆盖文件。先在独立目录核对 `vendor/ComfyUI`，按需要从 `vendor/comfyui-nodes` 安装选定节点至独立 ComfyUI 的 `custom_nodes/`。不需要为 Studio 一次加载所有节点。依赖、CUDA、模型和 OC 母版仍按 [工作站搭建与排障](../docs/SETUP.md) 单独准备；这不是绘世启动器的一键安装包。

## Studio 会校验三个文件的原始字节

本机文件仅有 Windows CRLF 行尾区别，内容和固定的上游提交一致，但更换行尾会改变 SHA-256。[windows-crlf/](windows-crlf/) 保留本机实际字节；对照 [版本清单](source-lock.json)，用 `Get-FileHash -Algorithm SHA256` 检查恢复后的路径。仅在独立恢复环境中、摘要与清单不符且确认为行尾差异时，使用对应副本；不要用它覆盖不明版本。

ComfyUI 和节点的版权与许可证以各自固定提交为准。副本来源：[ComfyUI](https://github.com/Comfy-Org/ComfyUI/tree/63be2f9b82ad0dac88a7ceaa28a9cf3154125a18)、[VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite/tree/4ee72c065db22c9d96c2427954dc69e7b908444b)。模型、输入、输出、日志、账号配置、绘世启动器和整套 Python 环境不在此仓库。
