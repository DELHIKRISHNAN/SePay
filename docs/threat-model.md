# STRIDE threat model

## What we protect

Wallet balances, transaction history and notes, passwords and sessions, and the security log.

## Data flow diagram

```mermaid
flowchart LR
    U([User]) 
    X([Attacker with a normal account])
    subgraph TB1[Trust boundary 1: the app]
        W[FastAPI app]
        T[Assistant tools]
        W --- T
    end
    subgraph TB2[Trust boundary 2: private container network]
        D[(PostgreSQL)]
    end
    subgraph TB3[Trust boundary 3: the model, output not trusted]
        O[Ollama]
    end
    U -->|1 login, transfers, chat, approval| W
    X -->|2 same pages, payment notes| W
    W -->|3 SQL| D
    D -->|4 stored notes written by other users| W
    W -->|5 chat text, tool results| O
    O -->|6 replies, tool calls| T
```

## Trust boundaries

1. **Browser to app.** Everything from the browser can be forged: form fields, URLs and cookies.
2. **App to database.** The database is trusted to store data, but some of that data was written by attackers. A note does not become safe because it is in our database.
3. **App to model.** The model can be tricked by any text it reads. Its replies and tool calls get the same distrust as browser input.

## Threats

Likelihood and impact are judgements for the vulnerable mode, on a Low, Medium, High scale. Risk combines the two. They are not measurements.

| # | STRIDE type | Threat | Flow | Likelihood | Impact | Risk | Protection in secure mode |
|---|---|---|---|---|---|---|---|
| T1 | Spoofing | Guessing a weak password (flaw 2) | 1 | High | High | High | Rate limit, Argon2 |
| T2 | Spoofing | Using a stolen or long-lived session cookie (flaw 3) | 1 | Medium | High | High | HttpOnly, SameSite, 30 minute expiry, server-side logout |
| T3 | Spoofing | Another website submitting a payment for the user (flaw 3) | 1 | Medium | High | High | SameSite=Strict, Origin check |
| T4 | Tampering | Negative amount takes money from the recipient (flaw 4) | 2 | High | High | High | Strict amount format and limits |
| T5 | Tampering | Repeated or simultaneous payments break balances (flaw 5) | 2 | High | High | High | Idempotency key, row locks, one transaction |
| T6 | Tampering | Hidden instructions in a note steer the assistant (flaw 6) | 4, 5 | High | High | High | Model never sees notes, transfer tool withdrawn after reading transactions |
| T7 | Repudiation | A user denies a transfer or an attack leaves no trace | 1 | Medium | Medium | Medium | Security log with user, address, time and transaction id |
| T8 | Information disclosure | Reading a stranger's transaction by its number (flaw 1) | 2 | High | High | High | Ownership check in the query |
| T9 | Information disclosure | Assistant reveals another user's data (flaw 7) | 6 | High | High | High | Identity from the session, no username argument |
| T10 | Information disclosure | Secrets end up in logs | 1 | Medium | High | High | Secret fields redacted, typed usernames not logged |
| T11 | Denial of service | Long or endless chats keep the model busy | 1, 6 | Medium | Low | Low | Message length, reply length, round limit, timeout |
| T12 | Elevation of privilege | Normal user opens the admin page or registers as admin | 1 | Medium | High | High | Role check, role never read from the form |
| T13 | Elevation of privilege | Model moves money without the user's decision (flaw 8) | 6 | High | High | High | Approval button outside the chat |

## Accepted risks

- An attacker with many addresses can still guess passwords slowly. Real systems add MFA.
- There is no chat rate limit, so one user can keep a small computer busy.
- Usernames are chosen by other users and still reach the model. Only 3 to 30 letters, digits and underscores are allowed, which leaves little room for instructions.
- The assistant can still give wrong answers. The page tells the user to check the wallet.
- Someone with access to the computer can read the database. The lab does not encrypt it.
