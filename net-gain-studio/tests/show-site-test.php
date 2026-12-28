<?php
/**
 * Unit checks for includes/class-show-site.php.
 *
 *     php net-gain-studio/tests/show-site-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );

$meta    = array( 9 => array( 'ng_is_test' => '1' ), 16 => array(), 20 => array() );
$options = array( 'ng_edsby_logo_id' => '7' );

function get_posts( $args ) { return array( 9, 16, 20 ); }
function get_post_meta( $id, $key, $single = false ) { global $meta; return isset( $meta[ $id ][ $key ] ) ? $meta[ $id ][ $key ] : ''; }
function update_post_meta( $id, $key, $value ) { global $meta; $meta[ $id ][ $key ] = is_string( $value ) ? stripslashes( $value ) : $value; }
function get_option( $name, $default = false ) { global $options; return isset( $options[ $name ] ) ? $options[ $name ] : $default; }
function wp_slash( $value ) { return addslashes( $value ); }
function esc_url_raw( $url ) { return preg_match( '#^https?://#', $url ) ? $url : ''; }
function sanitize_text_field( $value ) { return trim( strip_tags( $value ) ); }
class Net_Gain_CPT_Show { const POST_TYPE = 'ng_show'; }

require __DIR__ . '/../includes/class-show-site.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }

$S = 'Net_Gain_Show_Site';

check( 'pages without a show use the first show that is not a test', 16 === $S::default_show_id() );
check( 'an empty field gives the standard value', 'Visit' === $S::get( 'sponsor_button', 'Visit' ) );
check( 'the logo falls back to the older site-wide setting', 7 === $S::logo_id() );

$S::save( 16, array( 'sponsor_name' => ' <b>Acme</b> ', 'sponsor_url' => 'javascript:alert(1)', 'form_signup_id' => ' 99a46 ', 'form_signup_uid' => 'ab-12"', 'nope' => 'x', 'rss_url' => array( 'x' ) ), 41 );
check( 'text is cleaned', 'Acme' === $S::get( 'sponsor_name', 'Edsby' ) );
check( 'an address that is not a web address is not stored', 'https://x/' === $S::get( 'sponsor_url', 'https://x/' ) );
check( 'a form number keeps digits only', '9946' === $S::get( 'form_signup_id' ) );
check( 'unknown keys and non-text values are ignored', ! isset( $meta[16]['ng_site_nope'] ) && ! isset( $meta[16]['ng_site_rss_url'] ) );
check( 'the logo is stored on the show', 41 === $S::logo_id() );

$meta[16]['ng_site_spotify_url'] = 'https://spotify/kept';
$S::save( 16, array( 'sponsor_label' => 'With thanks to' ) );
check( 'a field that was not submitted is left as it is', 'https://spotify/kept' === $S::get( 'spotify_url' ) && 41 === $S::logo_id() );

check( 'a signup form needs both its number and its code', array( '9946', 'ab12' ) === $S::form( 'signup', '1', 'a' ) );
$meta[16]['ng_site_form_news_id'] = '55';
check( 'with only one of them, the standard pair is used', array( '1', 'a' ) === $S::form( 'news', '1', 'a' ) );
check( 'every stored key is listed', in_array( $S::LOGO, $S::meta_keys(), true ) && count( $S::meta_keys() ) === count( $S::FIELDS ) + 1 );

echo $fail ? "$fail FAILED\n" : "ALL PASSED\n";
