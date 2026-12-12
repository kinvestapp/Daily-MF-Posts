"""Thin Graph API client that never hides an error: every failure raises GraphError with Meta's code and message."""
import os

import requests

API = os.environ.get("GRAPH_API_BASE", "https://graph.facebook.com/v21.0")

# Meta error codes that mean "this metric/field/breakdown is not available here", not "something broke".
UNSUPPORTED_CODES = {100}


class GraphError(RuntimeError):
    def __init__(self, status, payload):
        err = (payload or {}).get("error", {}) if isinstance(payload, dict) else {}
        self.status = status
        self.code = err.get("code")
        self.subcode = err.get("error_subcode")
        self.kind = err.get("type")
        self.message = err.get("message") or str(payload)[:300]
        super().__init__(f"HTTP {status} code={self.code} sub={self.subcode} {self.kind}: {self.message}")

    @property
    def unsupported(self):
        """True when Meta rejects a metric/breakdown as invalid for this object (code 100, not a permission error)."""
        m = (self.message or "").lower()
        return self.code in UNSUPPORTED_CODES and "permission" not in m and "access token" not in m


def _parse(r):
    try:
        data = r.json()
    except ValueError:
        data = {"error": {"message": f"non-JSON response: {r.text[:200]}"}}
    if r.status_code != 200 or (isinstance(data, dict) and "error" in data):
        raise GraphError(r.status_code, data)
    return data


def get(path, token, **params):
    return _parse(requests.get(f"{API}/{path}", params={**params, "access_token": token}, timeout=30))


def post(path, token, **data):
    return _parse(requests.post(f"{API}/{path}", data={**data, "access_token": token}, timeout=60))


_page_tokens = {}


def page_token(page_id, token):
    """Page posts need a PAGE access token (derived from the system-user token), not the system-user token itself."""
    if page_id not in _page_tokens:
        data = get(page_id, token, fields="access_token")
        if not data.get("access_token"):
            raise GraphError(200, {"error": {"message": f"no page access_token returned for {page_id}; "
                                             "the token needs pages_show_list / pages_read_engagement on this Page"}})
        _page_tokens[page_id] = data["access_token"]
    return _page_tokens[page_id]


def metric_value(m):
    """Value of one insights entry, whichever shape Meta used (period values or total_value)."""
    if m.get("values"):
        return m["values"][0].get("value")
    return (m.get("total_value") or {}).get("value")


def breakdown(m):
    """{'FOLLOWER': 12, 'NON_FOLLOWER': 30} from a total_value breakdown entry, or {}."""
    out = {}
    for b in (m.get("total_value") or {}).get("breakdowns", []) or []:
        for res in b.get("results", []) or []:
            key = "_".join(str(x) for x in res.get("dimension_values", [])) or "ALL"
            out[key] = out.get(key, 0) + (res.get("value") or 0)
    return out
