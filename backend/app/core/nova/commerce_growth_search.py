"""Read-only search visibility diagnostics from bounded HTML and search metrics.

No ranking claims, search engine scraping, page edits or indexing submissions.
"""
from dataclasses import dataclass
from datetime import timedelta
from html.parser import HTMLParser
from urllib.parse import urlsplit,urljoin
from .commerce_growth_html import inspect_html

class StructureParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.h1=0
        self.images=0
        self.missing_alt=0
        self.viewport=False
        self.internal=set()
        self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="h1":self.h1+=1
        elif tag=="img":
            self.images+=1
            if "alt" not in a or a["alt"] is None:self.missing_alt+=1
        elif tag=="meta" and (a.get("name") or "").lower()=="viewport":
            self.viewport=bool((a.get("content") or "").strip())
        elif tag=="a" and a.get("href"):self.links.append(a["href"])

def search_page_review(*,page_url,status_code,html,approved_purchase_urls=()):
    base=inspect_html(page_url=page_url,status_code=status_code,html=html,approved_purchase_urls=approved_purchase_urls)
    parser=StructureParser()
    parser.feed(html)
    parser.close()
    host=urlsplit(page_url).hostname
    for href in parser.links:
        link=urlsplit(urljoin(page_url,href))
        if link.scheme=="https" and link.hostname==host and not link.username and not link.password:
            parser.internal.add(link._replace(fragment="").geturl())
    issues=list(base["issues"])
    if parser.h1!=1:issues.append("REVIEW_PRIMARY_HEADING")
    if not parser.viewport:issues.append("MISSING_VIEWPORT")
    if parser.missing_alt:issues.append("IMAGE_ALT_ATTRIBUTE_MISSING")
    return {**base,"issues":issues,"h1_count":parser.h1,"image_count":parser.images,
            "missing_alt_count":parser.missing_alt,"internal_link_count":len(parser.internal),
            "search_index_verified":False,"ranking_verified":False,"page_changes_authorized":False}

@dataclass(frozen=True)
class SearchMetrics:
    page_url:str
    impressions:int
    clicks:int
    observed_at:object

def prioritize_search_pages(rows,*,now,minimum_impressions=100,limit=20):
    if now.utcoffset() is None or type(minimum_impressions) is not int or minimum_impressions<1 or type(limit) is not int or not 1<=limit<=100:
        raise ValueError("Invalid review parameters")
    if not isinstance(rows,(tuple,list)) or len(rows)>1000:raise ValueError("Invalid observation batch")
    seen={}
    conflicts=set()
    for row in rows:
        url=urlsplit(row.page_url)
        if url.scheme!="https" or url.hostname!="getamicor.com" or url.username or url.password or url.port not in (None,443) or url.fragment:raise ValueError("Unapproved site")
        if any(type(v) is not int or v<0 for v in (row.impressions,row.clicks)) or row.clicks>row.impressions:raise ValueError("Invalid search metrics")
        if row.observed_at.utcoffset() is None or not now-timedelta(days=30)<=row.observed_at<=now:raise ValueError("Invalid observation date")
        old=seen.get(row.page_url)
        if old is None or row.observed_at>old.observed_at:
            seen[row.page_url]=row
            conflicts.discard(row.page_url)
        elif row.observed_at==old.observed_at and row!=old:conflicts.add(row.page_url)
    candidates=[]
    for url,row in seen.items():
        if url in conflicts or row.impressions<minimum_impressions:continue
        # A low observed click-through rate is a review signal, not proof of a ranking problem.
        if row.clicks*100<row.impressions*2:
            candidates.append({"page_url":url,"impressions":row.impressions,"clicks":row.clicks,
                               "ctr_bps":row.clicks*10000//row.impressions,"recommendation":"Review title, description and search intent"})
    candidates.sort(key=lambda x:(-x["impressions"],x["ctr_bps"],x["page_url"]))
    return {"status":"OWNER_REVIEW" if candidates else "NO_CANDIDATES","candidates":candidates[:limit],
            "conflicting_page_count":len(conflicts),"source_mode":"supplied_unverified",
            "search_provider_authenticated":False,"ranking_verified":False,"changes_authorized":False,
            "revenue_verified":False}
