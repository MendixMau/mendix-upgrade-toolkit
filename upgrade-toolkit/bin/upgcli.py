#!/usr/bin/env python3
"""upgcli.py: which command line tool does the model work of this run, read in ONE place.

  upgcli.py            print mxcli or ham

UPG_CLI=mxcli (the default, also when unset or empty) or UPG_CLI=ham (the Mendix CLI, the `mendix` command; bin/ham.sh).
Any other value is an error, never the default: a typo must not run the tool the person did not ask for. A step that has no
ham version yet says so by name and stops; it never uses mxcli instead.
Python tools use market(mxcli): the command prefix for `versions <id>` and `download <id> --version V -o FILE`.
search_hint(name): the same search in the words a person is told; with ham no text sends them to mxcli.
Exit: 0, 2 = unknown value.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
KNOWN = ("mxcli", "ham")


def cli():
    v = os.environ.get("UPG_CLI") or "mxcli"
    if v not in KNOWN:
        print(f"upgcli: UPG_CLI={v}: unknown, use {' or '.join(KNOWN)}", file=sys.stderr); sys.exit(2)
    return v


def market(mxcli):
    """Command prefix for the Marketplace calls; mxcli is the prefix (a list) the caller uses for mxcli."""
    return [sys.executable, os.path.join(HERE, "marketplace.py")] if cli() == "ham" else list(mxcli) + ["marketplace"]


def search_hint(name):
    """How to look a module up in the Marketplace, for a text somebody reads."""
    return f"bin/marketplace.py search {name}" if cli() == "ham" else f"mxcli marketplace search {name}"


if __name__ == "__main__":
    print(cli())
