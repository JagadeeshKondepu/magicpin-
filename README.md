# Vera Bot — magicpin AI Challenge Submission

## Approach

Single-prompt LLM composer (GPT-4o-mini, temperature=0) that receives all 4 contexts as structured text and returns `{body, cta, rationale}` as JSON.

**Key design decisions:**

1. **Deterministic composition** — `temperature=0` ensures reproducible output for the same inputs.
2. **Suppression dedup** — `fired_suppressions` set prevents re-sending the same trigger in a session.
3. **Auto-reply detection** — if the merchant sends the same message verbatim twice in a row, the bot exits gracefully instead of burning turns.
4. **Intent routing** — reply handler checks for action-intent phrases ("yes", "go ahead", "kar do") and instructs the LLM to deliver value immediately, not ask another qualifying question.
5. **Context versioning** — `/v1/context` is idempotent on `(scope, context_id, version)`; higher version replaces atomically.
6. **Trigger expiry + suppression** — expired triggers are skipped; suppression keys prevent duplicate sends.

## Running locally

```bash
pip install -r requirements.txt
export OPENAI_API_KEY=sk-...
uvicorn bot:app --host 0.0.0.0 --port 8080
```

Then test:
```bash
export BOT_URL=http://localhost:8080
python judge_simulator.py
```

## Deploying (Render / Railway / Fly)

Set env var `OPENAI_API_KEY` in the platform dashboard, then deploy. The `Procfile` handles the start command.

## What additional context would have helped most

- The full 50-merchant + 200-customer + 100-trigger expanded dataset (only seeds provided)
- Real WhatsApp template names approved by Meta (used placeholder names)
- Merchant language detection per-turn (currently uses `identity.languages` as a static signal)
