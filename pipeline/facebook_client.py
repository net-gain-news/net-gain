"""
Facebook Pages API client: reads a Page's recent posts and publishes a link post to it (2026-12-29).

A creating call is never retried here: if it times out Facebook may still have made the post, and a blind repeat would post
twice. The caller looks for the post by the episode page's address before every attempt (find_post).

Errors never carry the request's address or body: they hold the Page's token.
"""

import requests

from facebook_token import UA, graph_url

LOOKUP_COUNT = 25
# Graph API error codes that mean "try again later": unknown/service errors and the several rate limits.
TRANSIENT_CODES = (1, 2, 4, 17, 32, 341, 613)


class FacebookError(RuntimeError):
    """A Facebook failure. `transient` is True when waiting and trying again can succeed; `status` is None when no reply came."""

    def __init__(self, message, status=None, code=None, transient=False):
        super().__init__(message)
        self.status = status
        self.code = code
        self.transient = transient


class FacebookClient:
    def __init__(self, page_token, timeout=60):
        if not page_token:
            raise FacebookError("There is no Facebook Page token.")
        self._token = page_token
        self._timeout = timeout

    def _call(self, method, path, fields):
        fields = dict(fields, access_token=self._token)
        try:
            if method == "GET":
                response = requests.get(graph_url(path), params=fields, headers=UA, timeout=self._timeout)
            else:
                response = requests.post(graph_url(path), data=fields, headers=UA, timeout=self._timeout)
        except requests.RequestException as exc:
            raise FacebookError(f"Could not reach Facebook ({type(exc).__name__}).", transient=True) from None
        status = response.status_code
        try:
            body = response.json()
        except ValueError:
            body = None
        error = body.get("error") if isinstance(body, dict) else None
        if status == 200 and isinstance(body, dict) and not error:
            return body
        error = error if isinstance(error, dict) else {}
        code = error.get("code")
        transient = bool(error.get("is_transient")) or code in TRANSIENT_CODES or status == 429 or status >= 500
        message = str(error.get("message", ""))[:300] or "no explanation given"
        raise FacebookError(f"Facebook returned {status} (code {code}): {message}", status=status, code=code, transient=transient)

    def find_post(self, page_id, matches):
        """The newest of the Page's recent posts that `matches`, or None."""
        listed = self._call("GET", f"{int(page_id)}/feed", {"fields": "id,message,attachments{unshimmed_url}", "limit": LOOKUP_COUNT})
        return next((post for post in listed.get("data") or [] if matches(post)), None)

    def create_post(self, page_id, message, link):
        """Publishes the post and returns its id."""
        reply = self._call("POST", f"{int(page_id)}/feed", {"message": message, "link": link})
        if not reply.get("id"):
            raise FacebookError("Facebook's reply had no post id.", status=200)
        return str(reply["id"])
