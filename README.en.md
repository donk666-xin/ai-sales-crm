# AI Sales CRM

[简体中文](README.md) · [Architecture and tests](docs/architecture.md) · [User guide (Chinese)](docs/使用说明.txt)

AI Sales CRM is a Windows desktop workspace for small export sales teams. It brings customer follow-ups, product records, manually entered ad metrics, and sales reporting together in a local SQLite database. The current interface is primarily in Chinese.

| Area | What is implemented |
| --- | --- |
| CRM | First-run administrator setup, role-based access, customer filtering, reminders, sales summaries, and Excel export |
| Products and ads | Product records, manual daily ad metrics, currency-specific rankings, and growth dashboards |
| Optional AI | Analysis of pasted conversations, English sales reply drafts, product and persona analysis, ad strategy, reports, and daily plans |

The app uses Python, PyQt6, SQLAlchemy, SQLite, and openpyxl. The Windows build uses PyInstaller. Operators enter ad data and paste conversations manually. They review and send messages themselves. The current release has no Meta Ads or WhatsApp sync and no shared database across devices.

## Run locally

From the repository root in Windows PowerShell, using Python 3.14 x64:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Create the first administrator and sign in. Add a sample customer, log a follow-up, and export the filtered customer list to Excel. Create a product and enter a sample ad record to explore growth and ranking views.

AI is optional. Startup creates `config/config.ini` from the [INI template](config/config.example.ini) when needed. Set the provider's Chat Completions base URL, model, and supported JSON format in that file. Supply the key through `AI_CRM_API_KEY` or the INI `api_key` field. [.env.example](.env.example) documents the environment variable. The process inherits that variable from its launcher. During AI requests, the configured provider receives the input text or business summary for the chosen feature.

## Tests and roadmap

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite uses disposable SQLite databases and a mock server on the local loopback interface. For Windows packaging and data upgrades, see the [installation guide (Chinese)](docs/安装说明.txt). Upcoming work includes a synthetic demo dataset, reproducible packaging checks, and broader provider compatibility testing. CSV import, English localization, and an authorized ad data import are possible follow-up work.

This release candidate uses [GPL-3.0-only](LICENSE), in line with the GPL distribution of PyQt6. Third-party dependencies retain their respective licenses.

## Grok integration plan

AI Sales CRM already supports configurable OpenAI-compatible Chat Completions providers. Grok is the first provider planned for integration testing. The existing OpenAI-compatible provider settings are the starting point; this release has not made a live Grok API call. With synthetic sales conversations, the first checks will cover JSON validation, factual consistency in English reply drafts, and clear handling of API errors. Operators will still review and send replies themselves. [Grok API documentation](https://docs.grok.com/developers/rest-api-reference/inference/chat-completions).
