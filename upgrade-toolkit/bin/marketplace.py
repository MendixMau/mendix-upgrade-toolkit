#!/usr/bin/env python3
"""marketplace.py: find and download Mendix Marketplace packages over HTTP, no mxcli and no Mendix CLI needed.

  marketplace.py versions <content id>                                  every version, newest first
  marketplace.py download <content id> --version V [-o FILE]            one package, any published version
  marketplace.py search <text> [--type Module]                          names that contain the text (not case sensitive)

versions prints the table modplan.py and widgetfix.py read: VERSION, MIN MENDIX, PUBLISHED, NAME. No rows (exit 0) = the
Marketplace lists none for this id: delisted, private or unknown.
download writes <cache>/<content id>-<version>.mpk (the name localedits.py uses; cache = UPG_CACHE, default
~/.cache/upgrade-toolkit/mpk) and leaves a file that is already there alone. The file appears under its name only when it
is complete and every part of the zip reads back.
search reads the whole catalog (about 110 pages, 10 to 15 seconds): the API's own name filter finds exact names only.

The key is MENDIX_PAT. It goes to marketplace-api.mendix.com over https and to no other host: a download redirects to a
storage host, and that request carries no key. Neither the key nor the redirect address (it is signed) is ever printed.
Exit: 0, 1 = no such version or name, 2 = usage, no key or the key is refused, a folder that cannot be written, 3 = network or server error.
"""
import argparse, http.client, json, os, re, sys, tempfile, urllib.error, urllib.parse, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor

HOST = "marketplace-api.mendix.com"
API = f"https://{HOST}/v1/"
PAGE = 20  # the API gives at most 20 rows a page, whatever limit asks
CACHE = os.environ.get("UPG_CACHE") or os.path.expanduser("~/.cache/upgrade-toolkit/mpk")


class Stop(Exception):
    def __init__(self, code, text):
        super().__init__(text); self.code = code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def get(url, what):
    """An open response. Redirects are followed by hand, https only; the key goes to HOST only."""
    key = os.environ.get("MENDIX_PAT", "").strip()
    if not key:
        raise Stop(2, "no MENDIX_PAT: set it to a Mendix personal access token with the Marketplace scope")
    if not key.isascii() or not key.isprintable() or " " in key:
        raise Stop(2, "MENDIX_PAT holds a character no token has (not shown): set it again")
    for _ in range(5):
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https":
            raise Stop(3, f"{what}: the server points to an address that is not https: refused")
        req = urllib.request.Request(url, headers={"User-Agent": "mendix-upgrade-toolkit"})
        if u.netloc == HOST:
            req.add_unredirected_header("Authorization", "MxToken " + key)
        try:
            return OPENER.open(req, timeout=120)
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location")
            if e.code in (301, 302, 303, 307, 308) and loc:
                url = urllib.parse.urljoin(url, loc); continue
            if e.code == 404:
                raise Stop(1, f"{what}: not found (HTTP 404)") from None
            if e.code in (401, 403) and u.netloc == HOST:
                raise Stop(2, f"{what}: the Marketplace refused MENDIX_PAT (HTTP {e.code})") from None
            raise Stop(3, f"{what}: HTTP {e.code} from {u.hostname}") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise Stop(3, f"network error, {what}: {getattr(e, 'reason', e)} ({u.hostname})") from None
    raise Stop(3, f"{what}: too many redirects")


def page(path, offset, what):
    try:
        with get(f"{API}{path}?limit={PAGE}&offset={offset}", what) as r:
            return json.load(r)["items"]
    except (http.client.HTTPException, OSError) as e:
        raise Stop(3, f"network error, {what}: {type(e).__name__}") from None
    except (ValueError, KeyError, TypeError) as e:
        raise Stop(3, f"{what}: unreadable answer ({type(e).__name__})") from None


def versions(cid):
    out = []
    while True:
        rows = page(f"content/{cid}/versions", len(out), f"versions of {cid}")
        out += rows
        if len(rows) < PAGE:
            return out


def download(cid, version, path):
    if os.path.exists(path):
        print(f"{path} (already there)"); return
    row = next((v for v in versions(cid) if v.get("versionNumber") == version), None)
    if row is None or not row.get("downloadUrl"):
        raise Stop(1, f"{cid} has no version {version} on the Marketplace")
    what = f"download of {cid} {version}"
    folder = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(folder, exist_ok=True); fd, part = tempfile.mkstemp(dir=folder, suffix=".part")
    except OSError as e:
        raise Stop(2, f"cannot write in {folder}: {e.strerror}") from None
    try:
        with os.fdopen(fd, "wb") as f, get(row["downloadUrl"], what) as r:
            want, got = r.headers.get("Content-Length"), 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b); got += len(b)
        if want and int(want) != got:
            raise Stop(3, f"network error, {what}: cut off at {got} of {want} bytes")
        with zipfile.ZipFile(part) as z:
            bad = z.testzip()
        if bad:
            raise Stop(3, f"{what}: damaged package ({bad})")
        os.chmod(part, 0o644); os.replace(part, path)
    except zipfile.BadZipFile:
        raise Stop(3, f"{what}: the file is not a package") from None
    except http.client.HTTPException as e:
        raise Stop(3, f"network error, {what}: {type(e).__name__}") from None
    except OSError as e:
        raise Stop(3, f"{what}: {e}") from None
    finally:
        if os.path.exists(part):
            os.unlink(part)
    print(f"{path} ({got} bytes)")


def catalog():
    out, first = [], 0
    with ThreadPoolExecutor(6) as ex:
        while True:
            pages = list(ex.map(lambda o: page("content", o, "catalog"), range(first, first + 30 * PAGE, PAGE)))
            out += [i for p in pages for i in p]
            if len(pages[-1]) < PAGE:
                return out
            first += 30 * PAGE


def row(v):
    return f"{v.get('versionNumber') or '?':<12} {v.get('minSupportedMendixVersion') or '?':<12} {(v.get('publicationDate') or '?')[:10]}  {v.get('name') or '?'}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("versions"); p.add_argument("cid", type=int)
    p = sub.add_parser("download"); p.add_argument("cid", type=int); p.add_argument("--version", required=True); p.add_argument("-o", "--out")
    p = sub.add_parser("search"); p.add_argument("text"); p.add_argument("--type")
    a = ap.parse_args()
    if a.cmd == "versions":
        rows = versions(a.cid)
        print(f"{'VERSION':<12} {'MIN MENDIX':<12} {'PUBLISHED':<10}  NAME")
        for v in rows:
            print(row(v))
    elif a.cmd == "download":
        if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+-]*", a.version):
            raise Stop(2, f"--version {a.version}: not a version")
        download(a.cid, a.version, a.out or os.path.join(CACHE, f"{a.cid}-{a.version}.mpk"))
    else:
        hits = [i for i in catalog() if a.text.lower() in ((i.get("latestVersion") or {}).get("name") or "").lower()
                and (not a.type or (i.get("type") or "").lower() == a.type.lower())]
        if not hits:
            raise Stop(1, f"nothing on the Marketplace has '{a.text}' in its name")
        print(f"{'ID':<8} {'TYPE':<12} {'VERSION':<12} {'MIN MENDIX':<12} {'PUBLISHED':<10}  NAME")
        for i in hits:
            print(f"{i.get('contentId'):<8} {i.get('type') or '?':<12} {row(i['latestVersion'])}")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        print(f"marketplace: {e}", file=sys.stderr); sys.exit(e.code)
