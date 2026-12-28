<?php
/**
 * Unit checks for includes/class-announcement.php.
 *
 *     php net-gain-studio/tests/announcement-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );
$GLOBALS['options'] = array();
$GLOBALS['touched'] = 0;
function get_option( $k, $d = false ) { return $GLOBALS['options'][ $k ] ?? $d; }
function update_option( $k, $v ) { $GLOBALS['options'][ $k ] = $v; return true; }
function esc_html( $v ) { return htmlspecialchars( (string) $v, ENT_QUOTES ); }
function esc_url( $v ) { return preg_match( '#^(https?://|/)#', (string) $v ) ? htmlspecialchars( (string) $v, ENT_QUOTES ) : ''; }
class Net_Gain_Site_Changes { public static function touch() { $GLOBALS['touched']++; } }
require __DIR__ . '/../includes/class-announcement.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }

$A = 'Net_Gain_Announcement';
check( 'Eastern winter time is read as UTC-5', gmmktime( 22, 0, 0, 1, 4, 2027 ) === $A::until_from( '2027-01-04', '17:00', 'America/New_York' ) );
check( 'Eastern summer time is read as UTC-4', gmmktime( 21, 0, 0, 7, 1, 2027 ) === $A::until_from( '2027-07-01', '17:00', 'America/New_York' ) );
check( 'a missing or unreal date or time gives no end', 0 === $A::until_from( '', '17:00', 'UTC' ) && 0 === $A::until_from( '2027-02-30', '10:00', 'UTC' ) && 0 === $A::until_from( '2027-01-04', '', 'UTC' ) );

check( 'nothing stored: empty, and nothing on the page', 'empty' === $A::state( $A::get(), time() ) && '' === $A::html() );
$live = array( 'message' => 'On a break <b>&</b> back soon.', 'link_url' => '', 'link_text' => '', 'until' => time() + 3600 );
$GLOBALS['options'][ $A::OPTION ] = $live;
$html = $A::html();
check( 'a live notice is on the page, escaped', false !== strpos( $html, 'On a break &lt;b&gt;&amp;&lt;/b&gt; back soon.' ) );
check( 'it is kept out of search descriptions and carries its end time', false !== strpos( $html, 'data-nosnippet data-ng-until="' . $live['until'] . '"' ) );
check( 'no link unless an address is given', false === strpos( $html, '<a ' ) );
$GLOBALS['options'][ $A::OPTION ]['link_url'] = 'https://netgain.news/about/';
check( 'a link without words gets standard words', false !== strpos( $A::html(), '<a href="https://netgain.news/about/">Read more</a>' ) );

$A::expire_if_due();
check( 'the job leaves a live notice alone', 0 === $GLOBALS['touched'] );
$GLOBALS['options'][ $A::OPTION ]['until'] = time() - 1;
check( 'past its end it is not on the page, before the job has run', '' === $A::html() );
$A::expire_if_due();
$A::expire_if_due();
check( 'the job clears the page copies once', 1 === $GLOBALS['touched'] );
check( 'the words are kept for next time', 'On a break <b>&</b> back soon.' === $A::get()['message'] );

check( 'taken down is not shown', 'down' === $A::state( array_merge( $A::get(), array( 'down' => true, 'until' => time() + 60 ) ), time() ) );
check( 'a message with no end time is not shown', 'no_end' === $A::state( array_merge( $A::get(), array( 'until' => 0 ) ), time() ) );

echo $fail ? "$fail FAILED\n" : "ALL PASSED\n";
exit( $fail ? 1 : 0 );
