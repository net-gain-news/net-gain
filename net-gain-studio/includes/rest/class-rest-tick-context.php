<?php
/**
 * GET /net-gain/v1/tick-context - the single call the Python tick loop makes
 * each pass (CLAUDE.md's architecture note). Returns every Active show with
 * its config, pending manual-trigger actions, today's effective talent, and
 * any in-flight episodes. Deciding *what's actually due* (schedules, queued
 * publish times) is the tick loop's own job (a later phase) - this endpoint
 * only reports state.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_REST_Tick_Context {

	public function register_routes() {
		register_rest_route(
			'net-gain/v1',
			'/tick-context',
			array(
				'methods'             => 'GET',
				'callback'            => array( $this, 'get_context' ),
				'permission_callback' => function () {
					return current_user_can( 'edit_ng_shows' );
				},
			)
		);
	}

	public function get_context( WP_REST_Request $request ) {
		$shows = get_posts(
			array(
				'post_type'      => Net_Gain_CPT_Show::POST_TYPE,
				'post_status'    => 'publish',
				'posts_per_page' => -1,
				'meta_key'       => 'ng_status',
				'meta_value'     => 'active',
			)
		);

		Net_Gain_Announcement::expire_if_due();    // before site_changed_at is read below, so this pass clears the page copies

		$result = array();
		foreach ( $shows as $show ) {
			$result[] = array(
				'id'                  => $show->ID,
				'name'                => $show->post_title,
				'slug'                => $show->post_name,
				'vertical_id'         => (int) get_post_meta( $show->ID, 'ng_vertical_id', true ),
				'recording_days'      => get_post_meta( $show->ID, 'ng_recording_days', true ),
				'target_time'         => get_post_meta( $show->ID, 'ng_target_time', true ),
				'script_timezone'     => Net_Gain_Timezones::script_zone( $show->ID ),
				// Kept only so a pipeline checkout older than 0.9.35 keeps firing at the right hour between the plugin and
				// pipeline deploys; the current pipeline ignores it. Remove once every checkout has been pulled.
				'recording_timezone'  => Net_Gain_Timezones::script_zone( $show->ID ),
				'site_timezone'       => Net_Gain_Timezones::site(),
				'lookback_days'       => (int) get_post_meta( $show->ID, 'ng_lookback_days', true ),
				'captivate_show_id'   => get_post_meta( $show->ID, 'ng_captivate_show_id', true ),
				'youtube_channel_id'  => get_post_meta( $show->ID, 'ng_youtube_channel_id', true ),
				'is_test'             => (bool) get_post_meta( $show->ID, 'ng_is_test', true ),
				'publish_mode'        => get_post_meta( $show->ID, 'ng_publish_mode', true ),
				'publish_time'        => get_post_meta( $show->ID, 'ng_publish_time', true ),
				'publish_timezone'    => Net_Gain_Timezones::publish_zone( $show->ID ),
				'pending_actions'     => get_post_meta( $show->ID, 'ng_pending_actions', true ),
				'index_sheet_url'     => get_post_meta( $show->ID, 'ng_index_sheet_url', true ),
				'index_last_refresh_date' => get_post_meta( $show->ID, 'ng_index_last_refresh_date', true ),
				'index_snapshot_time'     => Net_Gain_Index_Schedule::time( $show->ID ),
				'index_snapshot_timezone' => Net_Gain_Index_Schedule::zone( $show->ID ),
				'youtube_description_boilerplate' => get_post_meta( $show->ID, 'ng_youtube_description_boilerplate', true ),
				'youtube_hashtags'    => Net_Gain_LinkedIn_Settings::sanitize_hashtags( (string) get_post_meta( $show->ID, 'ng_youtube_hashtags', true ) ),
				'captivate_notes_footer' => get_post_meta( $show->ID, 'ng_captivate_notes_footer', true ),
				'retired_tickers'     => get_post_meta( $show->ID, 'ng_retired_tickers', true ),
				'kit'                 => Net_Gain_Kit_Settings::for_show( $show->ID, $show->post_name ),
				'linkedin'            => Net_Gain_LinkedIn_Settings::for_show( $show->ID ),
				'facebook'            => Net_Gain_Facebook_Settings::for_show( $show->ID ),
				'effective_talent_today' => Net_Gain_Talent_Assignments::get_effective_talent( $show->ID, wp_date( 'Y-m-d', null, new DateTimeZone( Net_Gain_Timezones::script_zone( $show->ID ) ) ) ),
				'in_flight_episodes'  => $this->in_flight_episodes( $show->ID ),
				// Separate from in_flight_episodes: a replaced episode is usually fully
				// published (settled), so it would never appear in that list.
				'audio_replacements'  => Net_Gain_Audio_Replacement::pending_for_show( $show->ID ),
				// Changes an editor made that still have to reach Captivate, YouTube or LinkedIn.
				'pending_updates'     => Net_Gain_REST_Newscast::pending_for_show( $show->ID ),
				'site_changed_at'     => Net_Gain_Site_Changes::last(),
			);
		}

		return rest_ensure_response( $result );
	}

	// Any episode where at least one of the 8 steps hasn't reached done/degraded/failed.
	/**
	 * Pure: the episode dates that a manual "run it again" request is still waiting on. A settled episode (every step
	 * done, degraded or failed) is normally not in flight, so a retry of a failed step - which is exactly when someone
	 * clicks it - would never be seen by the tick loop. Production 2026-10-13: a forced publish_youtube sat pending for
	 * 27 minutes because the episode's failed YouTube step had left it out of the list.
	 *
	 * @param array $actions The show's ng_pending_actions.
	 * @return array<string,bool> episode_date => true
	 */
	public static function pending_retry_dates( $actions ) {
		$retryable = array( 'generate_images', 'publish_captivate', 'publish_youtube', 'send_kit_email', 'post_linkedin', 'post_facebook' );
		$dates     = array();
		foreach ( (array) $actions as $action ) {
			if ( ! is_array( $action ) || 'pending' !== ( $action['status'] ?? '' ) || ! in_array( $action['action'] ?? '', $retryable, true ) ) {
				continue;
			}
			if ( ! empty( $action['episode_date'] ) ) {
				$dates[ (string) $action['episode_date'] ] = true;
			}
		}
		return $dates;
	}

	private function in_flight_episodes( $show_id ) {
		$episodes = get_posts(
			array(
				'post_type'      => Net_Gain_CPT_Episode::POST_TYPE,
				'post_status'    => 'publish',
				'post_parent'    => $show_id,
				'posts_per_page' => 200,
				'orderby'        => 'date',
				'order'          => 'DESC',
			)
		);

		// A show with no YouTube channel connected is a valid, expected state
		// (Section 6.3's connection is opt-in per show, not every show's) - without
		// this, youtube_published would sit at 'pending' forever for such a show
		// (nothing ever advances it), which is NOT in $settled below, so every one
		// of its episodes would stay "in flight" indefinitely and invisibly,
		// eventually crowding real work out of the 50-post cap above.
		$youtube_connected = Net_Gain_Secrets::exists( 'show', $show_id, 'youtube_oauth' );

		$retry_dates = self::pending_retry_dates( get_post_meta( $show_id, 'ng_pending_actions', true ) );
		$kit         = Net_Gain_Kit_Settings::for_show( $show_id );
		$linkedin    = Net_Gain_LinkedIn_Settings::for_show( $show_id );
		$facebook    = Net_Gain_Facebook_Settings::for_show( $show_id );

		$in_flight = array();
		foreach ( $episodes as $episode ) {
			$step_status = get_post_meta( $episode->ID, 'ng_step_status', true );
			$settled     = array( 'done', 'degraded', 'failed' );
			$complete    = true;
			foreach ( Net_Gain_Step_Status::STEPS as $step ) {
				if ( 'youtube_published' === $step && ! $youtube_connected ) {
					continue;
				}
				// The Kit email only counts for an episode that is meant to get one: sending is on and the episode went live after it
				// was switched on. Every older episode would otherwise stay "in flight" for ever, waiting for an email it will never get.
				if ( 'kit_emailed' === $step && ! Net_Gain_Kit_Settings::episode_is_eligible( $kit, is_array( $step_status ) ? $step_status : array() ) ) {
					continue;
				}
				// Likewise the LinkedIn post: only an episode that went live after posting was switched on is waiting for one.
				if ( 'linkedin_posted' === $step && ! Net_Gain_LinkedIn_Settings::episode_is_eligible( $linkedin, is_array( $step_status ) ? $step_status : array() ) ) {
					continue;
				}
				if ( 'facebook_posted' === $step && ! Net_Gain_Facebook_Settings::episode_is_eligible( $facebook, is_array( $step_status ) ? $step_status : array() ) ) {
					continue;
				}
				$status = isset( $step_status[ $step ]['status'] ) ? $step_status[ $step ]['status'] : 'pending';
				if ( ! in_array( $status, $settled, true ) ) {
					$complete = false;
					break;
				}
			}
			if ( $complete && empty( $retry_dates[ (string) get_post_meta( $episode->ID, 'ng_episode_date', true ) ] ) ) {
				continue;
			}

			$in_flight[] = array(
				'id'           => $episode->ID,
				'episode_date' => get_post_meta( $episode->ID, 'ng_episode_date', true ),
				'step_status'  => $step_status,
				'finalization' => get_post_meta( $episode->ID, 'ng_finalization', true ),
			);
		}

		return $in_flight;
	}
}
