# Antigravity File Launcher（文件启动器）

一款面向 **Google Antigravity 2.0** 的轻量级原生插件（MCP App + Rule），解决在对话中点击 `.bat` / `.exe` / `.ps1` 等文件默认只能查看源码、无法直接运行或快速打开所在文件夹的痛点。

---

## 核心特性

- **对话底部内嵌文件卡片**
  - 每当 AI 生成、修改或指引你操作本地文件时，在回复最底部自动渲染一张紧凑、适配深色/浅色主题的快捷文件卡片。
  - **可执行文件**（`.bat` / `.cmd` / `.exe` / `.ps1` / `.vbs` / `.msi` / `.lnk` / `.com`）：提供 **▶ 直接运行** 与 **📂 在文件夹中显示** 两个一键图标按钮。
  - **非可执行文件**（源码、配置、文档、CAD 等）：仅提供 **📂 在文件夹中显示**，保持界面清爽。
- **右侧辅助栏「文件启动器」面板**
  - 自动按 **左侧工作文件夹 → 对话 → 文件** 三级折叠卡片组织展示，仅显示有文件的项目与对话。
  - 精准提取聊天正文里真正提到的文件（自动过滤 AI 内部思考与后台工具调用经过的无关文件），并按最近活跃自动排序。
  - 文件按后缀自动着色标签，路径精简显示最后三层目录（悬停查看完整路径）。
- **安全隔离**
  - 实际执行启动与打开资源管理器的工具均设为 `visibility: ["app"]`，**仅用户亲自点击 UI 按钮可触发，AI 模型不可见、不可调用**。
  - Windows 原生调用 `ShellExecuteW`（自动将工作目录设为文件所在目录，完整支持中文路径与空格）与 `explorer.exe /select`，点按立即运行无多余弹窗。
- **极致轻量与零磁盘增长**
  - 纯 Python 3.8+ 标准库实现，**零第三方依赖**，无需 `pip install` 或 Node 打包。
  - 平时阻塞等待 STDIO，**0% 后台 CPU、无轮询**；纯内存 mtime 缓存，不写任何日志或数据库到磁盘。

---

## 环境要求

- **Google Antigravity 2.0**（推荐 Windows 10 / 11，亦兼容基础跨平台能力）
- **Python 3.8+**（确保 `python` 命令在系统 `PATH` 中可用）

---

## 安装方法

1. 将本仓库克隆或下载到 Antigravity 全局插件目录：

```powershell
git clone https://github.com/fanxuyang52/antigravity-file-launcher.git "$env:USERPROFILE\.gemini\config\plugins\file-launcher"
```

2. 打开 Antigravity（无需重启，新插件会被自动发现；如已打开可在 **Plugins** 页面确认「文件启动器」处于启用状态）。
3. **开始使用**：
   - 在任意对话中，AI 提及可执行文件或交付文件时，回复底部会自动出现「快捷文件」卡片；
   - 点击右侧辅助栏的 **`Plugins > 文件启动器`**，即可常驻浏览各工作文件夹与对话中的文件。

> **提示**：如果你的系统里 `python` 不在 `PATH` 中，可手动将 `mcp_config.json` 中的 `"command": "python"` 修改为你本机 Python 可执行文件的完整路径。

---

## 目录结构

```text
file-launcher/
├── plugin.json             # Antigravity 插件清单
├── mcp_config.json         # MCP Server 启动配置
├── hooks.json              # Stop 生命周期钩子（防漏弹卡片硬兜底）
├── assets/
│   └── logo.svg            # 插件图标
├── hooks/
│   └── check_file_card.py  # 毫秒级本轮文件卡片漏检校验脚本
├── rules/
│   └── AGENTS.md           # 对话底部自动卡片触发规则
└── server/
    ├── server.py           # 零依赖纯 Python 标准库 MCP Server
    ├── inline.html         # 对话内嵌快捷文件卡片 UI
    └── panel.html          # 右侧辅助栏三级折叠文件启动器 UI
```

---

## License

[MIT](./LICENSE)
