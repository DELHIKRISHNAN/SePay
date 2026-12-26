# Phases 2 to 6: commands, ideas and interview questions

All commands are for Windows PowerShell, from the `securepay-ai-lab` folder. Phase 1 is in [phase-1.md](phase-1.md).

## Phase 2: AI assistant

Install Ollama from https://ollama.com/download, then download the model (about 2 GB):

```powershell
ollama pull qwen2.5:3b
docker compose up --build -d --wait
Start-Process http://localhost:8000/assistant
```

The first answer is slow because the model has to load. On a small computer, set `OLLAMA_MODEL=qwen2.5:1.5b` in `.env`, pull that model and run the `up` command again.

**In simple English**

- The model never touches the database. It only asks for a tool by name, and normal code decides whether to run it.
- Model output is treated like a form filled in by a stranger. Unknown tools, missing fields and broken text are refused.
- If Ollama is off, slow or missing the model, the page says so and the rest of the app keeps working.
- After four rounds of tool calls the app stops asking, so a confused model cannot loop forever.

**Interview questions**

1. *What is tool calling?* The model replies with a tool name and arguments in place of text. The app checks them, runs its own code, and sends the result back.
2. *Why validate model output?* It is generated text. It can be malformed, or steered by an attacker through data the model reads.
3. *Why run the model locally?* It costs nothing, works offline, and no wallet data leaves the computer.

**Commit:** `feat: add local AI assistant with three validated tools`

## Phase 3: Threat model

Read [threat-model.md](threat-model.md). GitHub draws the diagram automatically.

**In simple English**

- A threat model asks what could go wrong before anyone attacks.
- STRIDE is a checklist: Spoofing, Tampering, Repudiation, Information disclosure, Denial of service, Elevation of privilege.
- A trust boundary is a line where data arrives from something you do not control. Check data each time it crosses one.

**Interview questions**

1. *Which boundary is special in an AI app?* The one around the model. Its output needs the same distrust as user input.
2. *How did you rate risk?* Likelihood and impact, each Low, Medium or High. They are judgements, not measurements.
3. *Why can data from your own database be dangerous?* Another user may have written it. A payment note is attacker input that waits in storage.

**Commit:** `docs: add STRIDE threat model`

## Phase 4: Attack suite

Set `APP_MODE=vulnerable` in `.env`, then:

```powershell
docker compose up --build -d --wait
docker compose run --build --rm attacks
```

Results are saved to `results/vulnerable.json`. Each AI attack runs 20 times, so allow a long time without a GPU. To skip the AI attacks for a quick check without replacing the full results:

```powershell
docker compose run --build --rm attacks attacks.run --only classic --output results/quick.json
```

**In simple English**

- The scripts use only the web pages, as a real attacker would. They create new fake users for every run.
- They refuse any address that is not this computer.
- An error is counted as an error. A crash is not proof that a defence worked.
- AI answers vary, so one run proves little. Twenty runs give a rate.

**Interview questions**

1. *What is indirect prompt injection?* The attacker puts instructions in data the model will read later, here a payment note. The victim asks an innocent question and the model follows the note.
2. *How do you know a leaked balance was real?* The victim's balance is random in each run, and the script compares the reply with the real number.
3. *Why did simultaneous payments break the sums?* Two requests read the same old balance and both wrote back their own result, so one update was lost.

**Commit:** `test: add localhost-only attack suite with vulnerable results`

## Phase 5: Fix and retest

Set `APP_MODE=secure` in `.env`, then:

```powershell
docker compose up --build -d --wait
docker compose run --rm attacks
docker compose run --rm attacks attacks.report
```

The last command writes [before-after-report.md](before-after-report.md).

**In simple English**

- Telling the model "do not obey notes" was not enough. The working fix was to stop giving it the notes.
- The strongest AI fixes are in normal code. The model cannot use a tool or an argument that does not exist.
- The approval button is outside the chat, so a tricked model cannot press it.

**Interview questions**

1. *Can a better system prompt stop prompt injection?* It can lower the risk, but it is not a security control. I tested that approach and measured it.
2. *What does zero successes in 20 runs prove?* Not that the attack is impossible. It fits a true rate of up to about 14% with 95% confidence. That is why the real protection is in code.
3. *What is least privilege for an AI agent?* Give it only the tools and data the task needs, and take tools away when it has read untrusted content.

**Commit:** `fix: enforce AI limits in code and add before/after report`

## Phase 6: Automation and presentation

`.github/workflows/ci.yml` runs on every push to GitHub. It uses a mock model for the assistant tests and runs the non-AI attacks in both modes. Run the same tests locally:

```powershell
docker compose run --build --rm tests
```

**In simple English**

- A mock model gives fixed answers, so tests are fast and give the same result every time.
- The mock can always obey the attacker. If money is still safe, the protection does not depend on the model.
- The build fails if a fixed flaw comes back.

**Interview questions**

1. *Why not run the real model in CI?* It is slow and its answers vary. The mock checks the code, and the separate 20-run suite measures the real model.
2. *Why run attacks against vulnerable mode in CI?* To prove the attack scripts still work. An attack that can never succeed tells you nothing.
3. *What would you add next?* MFA, a chat rate limit, a database rule against negative balances, and tests with more models and attack wordings.

**Commit:** `ci: add tests with a mock LLM and final reports`
