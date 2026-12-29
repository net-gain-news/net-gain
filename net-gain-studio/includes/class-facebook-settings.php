<?php
/**
 * A show's Facebook Page settings (2026-12-29).
 *
 * The pipeline posts each episode, with a link to the episode page, to the show's own Facebook Page. Which Page is a setting on
 * the show; the Page's posting token is a secret kept on the server by the pipeline and never stored here.
 *
 * Nothing is posted until "Post to Facebook" is switched on. Switching it on stamps `ng_facebook_since`; only episodes whose
 * website page went live after that moment are posted, so turning it on can never back-fill old episodes. The hashtags and the
 * sponsor line are the show's LinkedIn ones, so the two posts read alike.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Facebook_Settings {

	/** Pure: the Page ID from what was typed - digits only, else 0 ("not set"). Kept as a string: these IDs are long. */
	public static function sanitize_page_id( $raw ) {
		$raw = is_string( $raw ) || is_int( $raw ) ? trim( (string) $raw ) : '';
		return preg_match( '/^[1-9]\d{4,19}$/', $raw ) ? $raw : '';
	}

	/** Pure: the sponsor's Facebook Page address in its full https form, else ''. Only facebook.com addresses are kept. */
	public static function sanitize_sponsor_url( $raw ) {
		$raw = is_string( $raw ) ? trim( $raw ) : '';
		if ( ! preg_match( '~^(?:https?://)?(?:www\.|m\.)?facebook\.com/(profile\.php\?id=\d{5,20}|(?!profile\.php)[A-Za-z0-9.\-]{2,100})/?(?:[?&].*)?$~i', $raw, $match ) ) {
			return '';
		}
		return 'https://www.facebook.com/' . $match[1];
	}

	/** Pure: should this episode be posted? Same rule as the Kit email: on, and live after it was switched on. */
	public static function episode_is_eligible( array $settings, array $step_status ) {
		return Net_Gain_Kit_Settings::episode_is_eligible( $settings, $step_status );
	}

	/** The show's settings as the tick context hands them to the pipeline. */
	public static function for_show( $show_id ) {
		return array(
			'enabled' => (bool) get_post_meta( $show_id, 'ng_facebook_enabled', true ),
			'since'   => (string) get_post_meta( $show_id, 'ng_facebook_since', true ),
			'page_id' => self::sanitize_page_id( (string) get_post_meta( $show_id, 'ng_facebook_page_id', true ) ),
			'sponsor_url' => self::sanitize_sponsor_url( (string) get_post_meta( $show_id, 'ng_facebook_sponsor_url', true ) ),
		);
	}
}
