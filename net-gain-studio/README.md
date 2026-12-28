# Net Gain Studio (WordPress plugin)

Phases 1–7 of the Net Gain multi-tenant newscast studio build — see `../SPEC.md` and `../CLAUDE.md` for the full design. Phase 5 (Captivate publishing) is almost entirely on the Python side — see `../pipeline/README.md` — the one plugin change was adding a `finalized_at` timestamp to `ng_finalization` so scheduled-publish timing can be computed correctly. Phase 6 (website publishing) is the opposite: almost entirely this plugin, since it runs inside the same WordPress process as the audio file. Phase 7 (the operations dashboard) is PHP-only too — it's a pure read layer over data every prior phase already produces.

## What's here

**Phase 1 — data model + REST:**
- **Custom post types**: `ng_vertical`, `ng_show`, `ng_episode` — all `public => false`, all `show_in_rest => true`, each with its own `capability_type` so they're isolated from ordinary WordPress Posts. `ng_vertical` has `show_ui => true` (as of Phase 2) so it gets WordPress's native title+editor screen with no nav menu entry — no custom Vertical admin code exists or is needed.
- **Custom tables**: `wp_ng_talent_assignments` (talent↔show many-to-many + substitute date ranges) and `wp_ng_secrets` (encrypted per-show/global secrets, e.g. YouTube OAuth tokens).
- **Custom roles**: `ng_service` (the account Python authenticates as via a WordPress Application Password) and `ng_talent`.
- **REST routes**: default CPT REST for `ng_vertical`/`ng_show`/`ng_episode`, plus a custom `net-gain/v1` namespace for cross-entity operations (tick-loop context, manual-trigger actions, talent assignment, per-step status updates, audio upload, secrets).

**Phase 2 — Show setup admin screen:**
- A "Net Gain Studio" top-level admin menu (Shows list) plus a hidden Add/Edit Show page reached via links, not its own nav item.
- Implements every field in Spec Section 11: recording/publish schedule, the script-generation time with its own named time zone, and the publish time zone (both picked from named zones by `Net_Gain_Timezones`, blank = the WordPress site timezone; no fixed UTC offsets, so daylight/standard shifts are followed), lookback window, primary talent (writes to `wp_ng_talent_assignments`, not postmeta), branding-frame uploads (via core's `wp.media` picker — no build step), a guidelines page auto-seeded once from the chosen Vertical's content, and Show status.
- "Connect Captivate show" saves an ID via its own form/action. "Connect YouTube channel" is a **visibly disabled** control with a status readout — real OAuth is Phase 9, not faked here.
- Plain PHP-rendered pages + one vanilla-JS file (`assets/admin.js`) — no JS build tooling anywhere in this plugin.

**Phase 4 — Review, finalization & queue:**
- **Script review** (`class-script-review-page.php`): full-width final-script editor, AI draft behind a collapsed toggle, PHP `similar_text()` similarity check that marks a suspiciously-close save `degraded` rather than `done`.
- **"My Show"** (`class-my-show-page.php`) — the first talent-facing screen, gated by the talent-assignment relationship rather than a WordPress role. Audio upload via `wp.media` (filtered to audio) finalizes the episode on the spot (the upload is the publish decision; there is no countdown), and the background job in `pipeline/tick.py` publishes it on its next pass.
- **Episode detail/queue view** (`class-episode-detail-page.php`, reached via a new Episodes list per show): every deliverable with a direct action, plus the Section 8.3 manual triggers (Generate/Regenerate Script, Generate Images, Publish Captivate), prerequisite-aware disabling.
- **Two build-time corrections to the original spec text**, now reflected in `SPEC.md` itself: metadata generation is deferred until close to publish time rather than triggered at finalization (avoids wasted work on later-aborted episodes), and image generation no longer depends on metadata generation, so it stays manually triggerable at any time.

**Phase 6 — Website publishing + AIOSEO + schema:**
- `class-rest-website-publish.php`: creates the real public episode page at publish time — Seriously Simple Podcasting's own `podcast` post type, which we confirmed (from its actual source, not a guess) uses a single flat rewrite slug rather than nesting under its `series` taxonomy.
- `class-website-rewrite.php`: a custom `post_type_link` filter + `add_rewrite_rule()` that actually produces `/shows/{show-slug}/{episode-slug}/`, since Seriously Simple Podcasting doesn't do that nesting on its own.
- `class-aioseo-integration.php`: real AIOSEO hooks (`aioseo_description` filter, and `aioseo_save_post` — which the spec calls an "action" but AIOSEO's own docs call a filter). No `aioseo_title` filter exists (confirmed against AIOSEO's full documented hook list), so the SEO title goes through `aioseo_save_post`'s internal `Post` model instead — its exact property names are undocumented ("subject to change" per AIOSEO itself), so this needs live confirmation; see `PHASE_6_HANDOFF.md`.
- `class-schema-output.php`: hand-rolled `PodcastEpisode` JSON-LD via `wp_head`, per the spec's own instruction not to assume AIOSEO supports this schema type (confirmed it doesn't).
- `ng_service` gained `edit_posts`/`edit_pages`/`publish_posts`/`publish_pages`/`manage_categories` — needed because this phase creates real WordPress Posts, Pages, and taxonomy terms, none of which were covered by the plugin's own `ng_show`/`ng_episode` capability types.

**Phase 7 — Operations dashboard:**
- `class-dashboard-page.php` is now the default "Net Gain Studio" landing page — Shows management moved to its own visible "Shows" submenu instead of being the default. One day at a time, with prev/next navigation; every Active show gets a row even with no episode yet that day.
- `class-dashboard-status.php`: "queued" is computed at display time from data that already exists (`ng_step_status` + `ng_finalization` + the show's `publish_mode`) — nothing new is persisted for this. Tooltips are seeded from this project's own real incidents (e.g. the Captivate-failure tooltip literally says to check the raw response body first, per Section 1's actual lesson).
- Test shows (a new `ng_is_test` checkbox on the setup screen) render in a native `<details>`/`<summary>` disclosure, collapsed by default — Section 13's "turning triangle," with zero JS.

**Phase 8 — Image pipeline:**
- One AI-generated base image per episode (Gemini 2.5 Flash Image via Vertex AI), cropped to each of three output ratios rather than three independently generated images, so an episode looks like one consistent piece of art across Captivate/YouTube/website.
- `ng_service` gained `upload_files` (needed for `POST /wp/v2/media`), fixed via a generic version-check upgrade hook (`Net_Gain_Roles::maybe_upgrade()`, run on `init`) since `grant_capabilities()` previously only ever ran at plugin activation — the identical latent gap from Phase 6's capability grants is fixed by the same mechanism.
- Per-show fallback images (used if generation fails) and an optional duotone style treatment (two brand colors + a fixed grayscale/contrast/blend algorithm), both configurable on the show setup screen.
- Talent- and admin-facing review: three image thumbnails plus a "Regenerate Images" control on both the My Show page and the Episode Detail page.

**Phase 9 — YouTube publishing:**
- The real OAuth flow (`class-rest-secrets.php`): a studio-wide GCP OAuth client, `show_id` carried in the OAuth `state` parameter (not the redirect URI, which must be one static URL), and a short-lived `youtube-access-token` route so the refresh token and client secret never leave WordPress — Python only ever holds a ~1hr access token per tick.
- "Connect YouTube channel" on the show setup screen is now a real Connect/Disconnect flow, showing the connected channel's title/ID and a phone-verification indicator (`channels.list`'s `status.longUploadsStatus`, the best available proxy — YouTube requires phone verification before any programmatic thumbnail-setting, confirmed no exception).
- Two new non-secret show fields (`ng_youtube_channel_title`, `ng_youtube_phone_verified`) alongside the existing `ng_youtube_channel_id`, and three new episode fields (`ng_youtube_video_id`, `ng_youtube_upload_started_at`, `ng_youtube_thumbnail_error`) supporting the two-phase upload-then-verify flow the real processing delay requires (see `../pipeline/README.md`).
- Fixed a pre-existing bug in `class-rest-tick-context.php`'s `in_flight_episodes()`: `youtube_published` sitting at `pending` forever (since nothing had ever advanced it) meant *every* episode of *every* show had been staying "in flight" indefinitely and invisibly — now a show with no YouTube connection (a valid, expected state) is correctly treated as settled on that step.

## Setup required at install time

Add to `wp-config.php` before activating (needed for the secrets table to actually encrypt anything):

```php
define( 'NET_GAIN_ENCRYPTION_KEY', 'a long random string, generate once and never change' );
define( 'NET_GAIN_YOUTUBE_CLIENT_ID', 'the GCP OAuth client ID (apps.googleusercontent.com)' );
define( 'NET_GAIN_YOUTUBE_CLIENT_SECRET', 'the GCP OAuth client secret' );
```

The YouTube OAuth client is created once, studio-wide (never per-show — YouTube's API Terms of Service explicitly prohibit "sharding" quota across separate projects), in the same GCP project as Vertex AI. Its registered redirect URI must be exactly `{site_url}/wp-json/net-gain/v1/youtube-oauth-callback` (see `Net_Gain_REST_Secrets::callback_url()`) — see `PHASE_9_HANDOFF.md` for the full setup walkthrough, including the OAuth consent-screen verification question that gates how long a connected channel's refresh token survives.

After activation, create an Application Password for a user with the `ng_service` role — that's what the Python pipeline authenticates with.

## Deliberately not built yet

- Live Captivate validation at connect-time (Section 6.1's verification happens at episode-publish time, Phase 5) — the admin screen just saves the ID.

## Editing a newscast and the site's pages

- Each newscast has one screen (Newscast): headline, pictures, summaries, stories, markets, closing note and correction, tags, audio and publishing status. Saving changes only the fields that were changed; nothing else is rewritten, and later runs of the pipeline do not overwrite an edited field. Edits reach Captivate, YouTube and LinkedIn on the next pipeline pass. Emails already sent cannot change.
- The page's words are stored as fields (`ng_page_content`); the public page is drawn from them.
- Tags are per show (`ng_tag_{show id}`), managed with the standard WordPress tag box.
- Site pages (home, about, contact and so on) show editable text boxes on their page edit screens; an emptied box shows the standard wording again.
