"""
Check every outside source link in data/wkw.json and report the ones that are broken.

  uv run --no-project --with requests python -I tools/check_links.py

Writes:
  data/reports/links.md          a summary, and the broken links grouped by what went wrong
  data/reports/links-broken.csv  one row per broken or doubtful link, for fixing in WordPress

Wikipedia links are checked through the MediaWiki API, 50 titles at a time. Every other link is
fetched with an ordinary browser-like GET, one request at a time per website with a pause in
between, many websites at once. A link counts as:

  ok          it answers 200 (after any redirects)
  moved       it redirects to the site's home page or a search page: usually a dead page
  other website  it redirects to a different website: often a site that moved (guardian.co.uk to
              theguardian.com), but sometimes a lapsed domain taken over by spam or gambling
  http only   the https:// form the site uses fails, but http:// works (the export turns http
              links into https)
  missing     404 or 410, or a Wikipedia page that doesn't exist
  blocked     the site refuses automated requests (401, 403 or 429; IMDb's 202, the Telegraph's
              402), so check it by hand. Britannica, AllMusic and the Guardian all do this.
  error       other HTTP errors, and sites that are gone (DNS), time out or refuse to connect

"missing", "moved", "http only" and "error" are broken; "other website" and "blocked" need a look.
A link that still answers 200 on its own website can still be a parked or replaced page: this
can't tell.
"""
import collections
import concurrent.futures
import csv
import json
import pathlib
import re
import sys
import time
import urllib.parse

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
REPORTS = DATA / "reports"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
           "Accept-Language": "en-GB,en;q=0.9"}
PAUSE = 1.0          # seconds between requests to the same website
TIMEOUT = 20
HOSTS_AT_ONCE = 24


def fetch(session, url):
    """GET a URL; returns (status, final_url, error)."""
    try:
        r = session.get(url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=True, stream=True)
        r.close()
        return r.status_code, r.url, None
    except requests.exceptions.SSLError as e:
        return None, None, f"TLS error: {type(e).__name__}"
    except requests.exceptions.ConnectionError as e:
        msg = str(e)
        if "Name or service not known" in msg or "NameResolutionError" in msg or "getaddrinfo" in msg:
            return None, None, "website gone (no DNS)"
        return None, None, "connection failed"
    except requests.exceptions.Timeout:
        return None, None, "timed out"
    except requests.exceptions.RequestException as e:
        return None, None, type(e).__name__


def looks_like_home(url, final):
    """A redirect from a deep link to the site's front page or a search page."""
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(final)
    deep = a.path.strip("/") or a.query
    landing = b.path.strip("/") in ("", "index.html", "index.php", "home", "en", "en-gb", "search") \
        or re.search(r"(^|/)(search|404|not-?found|error)(/|\.|$)", b.path.lower())
    return bool(deep) and bool(landing) and not b.query.startswith(a.query or "\0")


def site(url):
    """The registered domain, roughly: example.com, example.co.uk."""
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        host = host.encode("idna").decode("ascii")   # jacquesvaché.fr is xn--jacquesvach-lbb.fr
    except UnicodeError:
        pass
    labels = host.split(".")
    n = 3 if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in (
        "co", "ac", "org", "gov", "com", "net", "edu") else 2
    return ".".join(labels[-n:])


def classify(url, status, final, error):
    """What a fetch's result means for the link."""
    if error:
        return "error", error
    if status in (404, 410):
        return "missing", str(status)
    if status in (202, 401, 402, 403, 429):   # 202: IMDb's challenge page; 402: the Telegraph's
        return "blocked", str(status)
    if status != 200:
        return "error", f"HTTP {status}"
    if final != url and site(final) != site(url):
        return "other website", f"redirects to {final}"
    if final != url and looks_like_home(url, final):
        return "moved", f"redirects to {final}"
    return "ok", "" if final == url else f"redirects to {final}"


def check_host(urls):
    """Check one website's links, one at a time."""
    out = {}
    with requests.Session() as s:
        for n, url in enumerate(urls):
            if n:
                time.sleep(PAUSE)
            status, final, error = fetch(s, url)
            kind, detail = classify(url, status, final, error)
            if kind in ("error", "missing") and url.startswith("https://"):
                # the export upgrades http:// to https://; some old sites only speak http
                plain = "http://" + url[len("https://"):]
                s2, f2, e2 = fetch(s, plain)
                if classify(plain, s2, f2, e2)[0] == "ok":
                    kind, detail = "http only", f"works as {plain}"
            out[url] = (kind, detail)
    return out


def check_wikipedia(urls):
    """Wikipedia links, through the API: missing pages and redirects to other titles."""
    out = {}
    by_lang = collections.defaultdict(dict)
    for url in urls:
        p = urllib.parse.urlsplit(url)
        lang = p.hostname.split(".")[0]
        m = re.match(r"^/wiki/(.+)$", p.path)
        if not m or p.query:
            by_lang[None][url] = None   # not an article URL: fetch it normally
            continue
        title = urllib.parse.unquote(m.group(1)).replace("_", " ")
        by_lang[lang][url] = title
    plain = list(by_lang.pop(None, {}))
    with requests.Session() as s:
        for lang, titles in by_lang.items():
            items = list(titles.items())
            for i in range(0, len(items), 50):
                batch = items[i:i + 50]
                for attempt in range(6):
                    r = s.get(f"https://{lang}.wikipedia.org/w/api.php", timeout=TIMEOUT,
                              headers={"User-Agent": "wkw-link-check/1.0 (e-2-org/wkw)"},
                              params={"action": "query", "format": "json", "formatversion": 2,
                                      "redirects": 1, "titles": "|".join(t for _, t in batch)})
                    if r.status_code not in (429, 502, 503):
                        break
                    wait = int(r.headers.get("Retry-After", "0") or 0) or 5 * 2 ** attempt
                    print(f"  wikipedia: {r.status_code}; retrying in {wait}s")
                    time.sleep(wait)
                r.raise_for_status()
                q = r.json()["query"]
                norm = {x["from"]: x["to"] for x in q.get("normalized", [])}
                redir = {x["from"]: x["to"] for x in q.get("redirects", [])}
                pages = {p["title"]: p for p in q["pages"]}
                for url, t in batch:
                    t2 = norm.get(t, t)
                    t3 = redir.get(t2, t2)
                    page = pages.get(t3, {})
                    if page.get("missing") or page.get("invalid"):
                        out[url] = ("missing", "no such Wikipedia page")
                    else:
                        out[url] = ("ok", f"redirects to {t3}" if t3 != t2 else "")
                time.sleep(PAUSE)
    return out, plain


def main():
    people = json.load(open(DATA / "wkw.json", encoding="utf-8"))
    if len(sys.argv) > 1:   # a quick trial on the first N people; the report is then partial
        people = people[:int(sys.argv[1])]
    links =[(p, s) for p in people for s in p["sources"]]
    urls = sorted({s["url"] for _, s in links})
    wiki = [u for u in urls if re.match(r"^https://[a-z-]+\.wikipedia\.org/", u)]
    results, rest = check_wikipedia(wiki)
    rest += [u for u in urls if u not in set(wiki)]
    by_host = collections.defaultdict(list)
    for u in rest:
        by_host[urllib.parse.urlsplit(u).hostname].append(u)
    print(f"{len(urls)} links: {len(results)} Wikipedia through the API, "
          f"{len(rest)} on {len(by_host)} websites")
    done = 0
    with concurrent.futures.ThreadPoolExecutor(HOSTS_AT_ONCE) as pool:
        # biggest websites first, so they don't hold up the end
        futures = [pool.submit(check_host, us) for _, us in
                   sorted(by_host.items(), key=lambda kv: -len(kv[1]))]
        for f in concurrent.futures.as_completed(futures):
            results.update(f.result())
            done += 1
            if done % 50 == 0:
                print(f"  {done}/{len(by_host)} websites")

    rows = []
    for p, s in links:
        kind, detail = results[s["url"]]
        if kind != "ok":
            rows.append({"problem": kind, "person": p["id"], "name": p["name"],
                         "status": p["status"], "url": s["url"], "text": s["text"],
                         "detail": detail})
    order = ["missing", "moved", "http only", "error", "other website", "blocked"]
    rows.sort(key=lambda r: (order.index(r["problem"]), urllib.parse.urlsplit(r["url"]).hostname,
                             r["name"]))
    with open(REPORTS / "links-broken.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["problem"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    counts = collections.Counter(results[s["url"]][0] for _, s in links)

    def where(r):
        host = urllib.parse.urlsplit(r["url"]).hostname
        if r["problem"] == "other website":
            return f"{host} → {urllib.parse.urlsplit(r['detail'].split()[-1]).hostname}"
        return host
    hosts = collections.Counter((r["problem"], where(r)) for r in rows)
    lines = ["# Source links", "",
             f"Checked on {time.strftime('%-d %B %Y')}: {len(links)} links to outside sources, "
             f"from {len({p['id'] for p, _ in links})} people.", ""]
    labels = {"ok": "Working", "missing": "Missing (404, 410 or no such Wikipedia page)",
              "moved": "Redirected to a home or search page", "http only":
              "Only work as `http://` (the site links to `https://`)", "error":
              "Other errors (site gone, timed out, server error)", "other website":
              "Redirected to a different website: check for taken-over domains", "blocked":
              "Refused automated requests: check by hand"}
    for k in ["ok"] + order:
        lines.append(f"- **{labels[k]}:** {counts.get(k, 0)}")
    lines += ["", "Every broken or doubtful link is in `links-broken.csv`, with the person, the "
              "link text and what went wrong, to fix in WordPress.", ""]
    for k in order:
        ks = [(h, n) for (kk, h), n in hosts.items() if kk == k]
        if not ks:
            continue
        lines += [f"## {labels[k]}", "", "| Website | Links |", "|---|---|"]
        lines += [f"| {h} | {n} |" for h, n in sorted(ks, key=lambda x: (-x[1], x[0]))]
        lines.append("")
    (REPORTS / "links.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[4:4 + 1 + len(order)]))


if __name__ == "__main__":
    main()
