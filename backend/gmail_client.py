import base64
import re
from dataclasses import dataclass
from typing import Optional
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials


@dataclass
class Email:
    id: str
    thread_id: str
    subject: str
    sender: str
    snippet: str
    date: str
    labels: list[str]
    unsubscribe_link: Optional[str] = None


def build_gmail_service(creds: Credentials):
    return build("gmail", "v1", credentials=creds)


def fetch_emails(service, max_results: int = 50, query: str = "") -> list[Email]:
    """Fetch emails from Gmail inbox."""
    result = (
        service.users()
        .messages()
        .list(userId="me", maxResults=max_results, q=query or "in:inbox")
        .execute()
    )

    messages = result.get("messages", [])
    emails = []

    for msg_ref in messages:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=msg_ref["id"], format="metadata",
                 metadataHeaders=["Subject", "From", "Date", "List-Unsubscribe"])
            .execute()
        )
        emails.append(_parse_message(msg))

    return emails


def _parse_message(msg: dict) -> Email:
    headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
    unsubscribe = headers.get("List-Unsubscribe", "")
    # Extract URL from <https://...> format
    url_match = re.search(r"<(https?://[^>]+)>", unsubscribe)

    return Email(
        id=msg["id"],
        thread_id=msg["threadId"],
        subject=headers.get("Subject", "(no subject)"),
        sender=headers.get("From", ""),
        snippet=msg.get("snippet", ""),
        date=headers.get("Date", ""),
        labels=msg.get("labelIds", []),
        unsubscribe_link=url_match.group(1) if url_match else None,
    )


def archive_email(service, email_id: str) -> None:
    """Remove from inbox (archive) by removing INBOX label."""
    service.users().messages().modify(
        userId="me",
        id=email_id,
        body={"removeLabelIds": ["INBOX"]},
    ).execute()


def trash_email(service, email_id: str) -> None:
    """Move email to trash."""
    service.users().messages().trash(userId="me", id=email_id).execute()


def label_email(service, email_id: str, label_name: str) -> None:
    """Apply a label to an email, creating it first if needed."""
    label_id = _get_or_create_label(service, label_name)
    service.users().messages().modify(
        userId="me",
        id=email_id,
        body={"addLabelIds": [label_id]},
    ).execute()


def _get_or_create_label(service, name: str) -> str:
    labels = service.users().labels().list(userId="me").execute().get("labels", [])
    for label in labels:
        if label["name"].lower() == name.lower():
            return label["id"]

    # Create new label
    created = service.users().labels().create(
        userId="me", body={"name": name}
    ).execute()
    return created["id"]
