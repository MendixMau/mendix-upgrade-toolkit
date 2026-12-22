"""signer.py: who counts as a person in a recorded answer. One rule for every reader of an answer (targetpick.py; decisions.py
has the same two patterns since PR #377 and can import them from here). AGENTISH is the cockpit's own rule (PR #332)."""
import re

AGENTISH = re.compile(r"^(?:agent|toolkit|claude|ai)\b", re.I)
NOBODY = re.compile(r"^(?:-|(?:the |an )?(?:agent|toolkit)|unattended|assumed|auto|nobody|unknown)\b|\b(?:unattended|assumed)\b|^-?$", re.I)


def is_person(by, source):
    """False for an agent, the toolkit, an unattended or assumed answer, an empty name, or an answer from no chat or page."""
    by = " ".join(str(by or "").split())
    return not (AGENTISH.match(by) or NOBODY.search(by)) and str(source or "") in ("chat", "page")
