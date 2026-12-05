# AI Sales CRM

[English](README.en.md) · [架构与测试](docs/architecture.md) · [操作手册](docs/使用说明.txt) · [更新日志](docs/更新日志.md)

AI Sales CRM 是面向小型外贸销售团队的 Windows 桌面应用。它把原来分散在表格和聊天记录里的客户跟进、产品资料、广告数据与销售复盘集中到本机工作台。

| 功能 | 已实现 |
| --- | --- |
| 客户与销售 | 首次管理员初始化、角色权限、客户搜索与筛选、跟进提醒、成交统计、Excel 导出 |
| 产品与广告 | 产品档案、广告表现手动录入、按币种统计、排名和增长看板 |
| 可选 AI 辅助 | 粘贴对话进行客户分析和英文回复起草，以及产品分析、客户画像、广告策略、营销报告和运营计划 |

技术栈为 Python、PyQt6、SQLite、SQLAlchemy、openpyxl；Windows 发布包用 PyInstaller 构建。当前界面以中文为主。客户聊天与广告指标由用户录入，英文回复需人工审核并发送。应用不提供 Meta Ads 或 WhatsApp 自动同步，也没有跨设备数据库同步。

## 安装与使用

在 Windows PowerShell 中进入项目根目录。建议使用已用于回归测试的 Python 3.14 x64：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

1. 首次启动创建管理员，随后用该账号登录。没有预置账号。
2. 在客户管理添加一位测试客户，记录跟进，查看销售概览并导出当前筛选结果。
3. 建立产品档案，录入测试广告记录，再查看相同币种下的指标与排名。
4. 如需 AI，从 [INI 模板](config/config.example.ini) 生成的 `config/config.ini` 填写接口根地址、模型和输出格式。API Key 优先读取进程环境变量 `AI_CRM_API_KEY`，为空时使用 INI 内的 `api_key`。 [.env.example](.env.example) 是变量参考，程序不会自动加载 `.env`。

基础 CRM 使用本地 SQLite，无需模型账号。触发 AI 时，相关输入或业务摘要会发往配置的服务商。试用时建议使用合成数据。源码运行默认数据库位于 `%LOCALAPPDATA%\AI Sales CRM`。

## 测试与打包

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试使用临时 SQLite 文件和本机模拟 HTTP 服务。无须真实 API Key。构建 Windows x64 发布包可运行 `build.bat`，详见[安装与升级说明](docs/安装说明.txt)。

## 开发路线

- 增加合成样例和可复现的 Windows 打包验收。
- 验证更多兼容模型的结构化输出，并完善配置反馈。
- 根据实际使用反馈评估 CSV 导入、英文界面以及授权的广告数据导入。

发布候选采用 [GPL-3.0-only](LICENSE)，与所用 PyQt6 的 GPL 发行版一致。第三方依赖各自适用其许可。

## Grok 接入计划

项目已支持配置 OpenAI 兼容的 Chat Completions 服务。Grok 是首个计划验证的服务，可从现有 OpenAI 兼容配置接入，但当前版本尚未实际调用。首轮用合成对话检查 JSON 校验、英文回复是否保留原始事实，以及错误提示是否清楚，回复仍由人工审核发送。 [Grok API documentation](https://docs.grok.com/developers/rest-api-reference/inference/chat-completions).
