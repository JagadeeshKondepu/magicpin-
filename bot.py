"""
Vera Bot — magicpin AI Challenge
FastAPI server implementing all 5 required endpoints.
"""
import os, time, uuid, json
from datetime import datetime, timezone
from typing import Any, Optional
from fastapi import FastAPI
from pydantic import BaseModel
from google import genai
from google.genai import types

app = FastAPI()
START = time.time()

# ── In-memory stores ──────────────────────────────────────────────────────────
contexts: dict[tuple[str, str], dict] = {}   # (scope, context_id) -> {version, payload}
conversations: dict[str, list] = {}          # conversation_id -> [turns]
fired_suppressions: set[str] = set()         # suppression_keys already sent this session

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get(scope: str, cid: str) -> Optional[dict]:
    entry = contexts.get((scope, cid))
    return entry["payload"] if entry else None


def _compose(category: dict, merchant: dict, trigger: dict, customer: Optional[dict] = None) -> dict:
    """Call LLM to compose a Vera message from the 4 contexts."""
    kind = trigger.get("kind", "")
    scope = trigger.get("scope", "merchant")
    send_as = "merchant_on_behalf" if scope == "customer" else "vera"

    system = (
        "You are Vera, magicpin's merchant AI assistant. "
        "Compose a single WhatsApp message using ONLY the data provided. "
        "Rules: peer/colleague tone (not promotional), Hindi-English code-mix if merchant languages include 'hi', "
        "anchor on ONE concrete verifiable fact (number/date/source), single CTA at the end, "
        "no preamble, no self-introduction after first message, no fabricated data, "
        "no taboo words from category voice. "
        "Return JSON: {\"body\": \"...\", \"cta\": \"open_ended|yes_stop|none\", \"rationale\": \"...\"}"
    )

    user_parts = [
        f"TRIGGER kind={kind} scope={scope}",
        f"TRIGGER payload={trigger.get('payload', {})}",
        f"CATEGORY slug={category.get('slug')} voice={category.get('voice',{}).get('tone')} "
        f"taboos={category.get('voice',{}).get('vocab_taboo',[])} "
        f"peer_stats={category.get('peer_stats',{})} "
        f"digest_top={category.get('digest',[])[0] if category.get('digest') else 'none'}",
        f"MERCHANT id={merchant.get('merchant_id')} name={merchant.get('identity',{}).get('name')} "
        f"city={merchant.get('identity',{}).get('city')} locality={merchant.get('identity',{}).get('locality')} "
        f"languages={merchant.get('identity',{}).get('languages',[])} "
        f"subscription={merchant.get('subscription',{})} "
        f"performance={merchant.get('performance',{})} "
        f"signals={merchant.get('signals',[])} "
        f"offers={merchant.get('offers',[])} "
        f"customer_aggregate={merchant.get('customer_aggregate',{})} "
        f"last_conversation={merchant.get('conversation_history',[][-1:]) if merchant.get('conversation_history') else []}",
    ]
    if customer:
        user_parts.append(
            f"CUSTOMER id={customer.get('customer_id')} name={customer.get('identity',{}).get('name')} "
            f"state={customer.get('state')} language={customer.get('identity',{}).get('language_pref')} "
            f"relationship={customer.get('relationship',{})} preferences={customer.get('preferences',{})}"
        )

    prompt = system + "\n\n" + "\n".join(user_parts)
    resp = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0, response_mime_type="application/json"),
    )
    result = json.loads(resp.text)
    return {
        "body": result.get("body", ""),
        "cta": result.get("cta", "open_ended"),
        "send_as": send_as,
        "rationale": result.get("rationale", ""),
    }


def _reply_compose(conv_history: list, merchant: dict, category: dict, incoming: str) -> dict:
    """Compose a reply given conversation history + incoming message."""
    # Auto-reply detection: same message 2+ times in a row from merchant
    merchant_msgs = [t["msg"] for t in conv_history if t["from"] == "merchant"]
    if len(merchant_msgs) >= 2 and len(set(merchant_msgs[-2:])) == 1:
        return {"action": "end", "rationale": "Auto-reply detected (repeated verbatim message); gracefully exiting."}

    # Exit signals
    exit_phrases = ["not interested", "stop", "unsubscribe", "nahi chahiye", "band karo", "no thanks"]
    if any(p in incoming.lower() for p in exit_phrases):
        return {"action": "end", "rationale": "Merchant signalled not interested; graceful exit."}

    # Intent-action signals — switch to action mode immediately
    action_phrases = ["yes", "go ahead", "let's do it", "kar do", "haan", "ok do it", "send me", "please do"]
    is_action = any(p in incoming.lower() for p in action_phrases)

    lang = merchant.get("identity", {}).get("languages", ["en"])
    use_hindi = "hi" in lang

    history_text = "\n".join(f"{t['from'].upper()}: {t['msg']}" for t in conv_history[-6:])

    system = (
        "You are Vera, magicpin's merchant AI assistant continuing a WhatsApp conversation. "
        "Reply concisely. If merchant said YES/go-ahead, immediately deliver the promised value — do NOT ask another qualifying question. "
        "If merchant asked a question, answer it directly. "
        "Use Hindi-English mix if appropriate. No preamble. "
        "Return JSON: {\"action\": \"send|wait|end\", \"body\": \"...\", \"cta\": \"open_ended|yes_stop|none\", \"wait_seconds\": 0, \"rationale\": \"...\"}"
    )
    user = (
        f"CONVERSATION SO FAR:\n{history_text}\n\n"
        f"MERCHANT JUST SAID: {incoming}\n"
        f"IS_ACTION_INTENT: {is_action}\n"
        f"MERCHANT: {merchant.get('identity',{}).get('name')} | signals={merchant.get('signals',[])} | offers={merchant.get('offers',[])}\n"
        f"CATEGORY voice_tone={category.get('voice',{}).get('tone','') if category else ''}"
    )

    prompt = system + "\n\n" + user
    resp = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0, response_mime_type="application/json"),
    )
    result = json.loads(resp.text)
    action = result.get("action", "send")
    out = {"action": action, "rationale": result.get("rationale", "")}
    if action == "send":
        out["body"] = result.get("body", "")
        out["cta"] = result.get("cta", "open_ended")
    elif action == "wait":
        out["wait_seconds"] = result.get("wait_seconds", 1800)
    return out


# ── Endpoint models ───────────────────────────────────────────────────────────

class CtxBody(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: dict[str, Any]
    delivered_at: str

class TickBody(BaseModel):
    now: str
    available_triggers: list[str] = []

class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str
    message: str
    received_at: str
    turn_number: int


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/v1/healthz")
async def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for (scope, _) in contexts:
        if scope in counts:
            counts[scope] += 1
    return {"status": "ok", "uptime_seconds": int(time.time() - START), "contexts_loaded": counts}


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": "Vera Bot",
        "team_members": ["Jagadeesh"],
        "model": "gemini-2.0-flash",
        "approach": "4-context LLM composer with auto-reply detection and intent routing",
        "contact_email": "participant@example.com",
        "version": "1.0.0",
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/v1/context")
async def push_context(body: CtxBody):
    if body.scope not in ("category", "merchant", "customer", "trigger"):
        return {"accepted": False, "reason": "invalid_scope", "details": f"Unknown scope: {body.scope}"}
    key = (body.scope, body.context_id)
    cur = contexts.get(key)
    if cur and cur["version"] >= body.version:
        return {"accepted": False, "reason": "stale_version", "current_version": cur["version"]}
    contexts[key] = {"version": body.version, "payload": body.payload}
    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/v1/debug")
async def debug():
    return {k: v["version"] for k, v in contexts.items()}


@app.post("/v1/tick")
async def tick(body: TickBody):
    actions = []
    for trg_id in body.available_triggers:
        trg = _get("trigger", trg_id)
        if not trg:
            continue

        # Skip expired triggers
        expires = trg.get("expires_at", "")
        if expires and expires < body.now:
            continue

        # Dedup by suppression key
        sup_key = trg.get("suppression_key", "")
        if sup_key and sup_key in fired_suppressions:
            continue

        merchant_id = trg.get("merchant_id") or trg.get("payload", {}).get("merchant_id")
        customer_id = trg.get("customer_id") or trg.get("payload", {}).get("customer_id")
        merchant = _get("merchant", merchant_id) if merchant_id else None
        if not merchant:
            continue

        category_slug = merchant.get("category_slug", "")
        category = _get("category", category_slug)
        if not category:
            continue

        customer = _get("customer", customer_id) if customer_id else None

        try:
            composed = _compose(category, merchant, trg, customer)
        except Exception:
            continue

        if not composed.get("body"):
            continue

        conv_id = f"conv_{merchant_id}_{trg_id}"
        conversations.setdefault(conv_id, []).append({"from": "vera", "msg": composed["body"]})
        if sup_key:
            fired_suppressions.add(sup_key)

        actions.append({
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "send_as": composed["send_as"],
            "trigger_id": trg_id,
            "template_name": f"vera_{trg.get('kind', trg.get('payload',{}).get('kind','generic'))}_v1",
            "template_params": [merchant.get("identity", {}).get("name", ""), trg.get("kind", ""), ""],
            "body": composed["body"],
            "cta": composed["cta"],
            "suppression_key": sup_key,
            "rationale": composed["rationale"],
        })

        if len(actions) >= 20:
            break

    return {"actions": actions}


@app.post("/v1/reply")
async def reply(body: ReplyBody):
    conv = conversations.setdefault(body.conversation_id, [])
    conv.append({"from": body.from_role, "msg": body.message})

    merchant_id = body.merchant_id
    merchant = _get("merchant", merchant_id) if merchant_id else None
    category = _get("category", merchant.get("category_slug", "")) if merchant else None

    try:
        result = _reply_compose(conv, merchant or {}, category or {}, body.message)
    except Exception as e:
        result = {"action": "send", "body": "Got it — let me follow up shortly.", "cta": "none", "rationale": str(e)}

    if result.get("action") == "send" and result.get("body"):
        conv.append({"from": "vera", "msg": result["body"]})

    return result
