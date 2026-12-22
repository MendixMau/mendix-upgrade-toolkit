"""signer.py: who counts as a person in a recorded answer. The one rule for every reader and writer of an answer: import it, do not copy it.

is_person(by, source): may this answer count as a person's? is_name(by): the name part alone. HOWTO: what to tell the one refused.

A name is split into words (case, spaces, punctuation, CamelCase and trailing digits do not matter). It is refused when
  - one word anywhere is a MARKER ("Mendix agent", "agent (auto)", "github-actions[bot]"), or
  - every word is in NO_NAME ("Claude", "Claude Code", "AI", "CI", "root"). One other word makes it a name: "Claude Monet", "Ai Weiwei".
In doubt it refuses: a person called Jan Bot or only Claude is told how to sign, an agent's answer is never taken for a person's.
controls/fixtures/signer-names.tsv holds both lists."""
import re
import unicodedata

MARKER = re.compile(r"(?:sub)?agents?|assistants?|(?:chat)?bots?|unattended|assum(?:ed|ption)|orchestrators?|coordinators?|toolkit|automat(?:ed|ion|ic)"
                    r"|interview|mode|copilot|codex|(?:chat)?gpt\w*|llm|placeholder")
NO_NAME = set("the claude ai a i auto code desktop pro opus sonnet haiku fable anthropic openai gemini cursor model "
              "ci cd root admin administrator system user runner ubuntu service server script pipeline workflow job build github gitlab actions "
              "lead main helper worker reviewer builder tool task process autopilot autonomous headless scheduled scheduler cron batch daemon robot "
              "noreply reply default recommended by yes me self person test example first last sh py "
              "mendix upgrade cockpit cloud session run nobody none no one unknown anonymous someone somebody na n null nil tbd todo your name".split())
HOWTO = ("type your name, the person who answered (first and last name). An agent, a tool or an unattended run cannot give this answer; "
         "if your own name is refused, sign with another part of it")


def is_name(by):
    """True when `by` can be a person's name."""
    by = "".join(c for c in unicodedata.normalize("NFKC", str(by or "")) if unicodedata.category(c) != "Cf")
    if "<" in by or ">" in by:   # "<name>": a printed command pasted as it is
        return False
    by = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", by)
    words = [w.rstrip("0123456789") for w in re.split(r"[\W_]+", by.casefold())]
    words = [w for w in words if w]
    return not any(MARKER.fullmatch(w) for w in words) and any(w not in NO_NAME for w in words)


def is_person(by, source):
    """True when a person gave the answer: a name, through the chat or the page."""
    return is_name(by) and str(source or "") in ("chat", "page")
