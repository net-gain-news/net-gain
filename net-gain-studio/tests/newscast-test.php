<?php
/**
 * Unit checks for the stored page words and the Newscast screen's change rules.
 *
 *     php net-gain-studio/tests/newscast-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );
function wp_json_encode( $v ) { return json_encode( $v ); }
function register_rest_route() {}
require __DIR__ . '/../includes/class-episode-content.php';
require __DIR__ . '/../includes/class-episode-body.php';
require __DIR__ . '/../includes/class-newscast-fields.php';
require __DIR__ . '/../includes/class-show-tags.php';
require __DIR__ . '/../includes/rest/class-rest-newscast.php';

require __DIR__ . '/../includes/admin/class-newscast-page.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }
function visible( $html ) { return trim( preg_replace( '/\s+/u', ' ', html_entity_decode( strip_tags( str_replace( '<', ' <', $html ) ), ENT_QUOTES | ENT_HTML5, 'UTF-8' ) ) ); }

check( 'the WordPress editor saving its own boxes is left alone', ! Net_Gain_Newscast_Page::sends_here( 'POST', array() ) && ! Net_Gain_Newscast_Page::sends_here( 'GET', array( 'meta-box-loader' => '1' ) ) );
check( 'page text stripped of paragraph tags is noticed', Net_Gain_Newscast_Page::lacks_paragraphs( "One.\n\nTwo." ) );
check( 'tagged, block or empty text is left alone', ! Net_Gain_Newscast_Page::lacks_paragraphs( '<p>One.</p>' ) && ! Net_Gain_Newscast_Page::lacks_paragraphs( '<!-- wp:paragraph -->x' ) && ! Net_Gain_Newscast_Page::lacks_paragraphs( " \n" ) );
check( 'an Edit link leads to the Newscast screen', Net_Gain_Newscast_Page::sends_here( 'GET', array() ) && Net_Gain_Newscast_Page::sends_here( 'GET', array( 'post' => '5', 'action' => 'edit' ) ) );
$C = 'Net_Gain_Episode_Content';
$B = 'Net_Gain_Episode_Body';
$F = 'Net_Gain_Newscast_Fields';

$script = "Welcome to Net Gain Edtech. Making news today: alpha raises money, and beta cuts staff.\n\n"
	. "Alpha raised ten million dollars for its reading platform, the company's CEO said.\n\n"
	. "Beta cut forty staff from its support team & said \"no comment\".\n\n"
	. "Markets rose, and the Net Gain Edtech Index gained two percent.\n\n"
	. "What to watch for tomorrow: the board meets.\n\n"
	. "That's Net Gain Edtech for today.\n\n"
	. "A correction: the figure was nine million.";
$links = array(
	array( 'title' => 'Alpha raises money for reading platform', 'url' => 'https://a.example/x?b=1&c=2' ),
	array( 'title' => 'Beta cuts support staff', 'url' => 'https://www.b.example/y' ),
);
$parsed  = $B::parse( $script, $links );
$content = $C::sanitize( $C::from_parsed( $parsed ) );

check( 'a converted page reads exactly as the matched one did', visible( $B::render( $parsed ) ) === visible( $C::render( $content ) ) );
check( 'summary is carried over', 0 === strpos( $content['summary'], 'Alpha raises money' ) );
check( 'quotes and ampersands are stored as typed', false !== strpos( $content['stories'][1]['text'], '& said "no comment"' ) );
check( 'what to watch loses its spoken lead-in', 'The board meets.' === $content['watch']['text'] );
check( 'the note after the sign-off becomes the closing note', 0 === strpos( $content['closing'], 'A correction' ) );
check( 'typed markup is shown, not run', false !== strpos( $C::paragraphs_html( '<script>x</script>' ), '&lt;script&gt;' ) );

$line = $C::source_line( array(), 'Original reporting by Net Gain News. A spokesperson confirmed the cuts.' );
check( 'original reporting stands where Source goes', false === strpos( $line, '>Source<' ) && false !== strpos( $line, '<strong>Original reporting by Net Gain News.</strong>' ) );
$line = $C::source_line( array( 'https://www.b.example/y' ), 'Original reporting by Net Gain News. Beta did not respond.' );
check( 'its links follow the sentence', false !== strpos( $line, 'b.example' ) );
check( 'no link and no reporting means no line', '' === $C::source_line( array() ) );

$s = $C::sanitize( array( 'stories' => array( array( 'name' => '', 'text' => '' ), array( 'name' => 'A', 'text' => "one\r\n\r\n\r\ntwo", 'urls' => "https://a.example/1\njavascript:alert(1)\nhttps://a.example/2" ) ) ) );
check( 'an emptied story is dropped', 1 === count( $s['stories'] ) );
check( 'only web addresses are kept', array( 'https://a.example/1', 'https://a.example/2' ) === $s['stories'][0]['urls'] );
check( 'line endings are made uniform', "one\n\ntwo" === $s['stories'][0]['text'] );
check( 'the post content carries the headings and words', false !== strpos( $C::post_content( $content ), '<h2>Beta cuts support staff</h2>' ) );

// Saving only what changed.
$stamp = $F::stamp( "Line one\nLine two" );
check( 'the same box sent back by a browser is unchanged', ! $F::changed( "Line one\r\nLine two\r\n", $stamp ) );
check( 'an edited box is changed', $F::changed( 'Line one', $stamp ) );
check( 'a box the form never showed is left alone', ! $F::changed( 'x', '' ) );
check( 'emptying a box is a change', $F::changed( '', $F::stamp( 'x' ) ) );
$roundtrip = $C::sanitize( $content );
check( 'sections compare equal after a round trip through the form', $F::stamp( json_encode( $content['stories'] ) ) === $F::stamp( json_encode( $roundtrip['stories'] ) ) );

$notes = '<p>Today on <strong>Net Gain</strong>: a &amp; b.</p><p>More at <a href="https://netgain.news/edtech/">the page</a>.</p><p><a href="https://x.example/a" rel="nofollow">https://x.example/a</a></p>';
$text  = $F::notes_to_text( $notes );
check( 'show notes become plain text', false !== strpos( $text, "**Net Gain**: a & b.\n\nMore at [the page](https://netgain.news/edtech/)." ) );
$back = $F::text_to_notes( $text );
check( 'and go back to paragraphs, bold and links', 3 === substr_count( $back, '<p>' ) && false !== strpos( $back, '<strong>Net Gain</strong>: a &amp; b.' ) && false !== strpos( $back, '<a href="https://netgain.news/edtech/">the page</a>' ) && false !== strpos( $back, '<a href="https://x.example/a" rel="nofollow">https://x.example/a</a>' ) );
check( 'a tag name containing a comma survives the tag box', array( 'Schools, Health and Libraries', 'AI' ) === $F::tags_from_line( $F::tag_for_box( 'Schools, Health and Libraries' ) . ',AI' ) );
$T = 'Net_Gain_Show_Tags';
$was = array( 'company' => array( 'Chegg', 'Google' ), 'topic' => array( 'AI policy' ) );
check( 'four unchanged lists are no change', null === $T::tag_changes( $was, array( 'company' => array( 'Google', 'Chegg' ), 'topic' => array( 'AI policy' ) ) ) );
check( 'a tag moved to another list changes type, nothing else', array( 'add' => array(), 'remove' => array(), 'retype' => array( 'Google' => 'organization' ) ) === $T::tag_changes( $was, array( 'company' => array( 'Chegg' ), 'organization' => array( 'Google' ), 'topic' => array( 'AI policy' ) ) ) );
check( 'adding and removing are only what was added and removed', array( 'add' => array( 'Ohio' => 'place' ), 'remove' => array( 'Chegg' ), 'retype' => array() ) === $T::tag_changes( $was, array( 'company' => array( 'Google' ), 'place' => array( 'Ohio' ), 'topic' => array( 'AI policy' ) ) ) );
check( 'tags split on commas, trimmed and unique', array( 'AI', 'Chegg' ) === $F::tags_from_line( ' AI, Chegg ,, AI' ) );

$q = $F::queue( array(), 'youtube', 'title', 100 );
$q = $F::queue( $q, 'youtube', 'picture', 101 );
check( 'queued fields add up and the number moves on', array( 'title', 'picture' ) === $q['youtube']['fields'] && 2 === $q['youtube']['seq'] );
$R = 'Net_Gain_REST_Newscast';
check( 'a report about an older save clears nothing', isset( $R::after_report( $q, 'youtube', 1, true, '' )['youtube'] ) );
check( 'a success for the latest save clears it', ! isset( $R::after_report( $q, 'youtube', 2, true, '' )['youtube'] ) );
$after = $R::after_report( $q, 'youtube', 2, false, 'quota' );
check( 'a failure is kept with its reason', 1 === $after['youtube']['attempts'] && 'quota' === $after['youtube']['error'] );

$T      = 'Net_Gain_Show_Tags';
$merged = $T::merge(
	array( array( 'name' => 'Chegg', 'slug' => 'chegg', 'kind' => '', 'parent' => '', 'level' => '' ), array( 'name' => 'New', 'slug' => 'new', 'kind' => '', 'parent' => '', 'level' => '' ) ),
	array( array( 'name' => 'Chegg', 'slug' => 'chegg', 'kind' => 'company', 'note' => 'homework help', 'evidence' => 'x' ), array( 'name' => 'Gone', 'slug' => 'gone', 'kind' => 'place' ) )
);
check( 'a removed tag is gone and a kept one keeps its note', 2 === count( $merged ) && 'homework help' === $merged[0]['note'] && 'company' === $merged[0]['kind'] );

echo $fail ? "$fail FAILED\n" : "ALL PASSED\n";
exit( $fail ? 1 : 0 );
