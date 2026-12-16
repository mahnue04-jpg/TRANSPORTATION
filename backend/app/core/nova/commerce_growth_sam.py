"""Bounded read-only SAM.gov notice discovery; does not qualify or submit bids."""
import json
import re
from datetime import timedelta
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

ENDPOINT="https://api.sam.gov/opportunities/v2/search"
MAX_BYTES=2_000_000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def _request(params):
    from urllib.error import HTTPError
    opener=build_opener(ProxyHandler({}),NoRedirect())
    req=Request(ENDPOINT+"?"+urlencode(params),headers={"Accept":"application/json","Accept-Encoding":"identity","User-Agent":"AMICOR-Nova/1.0"})
    try:
        with opener.open(req,timeout=12) as response:
            if response.headers.get_content_type()!="application/json":
                raise ValueError("Unexpected response type")
            if response.headers.get("Content-Encoding","identity").lower()!="identity":
                raise ValueError("Unexpected encoding")
            raw=response.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES:
                raise ValueError("Response too large")
            return json.loads(raw)
    except HTTPError as exc:
        # Soft-degrade on not-found / rate-limit / upstream errors; never leak body.
        if exc.code in {404, 429} or (isinstance(exc.code, int) and exc.code >= 500):
            raise RuntimeError("SAM source degraded") from None
        raise RuntimeError("SAM source unavailable") from None
    except Exception:
        # Never expose request URL, credential, response body or exception chain.
        raise RuntimeError("SAM source unavailable") from None

def discover_sam(*,now,api_key=None,enabled=False,fetcher=None,limit=25):
    if not enabled:
        return {"status":"DISABLED","notices":[]}
    if not api_key or not isinstance(api_key,str) or not api_key.strip():
        return {"status":"CONFIGURATION_REQUIRED","notices":[]}
    if now.utcoffset() is None or type(limit) is not int or not 1<=limit<=100:
        raise ValueError("Invalid discovery parameters")
    notices={}
    truncated=False
    try:
        for code in ("541511","541512","541910"):
            params={"api_key":api_key,"postedFrom":(now-timedelta(days=7)).strftime("%m/%d/%Y"),
                    "postedTo":now.strftime("%m/%d/%Y"),"ncode":code,
                    "ptype":"o","limit":limit,"offset":0}
            payload=(fetcher or _request)(params)
            rows=payload["opportunitiesData"]
            if not isinstance(rows,list) or len(rows)>limit:
                raise ValueError("Unexpected notice collection")
            total=payload.get("totalRecords")
            if type(total) is not int or total< len(rows):
                raise ValueError("Invalid total")
            truncated=truncated or total>len(rows)
            for row in rows:
                identifier=row.get("noticeId")
                title=row.get("title")
                if not isinstance(identifier,str) or not re.fullmatch(r"[0-9a-fA-F]{32}",identifier):
                    continue
                if not isinstance(title,str) or not title.strip():
                    continue
                issuer=row.get("fullParentPathName") or row.get("department")
                if not isinstance(issuer,str) or not issuer.strip():
                    continue
                item={"identifier":identifier.lower(),"issuer":issuer[:300],"title":title[:500],
                      "source_url":"https://sam.gov/opp/"+identifier.lower()+"/view",
                      "deadline_raw":str(row.get("responseDeadLine") or "")[:100],
                      "naics":code,"status":"UNVERIFIED_DISCOVERY",
                      "fee_status":"unknown","eligibility_status":"unknown",
                      "availability_status":"unknown","capability_score":None}
                if item["identifier"] in notices:
                    continue
                notices[item["identifier"]]=item
    except RuntimeError as exc:
        # Degraded = soft fail (404/429/5xx); Failed = hard unavailability.
        status = "SOURCE_DEGRADED" if "degraded" in str(exc).lower() else "SOURCE_FAILED"
        return {
            "status": status,
            "notices": [],
            "qualified_count": 0,
            "live_discovery_performed": False,
            "submission_authorized": False,
            "spending_authorized": False,
        }
    except Exception:
        return {"status":"SOURCE_FAILED","notices":[],"qualified_count":0,"live_discovery_performed":False,
                "submission_authorized":False,"spending_authorized":False}
    return {"status":"OBSERVED","notices":list(notices.values()),"truncated":truncated,
            "qualified_count":0,"source_mode":"injected_fixture" if fetcher else "sam_public_api",
            "live_discovery_performed":fetcher is None,"submission_authorized":False,"spending_authorized":False}
