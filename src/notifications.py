"""Operator-triggered Telegram delivery for reviewed risks."""
import hashlib
import json
import os
from time import time
from urllib.request import Request, build_opener
from src.observations import display_level
from src.service_client import NoRedirect
from src.workflows import https_url

from src.platform_store import timestamp


def telegram_send(token, recipient, message):
    request = Request(f"https://api.telegram.org/bot{token}/sendMessage",
                      data=json.dumps({"chat_id": recipient, "text": message}).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        return json.load(response).get("ok") is True


def telegram_ready(token):
    if not token:
        return False
    request = Request(f"https://api.telegram.org/bot{token}/getMe")
    with build_opener(NoRedirect()).open(request, timeout=10) as response:
        return json.load(response).get("ok") is True


def approved_recipients():
    return list(dict.fromkeys(part.strip() for part in os.getenv("QORGAN_TELEGRAM_CHAT_IDS", "").split(",")
                              if part.strip()))


def eligible_risk(risk):
    levels = ("High", "Medium") if os.getenv("QORGAN_TELEGRAM_MEDIUM") == "1" else ("High",)
    return (risk["status"] in ("Open", "In Progress") and risk["human_verified"]
            and display_level(risk["level"]) in levels)


def deliver(store, risk, project, *, send=telegram_send, now=time, test=False):
    token = os.getenv("QORGAN_TELEGRAM_TOKEN")
    recipients = approved_recipients()
    if not token or not recipients:
        raise ValueError("Configure Telegram before sending notifications.")
    if not test and not eligible_risk(risk):
        raise ValueError("Only reviewed risks eligible under the alert policy can be sent.")
    cooldown = max(30, int(os.getenv("QORGAN_TELEGRAM_COOLDOWN", "300")))
    current = now()
    content = json.dumps([project, risk.get("hazard"), risk.get("level"), risk.get("corrective_action")], ensure_ascii=False)
    event = "test" if test else f"{risk['id']}:{hashlib.sha256(content.encode()).hexdigest()[:24]}"
    website = os.getenv("QORGAN_WEBSITE_URL", "").strip()
    if not test and not https_url(website):
        raise ValueError("Configure the public Qorgan-AI HTTPS URL before sending alerts.")
    demo = " · Prerecorded Live Demo" if risk.get("demo") else ""
    offset = risk.get("timestamp_seconds")
    message = ("Qorgan-AI · Test notification" if test else
               f"Qorgan-AI · {display_level(risk['level'])} risk{demo}\n"
               f"{risk['hazard']} · {risk.get('description', risk['hazard'])}\n"
               f"Source: {risk['source']}\nProject: {project or 'Unassigned'}\n"
               f"Observed: {risk.get('observed_at') or risk.get('created_at') or timestamp()}"
               + (f" · {offset:.1f} s into the video" if offset is not None else "")
               + f"\nReview: Confirmed · {risk['status']}\n{risk['corrective_action']}\n{website}")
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
