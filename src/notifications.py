"""Operator-triggered Telegram delivery for reviewed risks."""
import hashlib
import json
import os
from time import time
from urllib.request import Request, build_opener
from src.service_client import NoRedirect

from src.platform_store import timestamp


def telegram_send(token, recipient, message):
    request = Request(f"https://api.telegram.org/bot{token}/sendMessage",
                      data=json.dumps({"chat_id": recipient, "text": message}).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        return json.load(response).get("ok") is True


def deliver(store, risk, project, *, send=telegram_send, now=time, test=False):
    token = os.getenv("QORGAN_TELEGRAM_TOKEN")
    recipients = list(dict.fromkeys(part.strip() for part in os.getenv("QORGAN_TELEGRAM_CHAT_IDS", "").split(",")
                                   if part.strip()))
    if not token or not recipients:
        raise ValueError("Configure Telegram before sending notifications.")
    include_high = os.getenv("QORGAN_TELEGRAM_HIGH") == "1"
    if not test and (risk["status"] not in ("Open", "In Progress") or not risk["human_verified"]
                     or risk["level"] not in (("Critical", "High") if include_high else ("Critical",))):
        raise ValueError("Only reviewed risks eligible under the alert policy can be sent.")
    cooldown = max(30, int(os.getenv("QORGAN_TELEGRAM_COOLDOWN", "300")))
    current = now()
    content = json.dumps([project, risk.get("hazard"), risk.get("level"), risk.get("corrective_action")], ensure_ascii=False)
    event = "test" if test else f"{risk['id']}:{hashlib.sha256(content.encode()).hexdigest()[:24]}"
    message = ("Qorgan-AI · Test notification" if test else
               f"Qorgan-AI · Construction safety alert\n{project or 'Unassigned'}\n"
               f"{risk['hazard']} · {risk['level']}\n{timestamp()}\n"
               f"Risk ID {risk['id']}\n{risk['corrective_action']}")
    completed = []
    for recipient in recipients:
        recipient_key = hashlib.sha256(recipient.encode()).hexdigest()[:24]
        identifier = f"{recipient_key}:{event}" + (f":{int(current // cooldown)}" if test else "")
        if store.get("notification", identifier):
            continue
        previous = store.records("notification")
        if any(row["recipient_key"] == recipient_key and current - row["attempted_at"] < cooldown for row in previous):
            continue
        reservation = store.get("notification-window", recipient_key)
        if reservation:
            if current - reservation["attempted_at"] < cooldown:
                continue
            try:
                store.revise("notification-window", reservation, {"attempted_at": current})
            except ValueError:
                continue
        elif not store.add("notification-window", {"attempted_at": current}, identifier=recipient_key):
            continue
        payload = dict(recipient_key=recipient_key, risk_id=None if test else risk["id"], event=event,
                       status="Sending", channel="Telegram", attempted_at=current, sent_at=None)
        record = store.add("notification", payload, identifier=identifier)
        if not record:
            continue
        try:
            sent = send(token, recipient, message)
        except (OSError, ValueError):
            sent = False
        completed.append(store.revise("notification", record, {"status": "Sent" if sent else "Failed",
                                                               "sent_at": timestamp() if sent else None}))
    return completed
