"""
Thin REST client over the net-gain-studio plugin's routes (Phase 1/2).
Authenticates via a WordPress Application Password (HTTP Basic Auth) - see
CLAUDE.md: "Python authenticates with a WordPress Application Password, not
a shared database connection - keep the two systems loosely coupled."

Deliberately does not add any new server-side filtering: lookback context
and find-or-create-by-date are done client-side against the existing
Phase 1 REST surface, so this phase needs no PHP changes.
"""

import logging

import requests

from retry import call_with_retries

logger = logging.getLogger("net_gain.wp_client")

RETRYABLE_EXCEPTIONS = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
)


class WPClientError(RuntimeError):
    pass


class WPClient:
    def __init__(self, base_url, username, app_password, timeout=30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.auth = (username, app_password)
        # Confirmed on the real Canspace account (2026-09-09): requests' default
        # "python-requests/x.y.z" User-Agent gets its connection reset outright by
        # the account's own WAF (Imunify360), before WordPress ever sees the
        # request - even identical requests succeed with any other User-Agent.
        self.session.headers["User-Agent"] = "NetGainStudio-Pipeline/1.0 (+https://netgain.news)"

    def _request(self, method, path, **kwargs):
        url = f"{self.base_url}{path}"

        def do_request():
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)
            if response.status_code >= 500 or response.status_code == 429:
                # Raised so call_with_retries can catch it - a 4xx (other than 429)
                # is a real client error and should propagate immediately instead.
                raise requests.exceptions.ConnectionError(
                    f"{method} {path} returned {response.status_code}: {response.text[:300]}"
                )
            return response

        response = call_with_retries(do_request, RETRYABLE_EXCEPTIONS)

        if not response.ok:
            raise WPClientError(
                f"{method} {path} failed ({response.status_code}): {response.text[:500]}"
            )
        return response.json() if response.text else None

    # --- tick loop context -------------------------------------------------

    def get_tick_context(self):
        return self._request("GET", "/wp-json/net-gain/v1/tick-context")

    def get_show(self, show_id):
        # /tick-context is a summary for the loop's own due-checking and doesn't
        # carry every Show field (e.g. guidelines_page_id, or the computed
        # ng_guidelines_html field - see class-cpt-show.php) - the default CPT
        # REST route already exposes all registered meta, so fetch it here
        # rather than adding a PHP route/field for one extra value.
        return self._request("GET", f"/wp-json/wp/v2/ng_show/{show_id}")

    # --- media ---------------------------------------------------------------

    def get_attachment_url(self, attachment_id, original=False):
        """
        The attachment's URL. WordPress shrinks any image over 2560 px to a "-scaled" copy and reports THAT as
        source_url; `original=True` returns the file as uploaded instead (the 3000 px square graphic, which is what
        Captivate's episode art should be).
        """
        media = self._request("GET", f"/wp-json/wp/v2/media/{attachment_id}")
        url = media.get("source_url", "")
        uploaded = (media.get("media_details") or {}).get("original_image")
        if original and uploaded and "/" in url:
            return url.rsplit("/", 1)[0] + "/" + uploaded
        return url

    def download_binary(self, url):
        """
        Fetches raw bytes from a URL (e.g. a WP media attachment) for handing
        to a third-party API (Captivate) - a plain GET, not routed through
        _request() since that assumes a JSON response body.
        """

        def do_request():
            response = self.session.get(url, timeout=self.timeout)
            if response.status_code >= 500 or response.status_code == 429:
                raise requests.exceptions.ConnectionError(
                    f"GET {url} returned {response.status_code}"
                )
            return response

        response = call_with_retries(do_request, RETRYABLE_EXCEPTIONS)
        if not response.ok:
            raise WPClientError(f"GET {url} failed ({response.status_code})")
        return response.content

    def upload_media(self, file_bytes, filename, mime_type):
        """
        Uploads a new file to the WP media library (Phase 8's rendered episode
        art). Sent as a raw binary body with Content-Disposition, per the WP
        REST API Handbook's documented media-upload shape - not a multipart
        form file like captivate_client.py's upload_media, which is a
        different API with its own documented shape. Worth confirming this is
        still accurate against a live response before first real use, per
        this project's own stated discipline (SPEC.md Section 1).
        """
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": mime_type,
        }
        response = self._request("POST", "/wp-json/wp/v2/media", data=file_bytes, headers=headers)
        attachment_id = response.get("id")
        if not attachment_id:
            raise WPClientError(f"POST /wp-json/wp/v2/media did not return an id: {response}")
        return attachment_id

    # --- episodes ------------------------------------------------------------

    def list_episodes_for_show(self, show_id, per_page=100):
        return self._request(
            "GET",
            "/wp-json/wp/v2/ng_episode",
            params={
                "parent": show_id,
                "orderby": "date",
                "order": "desc",
                "per_page": per_page,
            },
        )

    def get_episode(self, episode_id):
        return self._request("GET", f"/wp-json/wp/v2/ng_episode/{episode_id}")

    def find_episode_by_date(self, show_id, episode_date):
        for episode in self.list_episodes_for_show(show_id):
            if episode.get("meta", {}).get("ng_episode_date") == episode_date:
                return episode
        return None

    def create_episode(self, show_id, episode_date, title, talent_user_id=0):
        # WP REST's `date` field needs a full ISO8601 datetime, not a bare
        # YYYY-MM-DD - ng_episode_date (below) is the unambiguous business-logic
        # field; post_date is set purely so the dashboard (Phase 7) can use
        # native after/before/orderby=date REST params, per Phase 1's design.
        payload = {
            "parent": show_id,
            "status": "publish",
            "title": title,
            "date": f"{episode_date}T00:00:00",
            "meta": {"ng_episode_date": episode_date},
        }
        if talent_user_id:
            payload["author"] = talent_user_id
            payload["meta"]["ng_talent_user_id"] = talent_user_id
        return self._request("POST", "/wp-json/wp/v2/ng_episode", json=payload)

    def find_or_create_episode(self, show_id, episode_date, show_title, talent_user_id=0):
        existing = self.find_episode_by_date(show_id, episode_date)
        if existing:
            return existing
        title = f"{show_title} — {episode_date}"
        return self.create_episode(show_id, episode_date, title, talent_user_id)

    def update_episode_meta(self, episode_id, meta):
        return self._request(
            "POST", f"/wp-json/wp/v2/ng_episode/{episode_id}", json={"meta": meta}
        )

    def update_step(self, episode_id, step_key, status, note=""):
        return self._request(
            "PATCH",
            f"/wp-json/net-gain/v1/episodes/{episode_id}/steps/{step_key}",
            json={"status": status, "note": note},
        )

    def update_audio_replacement(self, episode_id, destination, status, note="", data=None):
        """Reports one destination's progress on an episode's pending audio
        replacement (class-rest-audio-replacement.php). `data` merges extra
        facts into that destination's record (e.g. the Captivate media_id
        already uploaded, so a retry never uploads twice)."""
        return self._request(
            "PATCH",
            f"/wp-json/net-gain/v1/episodes/{episode_id}/audio-replacement",
            json={"destination": destination, "status": status, "note": note, "data": data or {}},
        )

    def report_update(self, episode_id, destination, seq, ok, error=""):
        """Tells the site whether an editor's change reached the service it was queued for."""
        return self._request(
            "POST", f"/wp-json/net-gain/v1/episodes/{episode_id}/updates",
            json={"destination": destination, "seq": seq, "ok": ok, "error": error},
        )

    def set_tag_kinds(self, episode_id, kinds):
        return self._request("POST", f"/wp-json/net-gain/v1/episodes/{episode_id}/tag-kinds", json={"kinds": kinds})

    def publish_website(self, episode_id):
        return self._request("POST", f"/wp-json/net-gain/v1/episodes/{episode_id}/publish-website")

    def rename_public_page(self, episode_id, slug):
        """Renames a just-published episode page's address, leaving no redirect record (plugin refuses aged pages)."""
        return self._request("POST", f"/wp-json/net-gain/v1/episodes/{episode_id}/page-slug", json={"slug": slug})

    def store_signature_strip(self, show_id, payload):
        """The founder's email-signature "latest newscast" images (light + dark PNG, base64) for this show."""
        return self._request("POST", f"/wp-json/net-gain/v1/shows/{show_id}/signature-strip", json=payload)

    # --- YouTube (Phase 9) -----------------------------------------------------

    def get_youtube_access_token(self, show_id):
        """
        Mints a short-lived (~1hr) YouTube API access token for this show. The
        per-show refresh token and the studio's OAuth client secret both stay
        inside WordPress (SPEC Section 3.3) - this side never holds either
        one, only ever this short-lived token.

        A 409 here means the show has no YouTube channel connected (not
        retryable - raises WPClientError immediately, same as any other 4xx).
        WordPress returns 502 on a Google-side refresh failure specifically so
        this method's normal 5xx handling (_request -> call_with_retries)
        applies with no special-casing needed here.

        Never log the return value - it carries a live, bearer-capable token.
        """
        return self._request("POST", f"/wp-json/net-gain/v1/shows/{show_id}/youtube-access-token")

    # --- Edtech Index (Google Sheet sync) ---------------------------------------

    def publish_index_snapshot(self, show_id, snapshot):
        return self._request(
            "POST", f"/wp-json/net-gain/v1/shows/{show_id}/index-snapshot", json=snapshot
        )

    def update_show_meta(self, show_id, meta):
        # A failed refresh must record the failure without touching
        # ng_index_snapshot/ng_index_last_refresh_date, so it goes through the
        # generic CPT meta route rather than /index-snapshot (which always
        # updates all three together as one atomic "this succeeded" write).
        return self._request(
            "POST", f"/wp-json/wp/v2/ng_show/{show_id}", json={"meta": meta}
        )

    # --- photo library (plugin routes, includes/rest/class-rest-photos.php) ----------

    def list_photos(self, show_id, for_date=None):
        """The show's photo library: {"photos": [...], "cooldown_days": int, ...}; each photo carries `eligible`."""
        params = {"for_date": for_date} if for_date else None
        return self._request("GET", f"/wp-json/net-gain/v1/shows/{show_id}/photos", params=params)

    def get_photo_stats(self, show_id, for_date=None):
        params = {"for_date": for_date} if for_date else None
        return self._request("GET", f"/wp-json/net-gain/v1/shows/{show_id}/photo-stats", params=params)

    def get_photo_file(self, photo_id):
        """The original photo's bytes (private: only the permission-checked route can serve them)."""
        return self.download_binary(f"{self.base_url}/wp-json/net-gain/v1/photos/{photo_id}/file")

    def update_photo(self, photo_id, fields):
        return self._request("POST", f"/wp-json/net-gain/v1/photos/{photo_id}", json=fields)

    def mark_photo_used(self, photo_id, episode_id, episode_date):
        return self._request(
            "POST", f"/wp-json/net-gain/v1/photos/{photo_id}/used",
            json={"episode_id": episode_id, "date": episode_date},
        )

    # --- manual-trigger actions ------------------------------------------------

    def update_action(self, show_id, action_id, status):
        return self._request(
            "PATCH",
            f"/wp-json/net-gain/v1/shows/{show_id}/actions/{action_id}",
            json={"status": status},
        )
