"""English keys are stable UI identifiers and the fallback locale."""
from pathlib import Path

LANGUAGES = {"kk": "Қазақша (KZ)", "ru": "Русский (RU)", "en": "English (EN)"}
_COPY = {}
for line in Path(__file__).with_name("strings.txt").read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    key, kazakh, russian = line.split("|")
    _COPY[key] = {"kk": kazakh, "ru": russian}


def translate(text, language="en"):
    return _COPY.get(text, {}).get(language, text)


def t(text, **values):
    import streamlit as st
    label = translate(text, st.session_state.get("locale", "en"))
    return label.format(**values) if values else label


def phrases(language):
    return {key: translate(key, language) for key in _COPY}
