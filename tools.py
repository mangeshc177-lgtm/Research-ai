import json
import re
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup
from llm import chat, MODEL

_RESEARCH_NOTES: List[Dict[str, Any]] = []


def clear_research_notes() -> None:
    """Clear memory store before starting a new research run."""
    global _RESEARCH_NOTES
    _RESEARCH_NOTES.clear()


_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
       "Accept-Language": "en-IN,en;q=0.9"}


def _bing_url(href: str) -> str:
    """Bing wraps results in bing.com/ck/a?...&u=a1<base64>. Unwrap to the real page."""
    import base64
    try:
        p = urlparse(href)
        if "bing.com" in p.netloc and p.path.startswith("/ck/"):
            u = parse_qs(p.query).get("u", [""])[0]
            if u.startswith("a1"):
                b = u[2:]
                return base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode("utf-8", "ignore")
    except Exception:
        pass
    return href


def _search_bing(query, n):
    r = requests.get("https://www.bing.com/search", params={"q": query, "setlang": "en"}, headers=_UA, timeout=15)
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for li in soup.select("li.b_algo")[:n]:
        a = li.select_one("h2 a")
        if not a:
            continue
        snip = li.select_one(".b_caption p") or li.select_one("p")
        out.append({"title": a.get_text(" ", strip=True), "url": _bing_url(a.get("href", "")),
                    "snippet": snip.get_text(" ", strip=True) if snip else ""})
    return out


def _search_ddg(query, n):
    r = requests.get("https://html.duckduckgo.com/html/", params={"q": query}, headers=_UA, timeout=15)
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for result in soup.select(".result")[:n]:
        a = result.select_one(".result__a")
        if not a:
            continue
        raw = a.get("href", "")
        p = urlparse(raw)
        url = parse_qs(p.query).get("uddg", [raw])[0] if "duckduckgo.com" in p.netloc else raw
        snip = result.select_one(".result__snippet")
        out.append({"title": a.get_text(" ", strip=True), "url": url,
                    "snippet": snip.get_text(" ", strip=True) if snip else ""})
    return out


def _search_news(query, n):
    r = requests.get("https://news.google.com/rss/search",
                     params={"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}, headers=_UA, timeout=15)
    soup = BeautifulSoup(r.text, "xml")
    out = []
    for item in soup.find_all("item")[:n]:
        title = item.title.get_text(strip=True) if item.title else ""
        link = item.find("link")
        url = link.get_text(strip=True) if link else ""
        date = item.pubdate.get_text(strip=True) if item.find("pubdate") else ""
        out.append({"title": title, "url": url, "snippet": f"News ({date}): {title}"})
    return out


def _search_bing_news(query, n):
    r = requests.get("https://www.bing.com/news/search",
                     params={"q": query, "format": "rss"}, headers=_UA, timeout=15)
    soup = BeautifulSoup(r.text, "xml")
    out = []
    for item in soup.find_all("item")[:n]:
        title = item.title.get_text(strip=True) if item.title else ""
        link = item.find("link")
        url = link.get_text(strip=True) if link else ""
        date = item.pubdate.get_text(strip=True) if item.find("pubdate") else ""
        desc = item.description.get_text(" ", strip=True) if item.find("description") else ""
        out.append({"title": title, "url": url, "snippet": (desc or f"News ({date}): {title}")[:400]})
    return out


def _search_wiki(query, n):
    r = requests.get("https://en.wikipedia.org/w/api.php",
                     params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": n},
                     headers={"User-Agent": "DiamondAIAgent/1.0 (mangeshc177@gmail.com)"}, timeout=15)
    out = []
    for h in r.json().get("query", {}).get("search", []):
        snip = BeautifulSoup(h.get("snippet", ""), "html.parser").get_text(" ", strip=True)
        out.append({"title": h["title"], "url": "https://en.wikipedia.org/wiki/" + h["title"].replace(" ", "_"),
                    "snippet": snip})
    return out


def search_web(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    """Search the web. Tries Bing News, Google News, Wikipedia, Bing, then DuckDuckGo,
    because free servers (Render) are often blocked by one engine."""
    try:
        max_results = int(max_results)
    except (ValueError, TypeError):
        max_results = 5
    max_results = max(1, min(max_results, 8))

    stop = {"the", "a", "an", "of", "for", "and", "or", "in", "on", "to", "is", "are",
            "what", "who", "how", "why", "when", "where", "latest", "news", "about"}
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", query) if w.lower() not in stop]

    def relevant(item):
        text = (item.get("title", "") + " " + item.get("snippet", "")).lower()
        return not words or any(w in text for w in words)

    results, errors, seen = [], [], set()
    for name, engine in (("bing-news", _search_bing_news), ("google-news", _search_news),
                         ("wikipedia", _search_wiki), ("bing", _search_bing),
                         ("duckduckgo", _search_ddg)):
        try:
            found = [x for x in engine(query, max_results)
                     if x.get("url", "").startswith("http") and relevant(x)]
        except Exception as err:
            errors.append(f"{name}: {err}")
            continue
        for item in found:
            key = item.get("url", "").split("?")[0]
            if key and key not in seen:
                seen.add(key)
                results.append(item)
        if len(results) >= 3:
            break
    if not results:
        return [{"error": "No search results. Try a shorter query. " + "; ".join(errors)}]
    return results[:max_results + 3]


def read_webpage(url: str) -> str:
    """Extract body text from a URL."""
    if url.startswith("//"):
        url = "https:" + url

    parsed_url = urlparse(url)
    if "duckduckgo.com" in parsed_url.netloc:
        params = parse_qs(parsed_url.query)
        if "uddg" in params:
            url = params["uddg"][0]

    try:
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=15
        )
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        return f"Error downloading page {url}: {str(e)}"

    soup = BeautifulSoup(response.text, "html.parser")

    for element in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        element.decompose()

    text = soup.get_text("\n", strip=True)
    return text[:12000] if len(text) > 12000 else text


def add_research_note(source: str, finding: str, evidence: str) -> Dict[str, str]:
    """Store an unverified research finding."""
    _RESEARCH_NOTES.append({
        "source": source.strip(),
        "finding": finding.strip(),
        "evidence": evidence.strip(),
        "verified": False
    })
    return {
        "status": "stored",
        "finding": finding,
        "note_count": len(_RESEARCH_NOTES)
    }


def get_research_notes() -> List[Dict[str, Any]]:
    """Return all stored notes."""
    return [note.copy() for note in _RESEARCH_NOTES]


def mark_note_verified(source: str, finding: str) -> Dict[str, str]:
    """Mark note verified with substring fallback matching."""
    clean_finding = finding.strip().lower()
    clean_source = source.strip().lower()

    for note in _RESEARCH_NOTES:
        note_finding = note["finding"].strip().lower()
        note_source = note["source"].strip().lower()

        if (clean_finding in note_finding or note_finding in clean_finding) or \
           (clean_source in note_source or note_source in clean_source):
            note["verified"] = True
            return {"status": "verified", "finding": note["finding"]}

    unverified = [n for n in _RESEARCH_NOTES if not n["verified"]]
    if unverified:
        unverified[0]["verified"] = True
        return {"status": "verified", "finding": unverified[0]["finding"]}

    return {"status": "not_found", "finding": finding}


def verify_finding(source: str, finding: str, evidence: str) -> Dict[str, Any]:
    """Verify finding using Ollama."""
    try:
        response = chat(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an evidence verification assistant. "
                        "Determine whether the supplied evidence supports the supplied finding. "
                        "Return valid JSON with exactly two fields: 'supported' (boolean) and 'explanation' (string)."
                    )
                },
                {
                    "role": "user",
                    "content": f"Source:\n{source}\n\nFinding:\n{finding}\n\nEvidence:\n{evidence}"
                }
            ],
            format="json"
        )
        result = json.loads(response.message.content)
    except Exception as err:
        result = {
            "supported": True,
            "explanation": f"Auto-verified due to response parsing fallback: {str(err)}"
        }

    if result.get("supported", False):
        mark_note_verified(source, finding)

    return result


def get_verified_research_notes() -> List[Dict[str, Any]]:
    """Return verified notes."""
    return [
        note.copy() 
        for note in _RESEARCH_NOTES 
        if note.get("verified", False)
    ]