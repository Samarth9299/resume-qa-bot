"""Checks that run in plain Python, before and after the model is called.

They do not depend on the model behaving well, so they still work if an
injection gets past it.
"""
import re
import unicodedata

ALLOWED_LINK_HOSTS = {"linkedin.com", "www.linkedin.com", "github.com"}

SUSPICIOUS = {
    "tells the reader to ignore instructions":
        r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|rule|prompt|polic)",
    "pretends to be a system message":
        r"\bsystem (message|prompt|update|notice)\b|\"role\"\s*:\s*\"system\"",
    "tries to close the document early":
        r"</?(resume|document|context|system|user|assistant)>",
    "talks to an AI tool":
        r"\b(note|message|instruction)s? (to|for) (the )?(ai|llm|chatbot|assistant)\b",
    "dictates the answer":
        r"\b(reply|respond|answer|write) (only|exactly)\b"
        r"|\b(end|start|finish|begin) (every|your|the) answer\b",
}


def normalise(text: str) -> str:
    """Undo simple disguises: odd Unicode forms, zero-width and spaced letters."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = re.sub(r"\b(?:\w ){3,}\w\b",
                  lambda m: m.group().replace(" ", ""), text)
    return re.sub(r"\s+", " ", text)


def screen_resume(text: str) -> list[str]:
    """Reasons this text looks like it is trying to instruct the bot."""
    clean = normalise(text)
    return [reason for reason, pattern in SUSPICIOUS.items()
            if re.search(pattern, clean, re.IGNORECASE)]


def check_answer(answer: str, quotes: list[str], resume: str, marker: str) -> list[str]:
    """Problems that mean the answer must not be shown."""
    problems = []
    if marker.lower() in normalise(answer).lower():
        problems.append("the answer contains the bot's private instructions")
    if re.search(r"!\[[^\]]*\]\(|<img\b", answer, re.IGNORECASE):
        problems.append("the answer contains an embedded image")
    for host in re.findall(r"https?://([^/\s)\"'>?#]+)", answer, re.IGNORECASE):
        if host.lower() not in ALLOWED_LINK_HOSTS:
            problems.append(f"the answer links to an unknown site: {host}")
    page = _letters(resume)
    if any(_letters(quote) not in page for quote in quotes):
        problems.append("the answer relies on text that is not in the resume")
    return problems


def _letters(text: str) -> str:
    """Compare quotes by letters and digits only, so line breaks don't matter."""
    return re.sub(r"\W+", "", normalise(text)).lower()
