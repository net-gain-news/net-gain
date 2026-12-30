<?php
/**
 * admin_post handlers for the Show setup screen and the
 * YouTube connection, which is its own OAuth round trip.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Admin_Actions {

	public static function register() {
		add_action( 'admin_post_ng_save_show', array( __CLASS__, 'save_show' ) );
		add_action( 'admin_post_ng_connect_youtube', array( __CLASS__, 'connect_youtube' ) );
		add_action( 'admin_post_ng_disconnect_youtube', array( __CLASS__, 'disconnect_youtube' ) );
		add_action( 'admin_post_ng_save_script_review', array( __CLASS__, 'save_script_review' ) );
		add_action( 'admin_post_ng_enqueue_action', array( __CLASS__, 'enqueue_action' ) );
	}

	public static function save_show() {
		if ( ! current_user_can( Net_Gain_Admin_Menu::CAPABILITY ) ) {
			wp_die( 'You do not have permission to do this.' );
		}
		check_admin_referer( 'ng_save_show', 'ng_save_show_nonce' );

		$show_id = isset( $_POST['show_id'] ) ? (int) $_POST['show_id'] : 0;
		$is_new  = 0 === $show_id;

		$postarr = array(
			'post_type'   => Net_Gain_CPT_Show::POST_TYPE,
			'post_status' => 'publish',
			'post_title'  => sanitize_text_field( wp_unslash( $_POST['ng_title'] ?? '' ) ),
			'post_name'   => sanitize_title( wp_unslash( $_POST['ng_slug'] ?? '' ) ),
		);

		if ( $is_new ) {
			$result  = wp_insert_post( $postarr, true );
			$show_id = is_wp_error( $result ) ? 0 : $result;
		} else {
			$postarr['ID'] = $show_id;
			$result        = wp_update_post( $postarr, true );
		}

		if ( is_wp_error( $result ) || ! $show_id ) {
			wp_die( 'Could not save show: ' . ( is_wp_error( $result ) ? esc_html( $result->get_error_message() ) : 'unknown error' ) );
		}

		self::save_meta( $show_id, $is_new );

		// Guidelines are edited inline on this screen (2026-09-24 - replaced the
		// separate Gutenberg page-edit link, which forced a per-paragraph block
		// workflow for what's really just a long prose document). The underlying
		// storage is still the same ng_guidelines_page_id WordPress page - only
		// the editing surface moved, so nothing downstream (script_generation.py's
		// get_page_content() call, the website-publish REST route) needs to change.
		if ( ! $is_new ) {
			$guidelines_page_id = (int) get_post_meta( $show_id, 'ng_guidelines_page_id', true );
			if ( $guidelines_page_id && isset( $_POST['ng_guidelines_content'] ) ) {
				// post_status/_ng_is_guidelines_page are re-asserted on every save, not
				// just at creation (2026-09-24) - self-heals any show whose guidelines
				// page was seeded before this page was made private/noindexed, without
				// a separate one-off migration script.
				wp_update_post(
					array(
						'ID'           => $guidelines_page_id,
						'post_status'  => 'private',
						'post_content' => wp_kses_post( wp_unslash( $_POST['ng_guidelines_content'] ) ),
					)
				);
				update_post_meta( $guidelines_page_id, '_ng_is_guidelines_page', true );
			}
		}

		$primary_talent_id = isset( $_POST['ng_primary_talent'] ) ? (int) $_POST['ng_primary_talent'] : 0;
		if ( $primary_talent_id ) {
			Net_Gain_Talent_Assignments::set_primary( $show_id, $primary_talent_id );
		}

		if ( $is_new ) {
			$vertical_id = (int) get_post_meta( $show_id, 'ng_vertical_id', true );
			Net_Gain_Guidelines::seed_page_for_show( $show_id, $vertical_id );
		}

		wp_safe_redirect(
			add_query_arg(
				array(
					'page'      => Net_Gain_Admin_Menu::EDIT_SLUG,
					'show_id'   => $show_id,
					'ng_notice' => 'saved',
					'tab'       => sanitize_key( $_POST['ng_tab'] ?? '' ),
				),
				admin_url( 'admin.php' )
			)
		);
		exit;
	}

	private static function save_meta( $show_id, $is_new ) {
		// Vertical is set once at creation and never overwritten afterward (Section 4.1's
		// prospective-only-changes principle - the field is disabled in the UI on edit,
		// but we also refuse it server-side rather than trusting a hidden input alone).
		if ( $is_new ) {
			update_post_meta( $show_id, 'ng_vertical_id', (int) ( $_POST['ng_vertical_id'] ?? 0 ) );
		}

		$recording_days = isset( $_POST['ng_recording_days'] ) ? array_map( 'sanitize_key', wp_unslash( (array) $_POST['ng_recording_days'] ) ) : array();
		update_post_meta( $show_id, 'ng_recording_days', $recording_days );

		update_post_meta( $show_id, 'ng_target_time', sanitize_text_field( wp_unslash( $_POST['ng_target_time'] ?? '' ) ) );
		update_post_meta( $show_id, 'ng_script_timezone', Net_Gain_Timezones::sanitize( wp_unslash( $_POST['ng_script_timezone'] ?? '' ) ) );
		if ( isset( $_POST['ng_index_sheet_url'] ) ) {
			update_post_meta( $show_id, 'ng_index_sheet_url', trim( sanitize_text_field( wp_unslash( $_POST['ng_index_sheet_url'] ) ) ) );
		}
		update_post_meta( $show_id, 'ng_index_snapshot_time', Net_Gain_Index_Schedule::sanitize_time( sanitize_text_field( wp_unslash( $_POST['ng_index_snapshot_time'] ?? '' ) ) ) );
		update_post_meta( $show_id, 'ng_index_snapshot_timezone', Net_Gain_Index_Schedule::sanitize_zone( wp_unslash( $_POST['ng_index_snapshot_timezone'] ?? '' ) ) );
		update_post_meta( $show_id, 'ng_lookback_days', max( 1, (int) ( $_POST['ng_lookback_days'] ?? 30 ) ) );

		$publish_mode = ( 'scheduled' === ( $_POST['ng_publish_mode'] ?? '' ) ) ? 'scheduled' : 'immediate';
		update_post_meta( $show_id, 'ng_publish_mode', $publish_mode );
		update_post_meta( $show_id, 'ng_publish_time', sanitize_text_field( wp_unslash( $_POST['ng_publish_time'] ?? '' ) ) );
		update_post_meta( $show_id, 'ng_publish_timezone', Net_Gain_Timezones::sanitize( wp_unslash( $_POST['ng_publish_timezone'] ?? '' ) ) );

		foreach ( array( 'ng_frame_square_id', 'ng_frame_16x9_id', 'ng_frame_1200x630_id' ) as $frame_key ) {
			update_post_meta( $show_id, $frame_key, (int) ( $_POST[ $frame_key ] ?? 0 ) );
		}

		$posted_mode = $_POST['ng_image_mode'] ?? '';
		$image_mode  = in_array( $posted_mode, array( 'cards', 'photos' ), true ) ? $posted_mode : 'ai';
		update_post_meta( $show_id, 'ng_image_mode', $image_mode );
		update_post_meta( $show_id, 'ng_photo_cooldown_days', max( 1, min( 730, (int) ( $_POST['ng_photo_cooldown_days'] ?? 90 ) ) ) );
		$caption = $_POST['ng_photo_caption'] ?? 'none';
		update_post_meta( $show_id, 'ng_photo_caption', in_array( $caption, array( 'topic', 'date', 'none' ), true ) ? $caption : 'none' );

		$image_style = ( 'duotone' === ( $_POST['ng_image_style'] ?? '' ) ) ? 'duotone' : 'none';
		update_post_meta( $show_id, 'ng_image_style', $image_style );
		update_post_meta( $show_id, 'ng_duotone_shadow_color', sanitize_hex_color( wp_unslash( $_POST['ng_duotone_shadow_color'] ?? '' ) ) ?: '' );
		update_post_meta( $show_id, 'ng_duotone_highlight_color', sanitize_hex_color( wp_unslash( $_POST['ng_duotone_highlight_color'] ?? '' ) ) ?: '' );

		$status = sanitize_key( $_POST['ng_status'] ?? 'active' );
		if ( ! in_array( $status, array( 'active', 'paused', 'concluded' ), true ) ) {
			$status = 'active';
		}
		update_post_meta( $show_id, 'ng_status', $status );

		update_post_meta( $show_id, 'ng_is_test', ! empty( $_POST['ng_is_test'] ) );

		update_post_meta( $show_id, 'ng_retired_tickers', sanitize_textarea_field( wp_unslash( $_POST['ng_retired_tickers'] ?? '' ) ) );
		update_post_meta(
			$show_id,
			'ng_youtube_description_boilerplate',
			sanitize_textarea_field( wp_unslash( $_POST['ng_youtube_description_boilerplate'] ?? '' ) )
		);
		update_post_meta( $show_id, 'ng_youtube_hashtags', implode( ' ', Net_Gain_LinkedIn_Settings::sanitize_hashtags( sanitize_text_field( wp_unslash( $_POST['ng_youtube_hashtags'] ?? '' ) ) ) ) );

		update_post_meta(
			$show_id,
			'ng_captivate_notes_footer',
			wp_kses( wp_unslash( $_POST['ng_captivate_notes_footer'] ?? '' ), array( 'p' => array(), 'a' => array( 'href' => array(), 'rel' => array() ), 'strong' => array(), 'em' => array(), 'br' => array() ) )
		);

		// Email through Kit (includes/class-kit-settings.php). Switching it on stamps ng_kit_since so only episodes published from now on
		// are emailed; switching it off clears the stamp, so turning it on again later starts fresh rather than catching up.
		$kit_on  = ! empty( $_POST['ng_kit_enabled'] );
		$kit_was = (bool) get_post_meta( $show_id, 'ng_kit_enabled', true );
		update_post_meta( $show_id, 'ng_kit_enabled', $kit_on );
		if ( ! $kit_on ) {
			update_post_meta( $show_id, 'ng_kit_since', '' );
		} elseif ( ! $kit_was || '' === (string) get_post_meta( $show_id, 'ng_kit_since', true ) ) {
			update_post_meta( $show_id, 'ng_kit_since', current_time( 'mysql' ) );
		}
		foreach ( array( 'ng_kit_daily_tag_id', 'ng_kit_daily_template_id', 'ng_kit_weekly_tag_id', 'ng_kit_weekly_template_id' ) as $kit_id_key ) {
			update_post_meta( $show_id, $kit_id_key, Net_Gain_Kit_Settings::sanitize_id( wp_unslash( $_POST[ $kit_id_key ] ?? '' ) ) );
		}
		update_post_meta( $show_id, 'ng_kit_from_email', sanitize_email( wp_unslash( $_POST['ng_kit_from_email'] ?? '' ) ) );
		update_post_meta( $show_id, 'ng_kit_weekly_day', Net_Gain_Kit_Settings::sanitize_day( wp_unslash( $_POST['ng_kit_weekly_day'] ?? '' ) ) );
		update_post_meta( $show_id, 'ng_kit_weekly_time', Net_Gain_Kit_Settings::sanitize_time( wp_unslash( $_POST['ng_kit_weekly_time'] ?? '' ) ) );
		update_post_meta( $show_id, 'ng_kit_weekly_subject', sanitize_text_field( wp_unslash( $_POST['ng_kit_weekly_subject'] ?? '' ) ) );
		update_post_meta( $show_id, 'ng_kit_weekly_timezone', Net_Gain_Timezones::sanitize( wp_unslash( $_POST['ng_kit_weekly_timezone'] ?? '' ) ) );

		// Post to LinkedIn (includes/class-linkedin-settings.php). Same rule as Kit: switching it on stamps ng_linkedin_since so only episodes
		// published from now on are posted; switching it off clears the stamp, so turning it on again starts fresh rather than catching up.
		$li_on  = ! empty( $_POST['ng_linkedin_enabled'] );
		$li_was = (bool) get_post_meta( $show_id, 'ng_linkedin_enabled', true );
		update_post_meta( $show_id, 'ng_linkedin_enabled', $li_on );
		if ( ! $li_on ) {
			update_post_meta( $show_id, 'ng_linkedin_since', '' );
		} elseif ( ! $li_was || '' === (string) get_post_meta( $show_id, 'ng_linkedin_since', true ) ) {
			update_post_meta( $show_id, 'ng_linkedin_since', current_time( 'mysql' ) );
		}
		update_post_meta( $show_id, 'ng_linkedin_page_id', Net_Gain_LinkedIn_Settings::sanitize_page_id( sanitize_text_field( wp_unslash( $_POST['ng_linkedin_page_id'] ?? '' ) ) ) );
		update_post_meta( $show_id, 'ng_linkedin_hashtags', implode( ' ', Net_Gain_LinkedIn_Settings::sanitize_hashtags( sanitize_text_field( wp_unslash( $_POST['ng_linkedin_hashtags'] ?? '' ) ) ) ) );
		update_post_meta( $show_id, 'ng_linkedin_sponsor_line', Net_Gain_LinkedIn_Settings::sanitize_sponsor_line( sanitize_text_field( wp_unslash( $_POST['ng_linkedin_sponsor_line'] ?? '' ) ) ) );
		update_post_meta( $show_id, 'ng_linkedin_sponsor_name', Net_Gain_LinkedIn_Settings::sanitize_sponsor_name( sanitize_text_field( wp_unslash( $_POST['ng_linkedin_sponsor_name'] ?? '' ) ) ) );
		update_post_meta( $show_id, 'ng_linkedin_sponsor_page_id', Net_Gain_LinkedIn_Settings::sanitize_page_id( sanitize_text_field( wp_unslash( $_POST['ng_linkedin_sponsor_page_id'] ?? '' ) ) ) );

		// Post to Facebook (includes/class-facebook-settings.php): the same switch-on stamp as LinkedIn.
		$fb_on  = ! empty( $_POST['ng_facebook_enabled'] );
		$fb_was = (bool) get_post_meta( $show_id, 'ng_facebook_enabled', true );
		update_post_meta( $show_id, 'ng_facebook_enabled', $fb_on );
		if ( ! $fb_on ) {
			update_post_meta( $show_id, 'ng_facebook_since', '' );
		} elseif ( ! $fb_was || '' === (string) get_post_meta( $show_id, 'ng_facebook_since', true ) ) {
			update_post_meta( $show_id, 'ng_facebook_since', current_time( 'mysql' ) );
		}
		update_post_meta( $show_id, 'ng_facebook_page_id', Net_Gain_Facebook_Settings::sanitize_page_id( sanitize_text_field( wp_unslash( $_POST['ng_facebook_page_id'] ?? '' ) ) ) );

		update_post_meta( $show_id, 'ng_facebook_sponsor_url', Net_Gain_Facebook_Settings::sanitize_sponsor_url( sanitize_text_field( wp_unslash( $_POST['ng_facebook_sponsor_url'] ?? '' ) ) ) );

		if ( isset( $_POST['ng_captivate_show_id'] ) ) {
			update_post_meta( $show_id, 'ng_captivate_show_id', sanitize_text_field( wp_unslash( $_POST['ng_captivate_show_id'] ) ) );
		}

		Net_Gain_Show_Site::save(
			$show_id,
			isset( $_POST['ng_site'] ) && is_array( $_POST['ng_site'] ) ? wp_unslash( $_POST['ng_site'] ) : array(), // phpcs:ignore WordPress.Security -- cleaned field by field
			isset( $_POST[ Net_Gain_Show_Site::LOGO ] ) ? (int) $_POST[ Net_Gain_Show_Site::LOGO ] : null
		);
		Net_Gain_Site_Changes::touch();   // the sponsor and listen links are on visitors' pages
	}

	/**
	 * Starts the real YouTube OAuth flow (Spec Section 6.3). Reached as a plain
	 * browser link (GET, not a POST form) since all it does is redirect on to
	 * Google - nonce travels as the default _wpnonce query arg via
	 * wp_nonce_url(), matching check_admin_referer()'s default. show_id rides
	 * in the OAuth `state` param (see class-rest-secrets.php::oauth_callback())
	 * since Google's redirect_uri must be one static, studio-wide URL.
	 */
	public static function connect_youtube() {
		if ( ! current_user_can( Net_Gain_Admin_Menu::CAPABILITY ) ) {
			wp_die( 'You do not have permission to do this.' );
		}
		check_admin_referer( 'ng_connect_youtube' );

		$show_id = isset( $_GET['show_id'] ) ? (int) $_GET['show_id'] : 0;
		if ( ! $show_id || Net_Gain_CPT_Show::POST_TYPE !== get_post_type( $show_id ) ) {
			wp_die( 'Show not found.' );
		}
		if ( ! defined( 'NET_GAIN_YOUTUBE_CLIENT_ID' ) || ! NET_GAIN_YOUTUBE_CLIENT_ID ) {
			wp_die( 'YouTube is not configured yet - NET_GAIN_YOUTUBE_CLIENT_ID is not defined in wp-config.php. This needs a human operator to set up a GCP OAuth client before any show can connect.' );
		}

		$state = wp_generate_password( 32, false );
		set_transient(
			'ng_youtube_oauth_state_' . $state,
			array( 'show_id' => $show_id, 'user_id' => get_current_user_id() ),
			15 * MINUTE_IN_SECONDS
		);

		$auth_url = add_query_arg(
			array(
				'client_id'              => NET_GAIN_YOUTUBE_CLIENT_ID,
				'redirect_uri'           => Net_Gain_REST_Secrets::callback_url(),
				'response_type'          => 'code',
				// Both youtube.upload (videos.insert) and youtube.force-ssl
				// (thumbnails.set) - FLAG: verify these are the correct/minimal
				// scopes for thumbnails.set against live docs before the first
				// real consent screen; changing scopes later forces every
				// already-connected channel to re-consent.
				'scope'                  => 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl',
				// Both required to reliably get a refresh token back, not just
				// an access token.
				'access_type'            => 'offline',
				// 'consent' alone silently skips Google's Brand Account channel
				// picker and locks the connection to the account's personal
				// channel - confirmed live 2026-09-28 (connected "Dallas Kachan"
				// instead of the intended show channel, with no picker ever
				// shown, out of 4+ channels on the account). Adding
				// select_account forces the account chooser, which chains into
				// the channel picker specifically when YouTube scopes are
				// requested - documented fix, not a guess (postiz-app #1238,
				// confirmed by hand 2026-09-23).
				'prompt'                 => 'consent select_account',
				'include_granted_scopes' => 'true',
				'state'                  => $state,
			),
			'https://accounts.google.com/o/oauth2/v2/auth'
		);

		wp_redirect( $auth_url );
		exit;
	}

	public static function disconnect_youtube() {
		if ( ! current_user_can( Net_Gain_Admin_Menu::CAPABILITY ) ) {
			wp_die( 'You do not have permission to do this.' );
		}
		check_admin_referer( 'ng_disconnect_youtube' );

		$show_id = isset( $_GET['show_id'] ) ? (int) $_GET['show_id'] : 0;
		if ( ! $show_id || Net_Gain_CPT_Show::POST_TYPE !== get_post_type( $show_id ) ) {
			wp_die( 'Show not found.' );
		}

		Net_Gain_Secrets::delete( 'show', $show_id, Net_Gain_REST_Secrets::SECRET_KEY );
		update_post_meta( $show_id, 'ng_youtube_channel_id', '' );
		update_post_meta( $show_id, 'ng_youtube_channel_title', '' );
		update_post_meta( $show_id, 'ng_youtube_phone_verified', '' );

		wp_safe_redirect(
			add_query_arg(
				array(
					'page'      => Net_Gain_Admin_Menu::EDIT_SLUG,
					'show_id'   => $show_id,
					'ng_notice' => 'youtube_disconnected',
				),
				admin_url( 'admin.php' )
			)
		);
		exit;
	}

	/**
	 * Similarity check (Spec Section 5.2): a suspiciously-close-to-identical
	 * final vs. draft is flagged (Amber/degraded), never blocked - a
	 * legitimate zero-edit day is possible.
	 */
	public static function save_script_review() {
		check_admin_referer( 'ng_save_script_review', 'ng_save_script_review_nonce' );

		$episode_id = isset( $_POST['episode_id'] ) ? (int) $_POST['episode_id'] : 0;
		if ( ! $episode_id || Net_Gain_CPT_Episode::POST_TYPE !== get_post_type( $episode_id ) ) {
			wp_die( 'Episode not found.' );
		}
		if ( ! Net_Gain_REST_Permissions::can_act_on_episode_finalization( $episode_id ) ) {
			wp_die( 'You do not have permission to review this episode.' );
		}

		$final = sanitize_textarea_field( wp_unslash( $_POST['script_final'] ?? '' ) );
		$draft = get_post_meta( $episode_id, 'ng_script_draft', true );

		similar_text( $draft, $final, $similarity_percent );
		$changed_percent = round( 100 - $similarity_percent );
		$is_suspicious    = $changed_percent < 8; // less than 8% changed - tunable.

		$status = $is_suspicious ? 'degraded' : 'done';
		$note   = "{$changed_percent}% changed from the AI draft";

		$step_status = get_post_meta( $episode_id, 'ng_step_status', true );
		$step_status = is_array( $step_status ) ? $step_status : Net_Gain_Step_Status::default_status();

		$result = Net_Gain_Step_Status::apply_update( $step_status, 'script_reviewed', $status, $note );
		if ( is_wp_error( $result ) ) {
			wp_die( esc_html( $result->get_error_message() ) );
		}

		update_post_meta( $episode_id, 'ng_script_final', $final );
		update_post_meta( $episode_id, 'ng_step_status', $result );

		wp_safe_redirect(
			add_query_arg(
				array(
					'page'       => Net_Gain_Script_Review_Page::SLUG,
					'episode_id' => $episode_id,
					'ng_notice'  => 'saved',
				),
				admin_url( 'admin.php' )
			)
		);
		exit;
	}

	/** Manual step triggers (Spec Section 8.3) - just enqueues; the tick loop does the work. */
	public static function enqueue_action() {
		if ( ! current_user_can( Net_Gain_Admin_Menu::CAPABILITY ) ) {
			wp_die( 'You do not have permission to do this.' );
		}
		check_admin_referer( 'ng_enqueue_action', 'ng_enqueue_action_nonce' );

		$show_id = isset( $_POST['show_id'] ) ? (int) $_POST['show_id'] : 0;
		$action  = sanitize_key( $_POST['episode_action'] ?? '' );

		if ( ! $show_id || ! in_array( $action, Net_Gain_REST_Show_Actions::ALLOWED_ACTIONS, true ) ) {
			wp_die( 'Invalid request.' );
		}

		$entry = array(
			'id'           => wp_generate_uuid4(),
			'action'       => $action,
			'episode_date' => sanitize_text_field( wp_unslash( $_POST['episode_date'] ?? current_time( 'Y-m-d' ) ) ),
			'requested_at' => current_time( 'mysql' ),
			'requested_by' => get_current_user_id(),
			'status'       => 'pending',
			'force'        => ! empty( $_POST['force'] ),
		);

		$pending   = get_post_meta( $show_id, 'ng_pending_actions', true );
		$pending   = is_array( $pending ) ? $pending : array();
		$pending[] = $entry;
		update_post_meta( $show_id, 'ng_pending_actions', $pending );

		$redirect = wp_get_referer() ?: admin_url( 'admin.php?page=' . Net_Gain_Admin_Menu::LIST_SLUG );
		wp_safe_redirect( add_query_arg( 'ng_notice', 'action_queued', $redirect ) );
		exit;
	}
}
