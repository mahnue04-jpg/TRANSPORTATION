"""Bounded read-only Search Console query; no refresh, indexing or site changes."""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
from urllib.parse import quote,urlsplit
from .commerce_growth_search import SearchMetrics,prioritize_search_pages

ENDPOINT="https://www.googleapis.com/webmasters/v3/sites/"+quote("https://getamicor.com/",safe="")+"/searchAnalytics/query"
MAX_BYTES=1000000
ROW_LIMIT=1000
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def fetch(token,body):
    request=Request(ENDPOINT,data=json.dumps(body).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json","Accept-Encoding":"identity"},method="POST")
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=12) as response:
        if response.geturl()!=ENDPOINT or response.status!=200 or response.headers.get_content_type()!="application/json" or response.headers.get("Content-Encoding","identity").lower()!="identity":raise ValueError("Unexpected provider response")
        raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError("Response too large")
        return json.loads(raw)

def review_search_console(*,now,token="",enabled=False,fetcher=None):
    if enabled is not True:return {"status":"DISABLED"}
    if now.utcoffset() is None:raise ValueError("Aware time required")
    if not isinstance(token,str) or not token.strip() or len(token)>8192 or any(c.isspace() for c in token):return {"status":"CONFIGURATION_REQUIRED"}
    end=now.astimezone(ZoneInfo("America/Los_Angeles")).date()-timedelta(days=4)
    start=end-timedelta(days=27)
    body={"startDate":start.isoformat(),"endDate":end.isoformat(),"dimensions":["page"],"type":"web","dataState":"final","rowLimit":ROW_LIMIT,"startRow":0}
    try:
        doc=(fetcher or fetch)(token,body)
        if not isinstance(doc,dict):raise ValueError("Invalid provider response")
        rows=doc.get("rows",[])
        if not isinstance(rows,list) or len(rows)>ROW_LIMIT:raise ValueError("Invalid response rows")
        observations=[]
        for row in rows:
            keys=row["keys"]
            if not isinstance(keys,list) or len(keys)!=1 or not isinstance(keys[0],str):raise ValueError("Invalid page")
            url=urlsplit(keys[0])
            if url.scheme!="https" or url.hostname!="getamicor.com" or url.username or url.password or url.port not in (None,443) or url.fragment:raise ValueError("Unexpected property")
            counts=[]
            for key in ("impressions","clicks"):
                val=row[key]
                if type(val) not in (int,float) or not 0<=val<=10**12 or int(val)!=val:raise ValueError("Invalid metric")
                counts.append(int(val))
            observations.append(SearchMetrics(keys[0],*counts,now))
        report=prioritize_search_pages(observations,now=now)
    except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError,RecursionError):
        return {"status":"FETCH_OR_PARSE_FAILED","changes_authorized":False}
    return {**report,"status":"OBSERVED","review_status":report["status"],"source_mode":"provider_response" if fetcher is None else "injected_fixture","search_provider_authenticated":fetcher is None,"observation_count":len(observations),"window_start":start.isoformat(),"window_end":end.isoformat(),"coverage_complete":False,"row_limit_reached":len(rows)==ROW_LIMIT}
