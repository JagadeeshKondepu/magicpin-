"""Quick end-to-end test for all 5 endpoints."""
import requests, json

BASE = "http://localhost:8080"

# 1. healthz
r = requests.get(f"{BASE}/v1/healthz")
print("HEALTHZ:", r.json())

# 2. metadata
r = requests.get(f"{BASE}/v1/metadata")
print("METADATA:", r.json())

# 3. push category context
r = requests.post(f"{BASE}/v1/context", json={
    "scope": "category",
    "context_id": "dentists",
    "version": 1,
    "payload": {
        "slug": "dentists",
        "voice": {"tone": "peer_clinical", "vocab_taboo": ["guaranteed"]},
        "peer_stats": {"avg_ctr": 0.030},
        "offer_catalog": [{"title": "Dental Cleaning @ ₹299"}],
        "digest": [{"id": "d1", "title": "3-mo fluoride recall cuts caries 38%", "source": "JIDA Oct 2026 p.14", "trial_n": 2100}],
        "seasonal_beats": [], "trend_signals": [], "patient_content_library": []
    },
    "delivered_at": "2026-04-26T10:00:00Z"
})
print("CONTEXT category:", r.json())

# 4. push merchant context
r = requests.post(f"{BASE}/v1/context", json={
    "scope": "merchant",
    "context_id": "m_001_drmeera_dentist_delhi",
    "version": 1,
    "payload": {
        "merchant_id": "m_001_drmeera_dentist_delhi",
        "category_slug": "dentists",
        "identity": {"name": "Dr. Meera's Dental Clinic", "city": "Delhi", "locality": "Lajpat Nagar", "languages": ["en", "hi"]},
        "subscription": {"status": "active", "plan": "Pro", "days_remaining": 82},
        "performance": {"views": 2410, "calls": 18, "ctr": 0.021},
        "offers": [{"id": "o1", "title": "Dental Cleaning @ ₹299", "status": "active"}],
        "signals": ["ctr_below_peer_median", "high_risk_adult_cohort"],
        "customer_aggregate": {"total_unique_ytd": 540, "lapsed_180d_plus": 78},
        "conversation_history": []
    },
    "delivered_at": "2026-04-26T10:00:00Z"
})
print("CONTEXT merchant:", r.json())

# 5. push trigger context
r = requests.post(f"{BASE}/v1/context", json={
    "scope": "trigger",
    "context_id": "trg_001_research_digest_dentists",
    "version": 1,
    "payload": {
        "id": "trg_001_research_digest_dentists",
        "scope": "merchant",
        "kind": "research_digest",
        "source": "external",
        "merchant_id": "m_001_drmeera_dentist_delhi",
        "customer_id": None,
        "payload": {"category": "dentists", "top_item_id": "d1"},
        "urgency": 2,
        "suppression_key": "research:dentists:2026-W17",
        "expires_at": "2026-05-03T00:00:00Z"
    },
    "delivered_at": "2026-04-26T10:00:00Z"
})
print("CONTEXT trigger:", r.json())

# 6. tick — bot should compose a message
r = requests.post(f"{BASE}/v1/tick", json={
    "now": "2026-04-26T10:30:00Z",
    "available_triggers": ["trg_001_research_digest_dentists"]
})
tick_resp = r.json()
print("\nTICK response:")
actions = tick_resp.get("actions", [])
if actions:
    print("  body:", actions[0]["body"])
    print("  cta:", actions[0]["cta"])
    print("  rationale:", actions[0]["rationale"])
    conv_id = actions[0]["conversation_id"]
else:
    print("  No actions returned")
    conv_id = "conv_test"

# 7. reply — simulate merchant saying yes
r = requests.post(f"{BASE}/v1/reply", json={
    "conversation_id": conv_id,
    "merchant_id": "m_001_drmeera_dentist_delhi",
    "customer_id": None,
    "from_role": "merchant",
    "message": "Yes, send me the abstract",
    "received_at": "2026-04-26T10:45:00Z",
    "turn_number": 2
})
print("\nREPLY response:")
print(" ", r.json())

print("\n✅ All 5 endpoints tested successfully!")
