import json
import anthropic
from dataclasses import dataclass
from typing import Optional
from gmail_client import Email


@dataclass
class EmailAction:
    email_id: str
    action: str           # "archive", "trash", "label", "keep", "unsubscribe"
    label: Optional[str]  # only set when action == "label"
    reason: str
    confidence: str       # "high", "medium", "low"


client = anthropic.Anthropic()


def analyze_emails(emails: list[Email]) -> list[EmailAction]:
    """Send emails to Claude for analysis and get recommended cleanup actions."""

    email_summaries = [
        {
            "id": e.id,
            "subject": e.subject,
            "sender": e.sender,
            "snippet": e.snippet,
            "date": e.date,
            "has_unsubscribe": e.unsubscribe_link is not None,
        }
        for e in emails
    ]

    prompt = f"""You are a Gmail inbox cleaner. Analyze the following emails and recommend cleanup actions.

For each email, recommend ONE of these actions:
- "trash": Delete permanently (spam, phishing, expired promotions)
- "archive": Move out of inbox but keep (receipts, read newsletters, resolved threads)
- "unsubscribe": Archive AND the user should unsubscribe (unwanted mailing lists, marketing)
- "label": Apply a label to organize (e.g., "Finance", "Travel", "Work")
- "keep": Leave in inbox (important, recent, needs a reply)

Emails to analyze:
{json.dumps(email_summaries, indent=2)}

Respond with a JSON array. Each item must have:
- "email_id": the email id
- "action": one of trash/archive/unsubscribe/label/keep
- "label": label name (only when action is "label", otherwise null)
- "reason": one-sentence explanation
- "confidence": "high", "medium", or "low"

Return ONLY the JSON array, no other text."""

    stream = client.messages.stream(
        model="claude-opus-4-6",
        max_tokens=4096,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    )

    with stream as s:
        response = s.get_final_message()

    # Extract the text content (skip thinking blocks)
    text = next(
        (block.text for block in response.content if block.type == "text"),
        ""
    )

    actions_data = json.loads(text)
    return [
        EmailAction(
            email_id=item["email_id"],
            action=item["action"],
            label=item.get("label"),
            reason=item["reason"],
            confidence=item["confidence"],
        )
        for item in actions_data
    ]
