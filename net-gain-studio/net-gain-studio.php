<?php
/**
 * Plugin Name:       Net Gain Studio
 * Description:       Multi-tenant vertical newscast studio: data model and REST API for Verticals, Shows, Talent, and Episodes.
 * Version:           0.9.71
 * Requires at least: 6.0
 * Requires PHP:      7.4
 * Author:            Net Gain
 * License:           GPL-2.0-or-later
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Confirmed live on the real Canspace account (2026-09-09): Application
 * Password Basic Auth requests were failing with rest_forbidden even with
 * correct, non-revoked credentials and a verified-present Authorization
 * header on the wire (confirmed via curl -v) - consistent with the
 * well-known cPanel nginx-in-front-of-Apache gotcha where the Authorization
 * header is stripped before reaching PHP, but often survives renamed as
 * REDIRECT_HTTP_AUTHORIZATION. This restores it early, before any
 * authentication logic runs. A no-op on hosts that don't have this problem.
 */
if ( ! isset( $_SERVER['HTTP_AUTHORIZATION'] ) && isset( $_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ) ) {
	$_SERVER['HTTP_AUTHORIZATION'] = $_SERVER['REDIRECT_HTTP_AUTHORIZATION'];
}

define( 'NET_GAIN_VERSION', '0.9.71' );
define( 'NET_GAIN_PLUGIN_FILE', __FILE__ );
define( 'NET_GAIN_PLUGIN_DIR', plugin_dir_path( __FILE__ ) );

require_once NET_GAIN_PLUGIN_DIR . 'includes/helpers/class-step-status.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/helpers/class-dashboard-status.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/helpers/class-audio-guard.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-timezones.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-index-schedule.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-kit-settings.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-linkedin-settings.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-facebook-settings.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-roles.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-login-renewal.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-talent-assignments.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-secrets.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-cpt-vertical.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-cpt-show.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-cpt-episode.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-attachment-guard.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-guidelines.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-audio-replacement.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-photo-library.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-permissions.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-tick-context.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-show-actions.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-show-talent.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-episode-steps.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-audio-replacement.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-youtube-channel-guard.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-secrets.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-website-publish.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-signature-strip.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-page-slug.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-index-snapshot.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-photos.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-website-rewrite.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-aioseo-integration.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-anchor-profile.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-schema-output.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-news-schema.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-news-sitemap.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-latest-redirect.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-entities.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-internal-links.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-share.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-episode-content.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-episode-body.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-newscast-fields.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-show-tags.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/rest/class-rest-newscast.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-topic-pages.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-listen-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-site-wording.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-show-site.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-site-changes.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-announcement.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-signup-handoff.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-email-feed.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-public-surface.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-activator.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/class-deactivator.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-shows-list-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-edit-show-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-episodes-list-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-newscast-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-script-review-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-my-show-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-dashboard-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-photos-page.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-story-links-editor.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-admin-menu.php';
require_once NET_GAIN_PLUGIN_DIR . 'includes/admin/class-admin-actions.php';

// House text rule (K-12 uses a non-breaking hyphen, U+2011, in generated text - pipeline/text_rules.py): WordPress
// would percent-encode that character into ugly URL slugs, so turn it into an ordinary hyphen BEFORE core's own slug
// sanitizer (priority 10) runs. Titles keep the non-breaking hyphen; only slugs change.
add_filter(
	'sanitize_title',
	function ( $title ) {
		return str_replace( "\xE2\x80\x91", '-', $title );
	},
	5
);

// The Seriously Simple Podcasting plugin adds its own player, embed box and a direct link to the audio file to every episode's
// text; the theme hid it with CSS, but it was still in the page. Turn that placement off on the public site (the setting
// in the admin is left as it is).
foreach ( array( 'option_ss_podcasting_player_locations', 'default_option_ss_podcasting_player_locations' ) as $ng_ssp_hook ) {
	add_filter(
		$ng_ssp_hook,
		function ( $locations ) {
			return is_admin() ? $locations : array();
		}
	);
}
unset( $ng_ssp_hook );

register_activation_hook( __FILE__, array( 'Net_Gain_Activator', 'activate' ) );
register_deactivation_hook( __FILE__, array( 'Net_Gain_Deactivator', 'deactivate' ) );

add_action(
	'init',
	function () {
		Net_Gain_CPT_Vertical::register();
		Net_Gain_CPT_Show::register();
		Net_Gain_CPT_Episode::register();
		Net_Gain_Photo_Library::register();
		Net_Gain_Roles::maybe_upgrade();
	}
);

add_action(
	'rest_api_init',
	function () {
		( new Net_Gain_REST_Tick_Context() )->register_routes();
		( new Net_Gain_REST_Show_Actions() )->register_routes();
		( new Net_Gain_REST_Show_Talent() )->register_routes();
		( new Net_Gain_REST_Episode_Steps() )->register_routes();
		( new Net_Gain_REST_Audio_Replacement() )->register_routes();
		( new Net_Gain_REST_Secrets() )->register_routes();
		( new Net_Gain_REST_Website_Publish() )->register_routes();
		( new Net_Gain_REST_Signature_Strip() )->register_routes();
		( new Net_Gain_REST_Page_Slug() )->register_routes();
		( new Net_Gain_REST_Index_Snapshot() )->register_routes();
		( new Net_Gain_REST_Photos() )->register_routes();
		( new Net_Gain_REST_Newscast() )->register_routes();
	}
);

add_action( 'admin_menu', array( 'Net_Gain_Admin_Menu', 'register' ) );
add_action( 'admin_enqueue_scripts', array( 'Net_Gain_Admin_Menu', 'enqueue_assets' ) );
Net_Gain_Admin_Actions::register();
Net_Gain_Story_Links_Editor::register();
Net_Gain_Newscast_Page::register();
Net_Gain_Newscast_Fields::register();
Net_Gain_Show_Tags::register();

Net_Gain_Website_Rewrite::register();
Net_Gain_Attachment_Guard::register();
Net_Gain_Guidelines::register();
Net_Gain_AIOSEO_Integration::register();
Net_Gain_Anchor_Profile::register();
Net_Gain_Schema_Output::register();
Net_Gain_News_Schema::register();
Net_Gain_News_Sitemap::register();
Net_Gain_REST_Signature_Strip::register();
Net_Gain_Latest_Redirect::register();
Net_Gain_Entities::register();
Net_Gain_Internal_Links::register();
Net_Gain_Topic_Pages::register();
Net_Gain_Listen_Page::register();
Net_Gain_Site_Wording::register();
Net_Gain_Site_Changes::register();
Net_Gain_Announcement::register();
Net_Gain_Signup_Handoff::register();
Net_Gain_Email_Feed::register();
Net_Gain_Public_Surface::register();
Net_Gain_Login_Renewal::register();
