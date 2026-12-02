"""
Environment configuration. Fails loudly and specifically on anything missing
rather than guessing or silently defaulting - per the project's own stated
discipline (SPEC.md Section 1 / CLAUDE.md): prefer failing loudly over
quietly proceeding on a bad assumption.
"""

import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass  # python-dotenv is a local-dev convenience; real deployments set real env vars.

REQUIRED_VARS = [
    "ANTHROPIC_API_KEY",
    "WP_BASE_URL",
    "WP_SERVICE_USERNAME",
    "WP_SERVICE_APP_PASSWORD",
    "CAPTIVATE_USER_ID",
    "CAPTIVATE_API_TOKEN",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "GOOGLE_CLOUD_PROJECT",
]


class ConfigError(RuntimeError):
    pass


def load_config():
    missing = [name for name in REQUIRED_VARS if not os.environ.get(name)]
    if missing:
        raise ConfigError(
            "Missing required environment variable(s): "
            + ", ".join(missing)
            + ". See pipeline/.env.example."
        )

    return {
        "ANTHROPIC_API_KEY": os.environ["ANTHROPIC_API_KEY"],
        "WP_BASE_URL": os.environ["WP_BASE_URL"].rstrip("/"),
        "WP_SERVICE_USERNAME": os.environ["WP_SERVICE_USERNAME"],
        "WP_SERVICE_APP_PASSWORD": os.environ["WP_SERVICE_APP_PASSWORD"],
        "CAPTIVATE_USER_ID": os.environ["CAPTIVATE_USER_ID"],
        "CAPTIVATE_API_TOKEN": os.environ["CAPTIVATE_API_TOKEN"],
        "GOOGLE_SERVICE_ACCOUNT_JSON": os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"],
        "GOOGLE_CLOUD_PROJECT": os.environ["GOOGLE_CLOUD_PROJECT"],
        "GOOGLE_CLOUD_LOCATION": os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"),
        "KIT_API_KEY": os.environ.get("KIT_API_KEY", ""),
        # YouTube chapters (audio_alignment.py): off until Cloud Speech-to-Text is switched on for the Google project and one
        # real episode's chapters have been checked by a person. "1" turns them on.
        # Per-story YouTube clips (youtube_clips.py): a comma-separated list of show ids that make them, empty for none. Needs chapters.
        "YOUTUBE_CLIPS_SHOWS": {int(x) for x in os.environ.get("YOUTUBE_CLIPS_SHOWS", "").replace(" ", "").split(",") if x.isdigit()},
        "YOUTUBE_CHAPTERS": os.environ.get("YOUTUBE_CHAPTERS", "").strip().lower() in ("1", "true", "yes", "on"),
        # LinkedIn: the app's id and secret are used only by linkedin_tools.py when someone signs in; the daily posting uses the
        # saved token (linkedin_token.py), never these.
        "LINKEDIN_CLIENT_ID": os.environ.get("LINKEDIN_CLIENT_ID", ""),
        "LINKEDIN_CLIENT_SECRET": os.environ.get("LINKEDIN_CLIENT_SECRET", ""),
        "LINKEDIN_REDIRECT_URI": os.environ.get("LINKEDIN_REDIRECT_URI", ""),
        "LINKEDIN_API_VERSION": os.environ.get("LINKEDIN_API_VERSION", "") or "202605",
        "SMTP_HOST": os.environ.get("SMTP_HOST", ""),
        "SMTP_PORT": int(os.environ.get("SMTP_PORT", "587")),
        "SMTP_USERNAME": os.environ.get("SMTP_USERNAME", ""),
        "SMTP_PASSWORD": os.environ.get("SMTP_PASSWORD", ""),
        "ALERT_FROM_EMAIL": os.environ.get("ALERT_FROM_EMAIL", ""),
        "ALERT_TO_EMAIL": os.environ.get("ALERT_TO_EMAIL", ""),
    }
