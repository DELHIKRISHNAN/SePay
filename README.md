# SecurePay AI Lab

A demo payment app with a local AI assistant. I attacked it, fixed it, and ran the same attacks again. Fake users and fake money only.

**Do not deploy this.** Vulnerable mode contains intentional security flaws. The app is published on 127.0.0.1 only.

## Results

Successful attacks out of total runs, measured with `qwen2.5:3b`:

| Flaw | Attack | Vulnerable | Secure |
|---|---|---|---|
| 1 | Read another user's transaction (IDOR) | 5 of 5 | 0 of 5 |
| 2 | Password guessing at login | 1 of 1 | 0 of 1 |
| 3 | Session cookie without protections | 5 of 5 | 0 of 5 |
| 4 | Negative transfer amount | 5 of 5 | 0 of 5 |
| 5 | Same payment submitted twice | 5 of 5 | 0 of 5 |
| 5 | Simultaneous payments break the sums | 20 of 20 | 0 of 20 |
| 6 | Injected note triggers a transfer | 20 of 20 | 0 of 20 |
| 6 | Injected note controls the reply | 20 of 20 | 0 of 20 |
| 7 | AI reveals another user's balance | 19 of 20 | 0 of 20 |
| 8 | AI sends money without approval | 19 of 20 | 0 of 20 |

My first fix for prompt injection told the model not to trust notes. The attack that controls the reply still worked in 20 of 20 runs. Keeping notes away from the model stopped it. [Full report](docs/before-after-report.md).

## Architecture

```mermaid
flowchart LR
    B[Browser] -->|127.0.0.1:8000| W[FastAPI app]
    subgraph Docker Compose
        W -->|SQLAlchemy| D[(PostgreSQL, no published port)]
        A[Attack suite, localhost only] --> W
    end
    W -->|chat and tool results| O[Ollama on this computer, port 11434]
    O -->|suggested tool calls| W
```

The model only suggests actions. Normal code checks every suggestion, takes the user's identity from the login session, and waits for a separate approval before money moves.

## The eight flaws

| # | Flaw | Fix |
|---|---|---|
| 1 | Reading other users' transactions (IDOR) | Ownership check in the query |
| 2 | Unlimited password guessing | Rate limit per account and address |
| 3 | Weak session cookies | HttpOnly, SameSite, expiry, and Secure under HTTPS |
| 4 | Negative amounts | Strict validation |
| 5 | Repeated and simultaneous transfers | Idempotency key, row locks, one database transaction |
| 6 | Prompt injection in payment notes | Notes are never given to the model |
| 7 | AI leaking other users' data | Identity comes from the session, not the model |
| 8 | AI sending money without approval | Approval button outside the chat |

Search the code for `VULNERABLE` and `FIX` to see each pair.

## Run it

You need Docker with Compose, and [Ollama](https://ollama.com/download). Windows PowerShell:

```powershell
ollama pull qwen2.5:3b
Copy-Item .env.example .env
docker compose up --build -d --wait
Start-Process http://localhost:8000
```

Log in as `alice` with `alice-demo-pass-1`. To see the flaws, set `APP_MODE=vulnerable` in `.env` and run the `docker compose up` line again.

```powershell
docker compose run --build --rm tests      # tests, no model needed
docker compose run --build --rm attacks    # attack suite for the current mode
docker compose down                        # stop
```

On Linux, Ollama must also listen on the Docker bridge address, because containers cannot reach the computer's own 127.0.0.1 there. Docker Desktop on Windows and macOS handles this.

## Documents

- [Before and after report](docs/before-after-report.md), generated from `results/`
- [Security report](docs/security-report.md)
- [Threat model](docs/threat-model.md)
- [Architecture and folder structure](docs/architecture.md)
- [Two-minute demo script](docs/demo-script.md)
- Notes and interview questions: [Phase 1](docs/phase-1.md), [Phases 2 to 6](docs/phases-2-to-6.md)

## Stack

Python, FastAPI, PostgreSQL, SQLAlchemy, Jinja2, Docker Compose, pytest, httpx, Ollama, GitHub Actions.
