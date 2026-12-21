<?php
/**
 * Keeps an administrator's "Remember Me" login from running out while it is still in use.
 *
 * The session token is kept, so forms and pages already open stay valid. Background requests do not count as use.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Login_Renewal {

	public static function register() {
		add_action( 'admin_init', array( __CLASS__, 'maybe_renew' ) );
	}

	/** Pure: true for a live "Remember Me" session with less than half of a fresh one left. */
	public static function is_due( $session, $now, $lifetime ) {
		if ( ! isset( $session['login'], $session['expiration'] ) ) {
			return false;
		}
		$remembered = ( $session['expiration'] - $session['login'] ) > 2 * DAY_IN_SECONDS;
		$left       = $session['expiration'] - $now;
		return $remembered && $left > 0 && $left < $lifetime / 2;
	}

	public static function maybe_renew() {
		if ( wp_doing_ajax() || headers_sent() || ! current_user_can( 'manage_options' ) ) {
			return;
		}
		$token = wp_get_session_token();
		if ( '' === $token ) {
			return;
		}
		$user_id  = get_current_user_id();
		$manager  = WP_Session_Tokens::get_instance( $user_id );
		$session  = $manager->get( $token );
		$lifetime = (int) apply_filters( 'auth_cookie_expiration', 14 * DAY_IN_SECONDS, $user_id, true );
		$now      = time();
		if ( ! $session || ! self::is_due( $session, $now, $lifetime ) ) {
			return;
		}
		$session['expiration'] = $now + $lifetime;
		$manager->update( $token, $session );
		wp_set_auth_cookie( $user_id, true, '', $token );
	}
}
