# Architecture

```mermaid
flowchart LR
    B[Browser on this computer] -->|127.0.0.1:8000| W[FastAPI app]
    W -->|SQLAlchemy| D[(PostgreSQL)]
    W -->|chat and tool results| O[Ollama on this computer, port 11434]
    A[Attack suite] -->|127.0.0.1:8000 only| W
    subgraph Docker Compose
        W
        D
    end
```

- The web app is published on 127.0.0.1 only. Other devices on the network cannot reach it.
- PostgreSQL has no published port. Only the containers can reach it.
- Ollama runs directly on the computer, not in Docker. Inside a container, `localhost` means the container itself, so the app reaches Ollama through `host.docker.internal:11434`. That is the same service as `http://localhost:11434` on the computer.
- `APP_MODE` picks the vulnerable or secure path. Search the code for `VULNERABLE` and `FIX` to see each pair.

## Folder structure

```text
securepay-ai-lab/
├── app/
│   ├── main.py            start-up, security headers, health check
│   ├── config.py          settings from .env
│   ├── database.py        database connection
│   ├── models.py          tables
│   ├── security.py        Argon2, sessions, roles, login rate limit
│   ├── events.py          security event log
│   ├── seed.py            fake users and money
│   ├── templating.py      page rendering
│   ├── routes/            auth.py, wallet.py, assistant.py, admin.py
│   ├── services/          wallet.py, llm.py (Ollama client), assistant.py (tools)
│   ├── templates/         HTML pages
│   └── static/            CSS
├── tests/                 tests, with a mock LLM
├── attacks/               attack suite and report generator
├── results/               JSON from real runs
├── docs/                  threat model, reports, phase notes, demo script
├── .github/workflows/     GitHub Actions
├── docker-compose.yml
├── Dockerfile
└── .env.example
```
