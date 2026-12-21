<?php
/**
 * Checks for includes/class-login-renewal.php. Needs WordPress; sessions are held in memory and no cookie is sent,
 * so no real login is touched.
 *
 *     wp eval-file net-gain-studio/tests/login-renewal-test.php      (ends with ALL PASSED)
 */

if ( ! class_exists( 'Net_Gain_Login_Renewal' ) ) {
	require __DIR__ . '/../includes/class-login-renewal.php';
}

class NG_Test_Sessions extends WP_Session_Tokens {
	public static $store = array();
	protected function get_sessions() { return self::$store; }
	protected function get_session( $verifier ) { return isset( self::$store[ $verifier ] ) ? self::$store[ $verifier ] : null; }
	protected function update_session( $verifier, $session = null ) {
		if ( $session ) { self::$store[ $verifier ] = $session; } else { unset( self::$store[ $verifier ] ); }
	}
	protected function destroy_other_sessions( $verifier ) {}
	protected function destroy_all_sessions() { self::$store = array(); }
	public static function drop_sessions() {}
}

add_filter( 'session_token_manager', function () { return 'NG_Test_Sessions'; } );
add_filter( 'send_auth_cookies', '__return_false' );
$issued = array();
add_action( 'set_logged_in_cookie', function ( $cookie ) use ( &$issued ) { $issued[] = $cookie; } );

$admins = get_users( array( 'role' => 'administrator', 'number' => 1, 'fields' => 'ID' ) );
$admin  = (int) $admins[0];
wp_set_current_user( $admin );

/** A session signed in $age days ago and lasting $length days, presented as the current login. */
$sign_in = function ( $age, $length ) use ( $admin ) {
	NG_Test_Sessions::$store = array();
	$manager = WP_Session_Tokens::get_instance( $admin );
	$token   = $manager->create( time() + DAY_IN_SECONDS );
	$session = $manager->get( $token );
	$session['login']      = time() - $age * DAY_IN_SECONDS;
	$session['expiration'] = $session['login'] + $length * DAY_IN_SECONDS;
	$manager->update( $token, $session );
	$_COOKIE[ LOGGED_IN_COOKIE ] = wp_generate_auth_cookie( $admin, time() + DAY_IN_SECONDS, 'logged_in', $token );
	return $token;
};
$expires_in_days = function ( $token ) use ( $admin ) {
	$session = WP_Session_Tokens::get_instance( $admin )->get( $token );
	return ( $session['expiration'] - time() ) / DAY_IN_SECONDS;
};

$results = array();

$token = $sign_in( 10, 14 );
Net_Gain_Login_Renewal::maybe_renew();
$parts = isset( $issued[0] ) ? explode( '|', $issued[0] ) : array();
$results['a remembered login with 4 days left gets 14 again'] = abs( $expires_in_days( $token ) - 14 ) < 0.01;
$results['the same session token is reissued']                = isset( $parts[2] ) && $parts[2] === $token;
$results['no extra session is created']                       = 1 === count( NG_Test_Sessions::$store );

$issued = array();
$token  = $sign_in( 3, 14 );
Net_Gain_Login_Renewal::maybe_renew();
$results['11 days left is left alone'] = abs( $expires_in_days( $token ) - 11 ) < 0.01 && ! $issued;

$token = $sign_in( 1, 2 );
Net_Gain_Login_Renewal::maybe_renew();
$results['a login without Remember Me is not extended'] = abs( $expires_in_days( $token ) - 1 ) < 0.01 && ! $issued;

$token = $sign_in( 10, 14 );
add_filter( 'wp_doing_ajax', '__return_true' );
Net_Gain_Login_Renewal::maybe_renew();
remove_filter( 'wp_doing_ajax', '__return_true' );
$results['a background request does not renew'] = abs( $expires_in_days( $token ) - 4 ) < 0.01 && ! $issued;

$token = $sign_in( 10, 14 );
$deny  = function ( $caps ) { $caps['manage_options'] = false; return $caps; };
add_filter( 'user_has_cap', $deny );
Net_Gain_Login_Renewal::maybe_renew();
remove_filter( 'user_has_cap', $deny );
$results['a non-administrator is not renewed'] = abs( $expires_in_days( $token ) - 4 ) < 0.01 && ! $issued;

$now = 1000000000;
$day = DAY_IN_SECONDS;
$results['an expired session is not revived'] = ! Net_Gain_Login_Renewal::is_due( array( 'login' => $now - 15 * $day, 'expiration' => $now - $day ), $now, 14 * $day );

$fail = 0;
foreach ( $results as $name => $ok ) {
	echo ( $ok ? 'PASS ' : 'FAIL ' ) . $name . "\n";
	$fail += $ok ? 0 : 1;
}
echo $fail ? "\n$fail FAILED\n" : "\nALL PASSED\n";
