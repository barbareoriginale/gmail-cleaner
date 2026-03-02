import os
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse, HTMLResponse
from pydantic import BaseModel
from dotenv import load_dotenv

from auth import get_credentials, create_oauth_flow, complete_oauth_flow
from gmail_client import (
    build_gmail_service,
    fetch_emails,
    archive_email,
    trash_email,
    label_email,
    Email,
)
from ai_cleaner import analyze_emails, EmailAction

load_dotenv()

app = FastAPI(title="Gmail Cleaner", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory OAuth state storage (use Redis/DB in production)
_oauth_states: dict[str, object] = {}

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")


# ─── Auth ────────────────────────────────────────────────────────────────────

@app.get("/auth/login")
def login():
    """Kick off Google OAuth flow."""
    flow = create_oauth_flow(redirect_uri=f"{BASE_URL}/auth/callback")
    auth_url, state = flow.authorization_url(
        access_type="offline", include_granted_scopes="true", prompt="consent"
    )
    _oauth_states[state] = flow
    return RedirectResponse(auth_url)


@app.get("/auth/callback")
def oauth_callback(code: str = Query(...), state: str = Query(...)):
    """Handle Google OAuth callback."""
    flow = _oauth_states.pop(state, None)
    if not flow:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    complete_oauth_flow(flow, code)
    return RedirectResponse("/")


@app.get("/auth/status")
def auth_status():
    creds = get_credentials()
    return {"authenticated": creds is not None}


# ─── Emails ──────────────────────────────────────────────────────────────────

@app.get("/emails", response_model=list[dict])
def list_emails(max_results: int = 50, query: str = ""):
    creds = get_credentials()
    if not creds:
        raise HTTPException(status_code=401, detail="Not authenticated")

    service = build_gmail_service(creds)
    emails = fetch_emails(service, max_results=max_results, query=query)
    return [
        {
            "id": e.id,
            "subject": e.subject,
            "sender": e.sender,
            "snippet": e.snippet,
            "date": e.date,
            "labels": e.labels,
            "has_unsubscribe": e.unsubscribe_link is not None,
        }
        for e in emails
    ]


@app.post("/emails/analyze", response_model=list[dict])
def analyze(max_results: int = 50, query: str = ""):
    """Fetch emails and run Claude analysis on them."""
    creds = get_credentials()
    if not creds:
        raise HTTPException(status_code=401, detail="Not authenticated")

    service = build_gmail_service(creds)
    emails = fetch_emails(service, max_results=max_results, query=query)

    if not emails:
        return []

    actions = analyze_emails(emails)

    # Build a lookup for unsubscribe links
    email_map = {e.id: e for e in emails}

    return [
        {
            "email_id": a.email_id,
            "subject": email_map[a.email_id].subject if a.email_id in email_map else "",
            "sender": email_map[a.email_id].sender if a.email_id in email_map else "",
            "action": a.action,
            "label": a.label,
            "reason": a.reason,
            "confidence": a.confidence,
            "unsubscribe_link": email_map[a.email_id].unsubscribe_link if a.email_id in email_map else None,
        }
        for a in actions
    ]


class ApplyActionsRequest(BaseModel):
    actions: list[dict]  # list of {email_id, action, label}


@app.post("/emails/apply")
def apply_actions(request: ApplyActionsRequest):
    """Apply the approved cleanup actions to Gmail."""
    creds = get_credentials()
    if not creds:
        raise HTTPException(status_code=401, detail="Not authenticated")

    service = build_gmail_service(creds)
    results = []

    for item in request.actions:
        email_id = item["email_id"]
        action = item["action"]
        try:
            if action == "trash":
                trash_email(service, email_id)
            elif action in ("archive", "unsubscribe"):
                archive_email(service, email_id)
            elif action == "label" and item.get("label"):
                label_email(service, email_id, item["label"])
                archive_email(service, email_id)
            results.append({"email_id": email_id, "status": "done"})
        except Exception as e:
            results.append({"email_id": email_id, "status": "error", "error": str(e)})

    return {"results": results}


# ─── Static frontend ─────────────────────────────────────────────────────────

frontend_path = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.isdir(frontend_path):
    app.mount("/", StaticFiles(directory=frontend_path, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
