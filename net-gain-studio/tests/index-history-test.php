<?php
/**
 * Unit checks for includes/class-index-history.php.
 *
 *     php net-gain-studio/tests/index-history-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );
function esc_html( $s ) { return htmlspecialchars( $s, ENT_QUOTES ); }
function esc_attr( $s ) { return htmlspecialchars( $s, ENT_QUOTES ); }
function wp_kses_post( $s ) { return preg_replace( '#<script.*?</script>#s', '', $s ); }
function wpautop( $s ) { return '<p>' . $s . '</p>'; }

require __DIR__ . '/../includes/class-index-history.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }
function note( $id, $date, $added, $text = 'n' ) { return array( 'id' => $id, 'date' => $date, 'added' => $added, 'note' => $text ); }
$H = 'Net_Gain_Index_History';

check( 'only real dates pass', $H::valid_date( '2027-01-01' ) && ! $H::valid_date( '2027-02-30' ) && ! $H::valid_date( '1/1/2027' ) && ! $H::valid_date( '' ) );
$list = $H::ordered( array( note( 'a', '2026-10-01', 5 ), note( 'b', '2027-01-01', 1 ), note( 'c', '2027-01-01', 2 ), note( 'd', 'soon', 3 ), 'junk' ) );
check( 'newest change first, then newest note; unusable rows dropped', array( 'c', 'b', 'a' ) === array_column( $list, 'id' ) );
check( 'nothing stored is an empty list', array() === $H::ordered( '' ) );
$edited = $H::with( $list, note( 'a', '2027-03-01', 999, 'new' ) );
check( 'an edit replaces the note and keeps when it was first written', 3 === count( $edited ) && 'a' === $edited[0]['id'] && 5 === $edited[0]['added'] && 'new' === $edited[0]['note'] );
check( 'a new note is added', 4 === count( $H::with( $list, note( 'z', '2025-01-01', 9 ) ) ) );
check( 'a delete removes only that note', array( 'c', 'a' ) === array_column( $H::without( $list, 'b' ), 'id' ) );
check( 'a note is found by its id', 'a' === $H::find( $list, 'a' )['id'] && null === $H::find( $list, 'q' ) );

$html = $H::markup( array( note( 'a', '2027-01-01', 1, 'Added Acme<script>x()</script>' ) ), 'Index History', 'None' );
check( 'the fold starts closed', 0 === strpos( $html, '<details class="ng-history">' ) && false === strpos( $html, ' open' ) );
check( 'it carries the heading, the date and the note, without scripts', false !== strpos( $html, '>Index History</summary>' ) && false !== strpos( $html, 'Jan 1, 2027' ) && false !== strpos( $html, 'Added Acme' ) && false === strpos( $html, '<script' ) );
check( 'with no notes it says so', false !== strpos( $H::markup( array(), 'Index History', 'None yet' ), '<p>None yet</p>' ) );

echo $fail ? "\n$fail FAILED\n" : "\nALL PASSED\n";
exit( $fail ? 1 : 0 );
