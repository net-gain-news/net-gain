<?php
/**
 * Unit checks for Net_Gain_Facebook_Settings's pure rules and the facebook_posted step.
 *
 *     php net-gain-studio/tests/facebook-settings-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );
class WP_Error { public function __construct( $code = '', $message = '', $data = '' ) {} }
require __DIR__ . '/../includes/class-kit-settings.php';
require __DIR__ . '/../includes/class-facebook-settings.php';
require __DIR__ . '/../includes/helpers/class-step-status.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }

$F = 'Net_Gain_Facebook_Settings';

check( 'a long Page ID is kept whole, as text', $F::sanitize_page_id( ' 1569875392870425 ' ) === '1569875392870425' );
check( 'anything else is not set', $F::sanitize_page_id( '' ) === '' && $F::sanitize_page_id( null ) === '' && $F::sanitize_page_id( '12' ) === '' && $F::sanitize_page_id( 'https://www.facebook.com/profile.php?id=61597860047556' ) === '' && $F::sanitize_page_id( array( 1 ) ) === '' );

$U = function ( $raw ) use ( $F ) { return $F::sanitize_sponsor_url( $raw ); };
check( 'a sponsor address is kept in its full form', $U( 'facebook.com/edsby' ) === 'https://www.facebook.com/edsby' && $U( ' https://www.facebook.com/edsby/ ' ) === 'https://www.facebook.com/edsby' && $U( 'https://m.facebook.com/edsby?ref=x' ) === 'https://www.facebook.com/edsby' );
check( 'a numbered profile address keeps its number', $U( 'https://www.facebook.com/profile.php?id=61597860047556' ) === 'https://www.facebook.com/profile.php?id=61597860047556' );
check( 'other addresses and junk are dropped', $U( 'https://evil.test/facebook.com/edsby' ) === '' && $U( 'https://facebook.com.evil.test/edsby' ) === '' && $U( 'https://www.facebook.com/' ) === '' && $U( 'https://www.facebook.com/profile.php' ) === '' && $U( 'edsby' ) === '' && $U( null ) === '' );

$on   = array( 'enabled' => true, 'since' => '2026-11-20 09:00:00', 'page_id' => '1569875392870425' );
$live = function ( $at, $status = 'done' ) { return array( 'website_published' => array( 'status' => $status, 'at' => $at ) ); };
check( 'an episode live after switch-on is eligible', $F::episode_is_eligible( $on, $live( '2026-11-20 21:44:06' ) ) );
check( 'one live before switch-on is not (no back-fill)', ! $F::episode_is_eligible( $on, $live( '2026-11-19 21:44:06' ) ) );
check( 'with posting off, nothing is eligible', ! $F::episode_is_eligible( array( 'enabled' => false, 'since' => '2026-11-20 09:00:00' ), $live( '2026-11-20 21:44:06' ) ) );

check( 'facebook_posted is a step that needs only the website page', Net_Gain_Step_Status::is_valid_step( 'facebook_posted' ) && Net_Gain_Step_Status::PREREQUISITES['facebook_posted'] === array( 'website_published' ) );

echo $fail ? "$fail FAILED\n" : "ALL PASSED\n";
exit( $fail ? 1 : 0 );
