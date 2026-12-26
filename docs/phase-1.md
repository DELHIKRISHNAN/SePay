# Phase 1: wallet app

## Run it (Windows PowerShell)

You need Docker with Compose, and it must be running. Docker Desktop is free for personal use but is not open source. Rancher Desktop is an open-source alternative; choose its "dockerd (moby)" engine.

From the `securepay-ai-lab` folder:

```powershell
Copy-Item .env.example .env
docker compose up --build -d --wait
Start-Process http://localhost:8000
```

Run the tests. They use a separate `securepay_test` database, so your demo data is safe:

```powershell
docker compose run --build --rm tests
```

Switch mode by changing `APP_MODE` in `.env` to `vulnerable` or `secure`, then:

```powershell
docker compose up -d --wait
```

Other useful commands:

```powershell
docker compose logs -f web                              # live log, Ctrl+C to leave
docker compose exec web python -m app.seed --reset      # wipe and re-create the demo data
docker compose down                                     # stop
```

## Demo accounts (fake)

| User | Password | Role |
|---|---|---|
| alice | alice-demo-pass-1 | user |
| bob | Welcome123 (weak on purpose) | user |
| carol | carol-demo-pass-1 | user |
| admin | admin-demo-pass-1 | admin |

## Try the flaws yourself

In vulnerable mode, log in as alice. Then repeat in secure mode.

1. Open `http://localhost:8000/transactions/2`. It is a payment from bob to carol. Secure mode answers 404.
2. Send `-500` to bob. Alice gains 500. Secure mode refuses it.
3. In the browser's developer tools, open Application, then Cookies. In vulnerable mode the HttpOnly and SameSite columns are empty.

## Security ideas in simple English

- **Argon2:** the password itself is never stored, only a slow, one-way hash. If the database is stolen, each guess costs the attacker time and memory.
- **IDOR:** being logged in is not enough. For each record, the server must also ask "does this belong to you?"
- **Rate limiting:** after 5 failures in 5 minutes for one account from one address, or 20 from one address across all accounts, login is blocked for a while. An attacker with many addresses can get around this, so real systems add MFA.
- **Cookie flags:** HttpOnly hides the cookie from JavaScript. SameSite stops other websites from using it. Expiry limits how long a stolen cookie works. Secure sends it over HTTPS only.
- **Strict validation:** define what a good amount looks like and refuse everything else. Money is stored as whole paise because decimal fractions cause rounding errors in floats.
- **Idempotency key:** each form has a unique number. If the same form arrives twice, the second one returns the first result and does not pay again.
- **Database transaction and row locks:** debit and credit are saved together or not at all, and simultaneous payments wait their turn.
- **Security log:** records who did what, but never passwords, cookies or keys.

## Known limits

- In Docker, all visitors can appear to have the same address, so the per-address limit is shared between them.
- The database has no "balance cannot be negative" rule because both modes share the tables. A real system should have one.

## Interview questions

**1. What is IDOR, and how did you fix it?**
Insecure Direct Object Reference: the app trusts an ID from the user without checking who owns the record. I added the owner check to the database query itself, and I return 404 for both "missing" and "not yours" so nothing leaks.

**2. Why do you need both an idempotency key and row locks?**
They stop different problems. The key stops one payment from being processed twice. The locks stop two different payments from spending the same balance at the same moment.

**3. Why Argon2 and not SHA-256 for passwords?**
SHA-256 is fast, so an attacker can try billions of guesses. Argon2 is deliberately slow and memory-heavy, and adds a random salt to each password. SHA-256 is fine for my session tokens, because those are long random values that cannot be guessed.

## Commit message

```text
feat: add wallet app with vulnerable and secure modes
```
