"""Inspect supplied public HTML offline; no crawling or customer changes."""
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

class Inspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = False
        self.description = False
        self.viewport = False
        self.links = []
        self.images_without_alt = 0
        self.h1 = 0
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.title = True
        if tag == "meta":
            name = (a.get("name") or "").lower()
            if name == "description" and (a.get("content") or "").strip():
                self.description = True
            if name == "viewport" and (a.get("content") or "").strip():
                self.viewport = True
        if tag == "h1":
            self.h1 += 1
        if tag == "img" and "alt" not in a:
            self.images_without_alt += 1
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])

def inspect_html(url, html):
    base = urlsplit(url)
    if base.scheme not in ("http", "https") or not base.hostname:
        raise ValueError("Expected HTTP(S) website URL")
    parser = Inspector()
    parser.feed(html)
    parser.close()
    findings = []
    for present, label in [(parser.title, "Missing title element"),
                           (parser.description, "Missing meta description"),
                           (parser.viewport, "Missing viewport metadata"),
                           (parser.h1 > 0, "No H1 element in supplied HTML")]:
        if not present:
            findings.append(label)
    if parser.images_without_alt:
        findings.append(f"{parser.images_without_alt} images missing alt attributes")
    links = sorted({urljoin(url, h) for h in parser.links
                    if urlsplit(urljoin(url, h)).scheme in ("http", "https")})
    return {"url": url, "findings": findings, "links_for_review": links,
            "broken_links_verified": False, "performance_measured": False,
            "scope": "Supplied HTML only; not a full accessibility or SEO audit"}
