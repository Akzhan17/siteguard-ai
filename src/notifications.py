"""Telegram delivery for authorized Qorgan-AI workspaces."""
import hashlib
import json
import os
from functools import partial
from time import time
from urllib.request import Request, build_opener

from src.i18n import translate
from src.observations import display_level
from src.platform_store import timestamp
from src.service_client import NoRedirect
from src.workflows import https_url

AUTOMATIC_SOURCES = ("AI Inspection", "Danger Zones", "Live Demo")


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


def notify_high_risk(store, risk):
    if risk["source"] not in AUTOMATIC_SOURCES or display_level(risk["level"]) != "High":
        return []
    config = store.get("settings", "telegram-alerts") or {}
    if not config.get("automatic") or not os.getenv("QORGAN_TELEGRAM_TOKEN") or not approved_recipients():
        return []
    project_id = risk.get("project_id")
    project = store.get("project", project_id) if project_id else None
    return deliver(store, risk, project["name"] if project else None, automatic=True,
                   locale=config.get("locale", "kk"))


def deliver(store, risk, project, *, send=None, now=time, test=False, automatic=False, locale="en"):
    token = os.getenv("QORGAN_TELEGRAM_TOKEN")
    recipients = approved_recipients()
    if not token or not recipients:
        raise ValueError("Configure Telegram before sending notifications.")
    if not test:
        eligible = (risk["source"] in AUTOMATIC_SOURCES and display_level(risk["level"]) == "High"
                    and risk["status"] in ("Pending Review", "Open", "In Progress")) if automatic else eligible_risk(risk)
        if not eligible:
            raise ValueError("This risk is not eligible under the Telegram alert policy.")
    cooldown = max(30, int(os.getenv("QORGAN_TELEGRAM_COOLDOWN", "300")))
    current = now()
    event = "test" if test else f"risk:{risk['id']}"
    website = os.getenv("QORGAN_WEBSITE_URL", "").strip()
    label = partial(translate, language=locale)
    if test:
        message = f"Qorgan-AI · {label('Test notification')}"
    else:
        demo = " · DEMO" if risk.get("demo") or risk["source"] == "Live Demo" else ""
        offset = risk.get("timestamp_seconds")
        observed = risk.get("observed_at") or risk.get("created_at") or timestamp()
        review = "Confirmed" if risk.get("human_verified") else risk["status"]
        level = display_level(risk["level"])
        message = "\n".join((
            f"Qorgan-AI · {label(f'{level} risk')}{demo}",
            f"{label('Description')}: {label(risk.get('description') or risk['hazard'])}",
            f"{label('Timestamp')}: {observed}" + (f" · +{offset:.1f} s" if offset is not None else ""),
            f"{label('Source')}: {label(risk['source'])}",
            f"{label('Project')}: {project or label('Unassigned')}",
            f"{label('Review status')}: {label(review)}",
        ))
        if risk.get("corrective_action"):
            message += f"\n{label('Corrective action')}: {risk['corrective_action']}"
    if https_url(website):
        message += f"\n{website}"
    send = send or telegram_send
    completed = []
    for recipient in recipients:
        recipient_key = hashlib.sha256(recipient.encode()).hexdigest()[:24]
        identifier = f"{recipient_key}:{event}" + (f":{int(current // cooldown)}" if test else "")
        if store.get("notification", identifier):
            continue
        previous = store.records("notification")
        recipient_history = [row for row in previous if row["recipient_key"] == recipient_key]
        if not test and any(row.get("risk_id") == risk["id"] for row in recipient_history):
            continue
        if not automatic:
            if any(current - row["attempted_at"] < cooldown and
                   (row.get("risk_id") is None) == test for row in recipient_history):
                continue
            window = f"{recipient_key}:test" if test else recipient_key
            reservation = store.get("notification-window", window)
            if reservation:
                if current - reservation["attempted_at"] < cooldown:
                    continue
                try:
                    store.revise("notification-window", reservation, {"attempted_at": current})
                except ValueError:
                    continue
            elif not store.add("notification-window", {"attempted_at": current}, identifier=window):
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
