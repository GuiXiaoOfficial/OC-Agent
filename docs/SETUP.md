# 工作站搭建与排障

## 1. 环境与本地资源

本机核心及节点版本可按 [ComfyUI 源码快照](../comfyui/README.md) 获取。

| 项目 | 当前 RC2 的要求 |
| --- | --- |
| Windows | 在原工作站为 Windows 11；用同一个 Windows 用户启动 Studio 和 Chrome。Chrome 默认在 `C:\Program Files\Google\Chrome\Application\chrome.exe`，本机生成会核对浏览器进程。 |
| ComfyUI | 现版固定检查目录 `F:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI`、版本 `0.42.1` 和端口 `8188`。这是原工作站的固定配置，不是自动找路径。 |
| Python / GPU | 原工作站为 Python 3.13.11；入口复用 ComfyUI 自带 Python。需 `aiohttp`、`Pillow`、`numpy`、`cv2`、`psutil`、`pywin32`，及 NVIDIA CUDA、`nvidia-smi`。不建议为了启动 Studio 升级已可用的 ComfyUI 环境。 |
| 模型和节点 | 模型从 ComfyUI 的本机目录扫描；底模与 LoRA 必须匹配。服务端须提供 `/experiment/models`；图像回传使用固定摘要的 `SaveImageWebsocket`，图生图使用固定摘要的 VideoHelperSuite。参考、姿态、Detailer、分块各需相应的本机节点和已登记组件。不要用同名文件替换固定版本。 |
| 角色与工作流 | 从原工程备份恢复完整的 `reference/`、`manifests/`、`workflow/v1.1/`、`workflow/references/`，以及代码引用的冻结索引、母版清单和登记文件。具体文件列表与 SHA-256 在 [资源校验表](../v2/studio/core.py) 和 [工作流模板校验表](../v2/studio/pipeline.py) 中。正式母版及其复制件必须与登记摘要一致。 |
| 漫画 PDF | 现版另用作者工作站已有的本机 Python 出版环境（`~/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe`），需 ReportLab、Pillow、pypdfium2。缺少时 PDF 会明确报错；不要据此判断项目文件损坏。 |

仅在自己的工作站恢复你有权使用的文件。旧的运行记录、授权凭证及持久化草稿不是安装前置条件，不要从别人的机器复制 DPAPI 授权文件。示例素材未随仓库分发。

## 2. 只读检查

在 PowerShell 运行以下请求，不会排生成任务：

```powershell
Invoke-RestMethod http://127.0.0.1:8188/system_stats
Invoke-RestMethod http://127.0.0.1:18745/health
```

检查 ComfyUI 的版本和 CUDA，以及 Studio 返回的版本、构建标识。想检查 Python 导入与原有母版登记，可从原工作站项目目录运行：

```powershell
Push-Location .\v2\studio
try {
  & 'F:\ComfyUI-aki\ComfyUI-aki-v3.2\python\python.exe' -B -X utf8 -c 'import server, core; print(server.wf.VERSION, server.BUILD); print(len(core.resources()))'
} finally { Pop-Location }
```

在完整工作站上应显示 `2.0.0-rc2 studio-rc2-daily-v1` 和 `8`。这只验证导入与本地资源，不代表 GPU 已出图。要验收生成，请在 Chrome 用自己的可丢弃图片或纯文本、小批量实际生成一次，核对历史和最终 PNG。

## 3. 遇到报错

- **8188 离线 / 版本不符**：先恢复原 ComfyUI 实例，核对 `/system_stats`。不要同时启两个实例争用同一张 GPU。
- **18745 被占用**：用 `/health` 确认当前服务版本；先查是否还有在途任务，再决定关闭旧实例。仅刷新不能切换服务版本。
- **冻结依赖、母版摘要或模型架构不符**：恢复原文件、节点和登记，不要跳过校验。确认模型已放进本机实际扫描的 ComfyUI 目录。
- **点击没有出图**：看预检与原生队列。未知状态按原任务编号核对 History；不要重新排队、清预留或删缓存。
- **没有 Windows 授权弹窗**：先看设置中的当前授权状态；若没有生效，确认是在当前用户的本机 Chrome 里点击了生成。不要使用脚本模拟普通创作授权。
- **图片导入失败**：检查是静态 PNG、分辨率及大小合规。比例不一致时明确选裁切或补边。
- **漫画导出失败**：先保存版本，检查字体和 PDF 出版环境。保留工程以便修复后重新导出。

## 4. 仓库范围

`v2/studio/` 是当前入口，`v2/` 也保留必要共用模块与旧入口。历史实验原片、日志、训练与课程资料不在此仓库。`v2/evidence/inventory.json` 仅保留界面离线读取的公开式 KSampler 参数定义，不含原机器记录。部分历史测试需要原工作站的测试夹具：新克隆不应把缺夹具误判为 GPU 或代码故障。
