# AI Sales CRM architecture

`main.py` bootstraps the Qt application, loads the local configuration, migrates the database, authenticates the operator, and wires the dashboard controllers to services.

```mermaid
flowchart LR
    UI[PyQt views] --> CTRL[Controllers]
    CTRL --> SVC[Business services]
    SVC --> DB[SQLAlchemy and SQLite]
    SVC --> XLSX[Excel export]
    CTRL --> AI[Qt AI client]
    SVC --> AI
    AI --> PROVIDER[Configured AI endpoint]
```

| Path | Responsibility |
| --- | --- |
| `ui/` | Forms, tables, and dashboard pages |
| `controllers/` | Signal wiring, refreshes, input handling, and asynchronous UI requests |
| `domain/` | Data objects and validation rules |
| `services/` | Role and ownership checks, customer operations, sales metrics, Excel export, and AI request/response contracts |
| `database/` | SQLAlchemy models, transaction scopes, and additive SQLite migrations |
| `config/` | Configuration paths, blank template, and release version |
| `tests/`, `scripts/` | Regression checks, local HTTP fixtures, and Windows packaging |

The UI delegates database work to services. Customer queries enforce the current operator's role and record ownership. AI requests use Chat Completions and validate structured responses before showing or storing results. Reports and plans can generate while the app is open. Data and user configuration are stored outside the executable's temporary extraction directory.

For validation, run the suite in the root with Qt offscreen as shown in the README. Tests cover authentication, permissions, legacy data upgrades, Excel export, Qt flows, and simulated AI results. Build and test an actual executable separately with the release scripts before distributing a Windows ZIP.
