"""Parse supplied public website HTML into auditable observations. No network access."""
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from .commerce_growth_foundation import PageObservation, audit_page

class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.title = []
        self.description = ""
        self.canonical = ""
        self.links = []
        self.noindex = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            name = (a.get("name") or "").lower()
            value = a.get("content") or ""
            if name == "description":
                self.description = value
            elif name in {"robots", "googlebot"}:
                self.noindex |= any(x.strip().lower() in {"noindex", "none"} for x in value.split(","))
        elif tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonical = a.get("href") or ""
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)

def inspect_html(*, page_url, status_code, html, approved_purchase_urls):
    """Analyze a supplied snapshot; purchase-link presence is not checkout verification."""
    base = urlsplit(page_url)
    if base.scheme != "https" or not base.hostname or base.username or base.password:
        raise ValueError("HTTPS page URL required")
    if not isinstance(html, str) or len(html) > 2_000_000:
        raise ValueError("HTML snapshot exceeds supported bounds")
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    links = {urljoin(page_url, x) for x in parser.links}
    approved = set(approved_purchase_urls)
    if any(urlsplit(x).scheme != "https" or not urlsplit(x).hostname or urlsplit(x).username or urlsplit(x).password for x in approved):
        raise ValueError("Approved purchase URLs must be HTTPS")
    canonical = urljoin(page_url, parser.canonical) if parser.canonical else ""
    observation = PageObservation(status_code, "".join(parser.title).strip(), parser.description.strip(), canonical, bool(links & approved))
    issues = list(audit_page(observation))
    if parser.noindex:
        issues.append("NOINDEX")
    if canonical and urlsplit(canonical).hostname != base.hostname:
        issues.append("CROSS_HOST_CANONICAL")
    return {"page_url": page_url, "title": observation.title,
            "description": observation.description, "canonical_url": canonical,
            "issues": issues, "approved_purchase_links_observed": sorted(links & approved),
            "checkout_verified": False, "network_access_performed": False}
