<?php
/**
 * Unit checks for includes/class-site-wording.php.
 *
 *     php net-gain-studio/tests/site-wording-test.php [theme-folder]      (prints PASS/FAIL lines, ends with ALL PASSED)
 *
 * With the theme's folder given, it also checks that every standard wording the theme passes is the one listed in the
 * plugin, and that the theme asks for every key listed (the topics pages are drawn by the plugin, so not those).
 */

define( 'ABSPATH', '/x/' );

$options = array();
$meta    = array();
$queried = 0;
function get_option( $name, $default = false ) { global $options; return isset( $options[ $name ] ) ? $options[ $name ] : $default; }
function get_post_meta( $id, $key, $single = false ) { global $meta; return isset( $meta[ $id ][ $key ] ) ? $meta[ $id ][ $key ] : ''; }
function get_queried_object_id() { global $queried; return $queried; }

require __DIR__ . '/../includes/class-site-wording.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }

$W      = 'Net_Gain_Site_Wording';
$fields = $W::fields();

$count = 0;
foreach ( array_merge( array_values( $W::shared_sections() ), array_values( $W::page_sections() ) ) as $section ) {
	$count += count( $section['fields'] );
}
check( 'no two sections share a field key', $count === count( $fields ) );
check( 'every field has a label, a known type and standard wording', count( array_filter( $fields, function ( $f ) { return '' !== $f['label'] && in_array( $f['type'], array( 'text', 'rich', 'url' ), true ) && '' !== $f['default']; } ) ) === count( $fields ) );
check( 'standard wording has no stray spaces or line breaks', ! array_filter( $fields, function ( $f ) { return trim( $f['default'] ) !== $f['default'] || preg_match( '/[\r\n\t]/', $f['default'] ); } ) );
check( 'plain wording holds characters, not tags or entities', ! array_filter( $fields, function ( $f ) { return 'text' === $f['type'] && preg_match( '/<[a-z\/]|&[#a-z0-9]+;/i', $f['default'] ); } ) );
check( 'web addresses are https', ! array_filter( $fields, function ( $f ) { return 'url' === $f['type'] && 0 !== strpos( $f['default'], 'https://' ) ; } ) );
check( 'K-12 keeps its non-breaking hyphen', ! array_filter( $fields, function ( $f ) { return false !== strpos( $f['default'], 'K-12' ); } ) && false !== strpos( $fields['edtech_heading']['default'], "K\xE2\x80\x9112" ) );
check( 'the public word is anchor', ! array_filter( $fields, function ( $f ) { return preg_match( '/\bhost(s|ed)?\b/i', $f['default'] ); } ) );
check( 'no email address is written in the class', ! preg_match( '/[a-z0-9._%+-]+@[a-z0-9-]+\.[a-z]{2,}/i', file_get_contents( __DIR__ . '/../includes/class-site-wording.php' ) ) );

// --- which wording a page carries ---------------------------------------------------
check( 'the front page carries the home wording whatever its slug', 'home' === $W::page_group( 'welcome-home', true ) );
check( 'pages are recognised by slug', 'about' === $W::page_group( 'about', false ) && 'episodes' === $W::page_group( 'episodes', false ) && 'topics' === $W::page_group( 'topics', false ) );
check( 'other pages carry none', '' === $W::page_group( 'privacy-policy', false ) && '' === $W::page_group( 'listen', false ) && '' === $W::page_group( 'home', false ) );
check( 'every page group has fields', count( array_filter( array_keys( $W::page_sections() ), function ( $g ) use ( $W ) { return (bool) $W::fields_for( $g ); } ) ) === count( $W::page_sections() ) );

// --- what is shown -------------------------------------------------------------------
check( 'nothing saved gives the standard wording', 'x' === $W::pick( array(), 'a', 'x' ) && 'x' === $W::pick( '', 'a', 'x' ) && 'x' === $W::pick( false, 'a', 'x' ) );
check( 'saved wording wins', 'y' === $W::pick( array( 'a' => 'y' ), 'a', 'x' ) );
check( 'an emptied box gives the standard wording', 'x' === $W::pick( array( 'a' => '   ' ), 'a', 'x' ) );
check( 'junk is ignored', 'x' === $W::pick( array( 'a' => array( 'y' ) ), 'a', 'x' ) );

// --- what is stored ------------------------------------------------------------------
$shared = $W::fields_for( '' );
$store  = $W::to_store( array( 'nav_about' => ' Who we are ', 'nav_contact' => $shared['nav_contact']['default'], 'nav_topics' => '  ', 'home_eyebrow' => 'x', 'nope' => 'x', 'nav_index' => array( 'x' ) ), $shared );
check( 'only changed wording of the right screen is stored, trimmed', $store === array( 'nav_about' => 'Who we are' ) );
$store = $W::to_store( array( 'nav_about' => '<b>About</b>', 'nav_contact' => 'Write', 'nav_topics' => $shared['nav_topics']['default'] ), $shared, function ( $v, $type ) { return strip_tags( $v ); } );
check( 'the sanitizer is applied, and wording that cleans back to the standard is not stored', $store === array( 'nav_contact' => 'Write' ) );
check( 'what was never changed is never sanitized into a change', array() === $W::to_store( array( 'sr_found_one' => $shared['sr_found_one']['default'] ), $shared, function () { return 'altered'; } ) );

// --- get() ---------------------------------------------------------------------------
check( 'an unknown key gives the fallback', 'f' === $W::get( 'no_such_key', 'f' ) );
$options[ $W::OPTION ] = array( 'nav_about' => 'Who we are' );
check( 'shared wording is read from the option', 'Who we are' === $W::get( 'nav_about' ) && $shared['nav_contact']['default'] === $W::get( 'nav_contact' ) );
$meta[75][ $W::META_KEY ] = array( 'about_heading' => 'Ours', 'nav_about' => 'ignored' );
$queried                  = 75;
check( 'page wording is read from the page being shown', 'Ours' === $W::get( 'about_heading' ) && 'Who we are' === $W::get( 'nav_about' ) );
$queried = 0;
check( 'with no page, page wording is the standard one', $fields['about_heading']['default'] === $W::get( 'about_heading' ) );

// --- the theme (optional) -----------------------------------------------------------
if ( ! empty( $argv[1] ) ) {
	$files = array_merge( glob( rtrim( $argv[1], '/' ) . '/*.php' ), glob( rtrim( $argv[1], '/' ) . '/inc/*.php' ) );
	$seen  = array();
	$wrong = array();
	foreach ( $files as $file ) {
		preg_match_all( "/\\bng_(?:word|text|rich)\\(\\s*'([a-z0-9_]+)',\\s*'((?:[^'\\\\]|\\\\.)*)'/", file_get_contents( $file ), $calls, PREG_SET_ORDER );
		foreach ( $calls as $call ) {
			$standard          = strtr( $call[2], array( "\\'" => "'", '\\\\' => '\\' ) );
			$seen[ $call[1] ]  = true;
			if ( ! isset( $fields[ $call[1] ] ) || $fields[ $call[1] ]['default'] !== $standard ) {
				$wrong[] = basename( $file ) . ': ' . $call[1];
			}
		}
	}
	$unused = array_filter( array_keys( array_diff_key( $fields, $seen ) ), function ( $k ) use ( $fields ) { return 'topics' !== $fields[ $k ]['page']; } );
	check( 'the theme passes the listed standard wording' . ( $wrong ? ' - ' . implode( ', ', $wrong ) : '' ), $seen && ! $wrong );
	check( 'the theme asks for every listed key' . ( $unused ? ' - ' . implode( ', ', $unused ) : '' ), ! $unused );
}

echo $fail ? "\n$fail FAILED\n" : "\nALL PASSED\n";
exit( $fail ? 1 : 0 );
