<?php
/**
 * Unit checks for includes/class-episode-body.php and includes/class-share.php (pure parts).
 *
 *     php net-gain-studio/tests/episode-body-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );
require __DIR__ . '/../includes/class-episode-body.php';
require __DIR__ . '/../includes/class-share.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }

$teaser  = "<p>Here's the latest from Net Gain Edtech, brought to you by Edsby. Making news today: an activist investor pushes Chegg toward a sale, charter operators sue a Florida district, and a ransomware gang claims an attack.</p>";
$chegg   = '<p>An activist investor is pushing homework-help company Chegg toward a sale, and its shares surged. Nikos Capital wants a sale of the business.</p>';
$pinel   = '<p>In Florida, five charter school operators have sued the Pinellas County School District over its student-information system.</p>';
$ransom  = '<p>In Washington state, a ransomware group has claimed an attack on the Union Gap School District.</p>';
$markets = '<p>The markets were good for edtech today. The Net Gain Edtech Index rose two percent.</p>';
$watch   = '<p>What to watch for tomorrow: the ASBA conference wraps in Scottsdale.</p>';
$signoff = "<p>That's Net Gain Edtech for Thursday. Follow our show.</p>";
$content = $teaser . $chegg . $pinel . $ransom . $markets . $watch . $signoff;

$links = array(
	array( 'title' => 'Activist Investor Pushes Chegg Toward Sale', 'url' => 'https://6ix.com/news/a' ),
	array( 'title' => 'Pinellas Charter Operators Sue District', 'url' => 'https://www.archyde.com/b/' ),
	array( 'title' => 'Ransomware Group Claims Attack On Union Gap School District', 'url' => 'https://www.ransomware.live/id/c' ),
);

$r = Net_Gain_Episode_Body::parse( $content, $links );
check( 'a normal episode parses', is_array( $r ) );
check( 'summary is what follows "Making news today:", capitalised', 0 === strpos( $r['summary'], 'An activist investor pushes Chegg' ) && false === strpos( $r['summary'], 'Here' ) );
check( 'three stories, named by their captions in order', 3 === count( $r['stories'] ) && 'Pinellas Charter Operators Sue District' === $r['stories'][1]['name'] );
check( 'each story carries its own source', array( 'https://www.archyde.com/b/' ) === $r['stories'][1]['urls'] );
check( 'markets and watch are found', ! empty( $r['markets'] ) && ! empty( $r['watch'] ) );
$html = Net_Gain_Episode_Body::render( $r );
check( 'one H2 per story plus markets and watch', 5 === substr_count( $html, '<h2' ) );
check( 'headings for markets and watch', false !== strpos( $html, 'Edtech Market Movement Today' ) && false !== strpos( $html, 'What To Watch For Tomorrow' ) );
check( 'the spoken greeting and sign-off are not in the body', false === strpos( $html, "Here's the latest" ) && false === strpos( $html, 'Follow our show' ) );
check( 'the watch lead-in is not repeated under its heading', false === strpos( $html, 'What to watch for tomorrow:' ) && false !== strpos( $html, '>The ASBA conference' ) );
check( 'source line shows the site name without www', false !== strpos( $html, '>archyde.com ' ) && false === strpos( $html, 'www.archyde' . '.com <' ) );
check( 'the body keeps the #transcript anchor', 0 === strpos( $html, '<div id="transcript"' ) );

// a story with no link: no source line, and the page still parses (the story is named another way)
$links2 = array( $links[0], $links[2] );
check( 'a story with no link and no name cannot be parsed', null === Net_Gain_Episode_Body::parse( $content, $links2 ) );
$r2 = Net_Gain_Episode_Body::parse( $content, $links2, array( 1 => 'Florida Charter Operators Sue District' ) );
check( 'a supplied name fills the unlinked story', is_array( $r2 ) && 'Florida Charter Operators Sue District' === $r2['stories'][1]['name'] && array() === $r2['stories'][1]['urls'] );
check( 'the unlinked story has no source line, the others do', 2 === substr_count( Net_Gain_Episode_Body::render( $r2 ), 'class="ng-src"' ) );
check( 'the other captions still land on the right paragraphs', 'Ransomware Group Claims Attack On Union Gap School District' === $r2['stories'][2]['name'] );

// two sources for one story (two captions, one paragraph)
$links3 = array( $links[0], array( 'title' => 'Chegg Shares Surge On Activist Letter', 'url' => 'https://x.test/d' ), $links[1], $links[2] );
$r3 = Net_Gain_Episode_Body::parse( $content, $links3 );
check( 'two sources join one story', is_array( $r3 ) && 2 === count( $r3['stories'][0]['urls'] ) && 'Activist Investor Pushes Chegg Toward Sale' === $r3['stories'][0]['name'] );
check( 'plural label for several sources', false !== strpos( Net_Gain_Episode_Body::render( $r3 ), '>Sources<' ) );

// several links under one caption
$links4 = array( $links[0], array( 'title' => $links[0]['title'], 'url' => 'https://y.test/e' ), $links[1], $links[2] );
$r4 = Net_Gain_Episode_Body::parse( $content, $links4 );
check( 'one caption with two addresses is one story with two sources', is_array( $r4 ) && 3 === count( $r4['stories'] ) && 2 === count( $r4['stories'][0]['urls'] ) );

// a closing market-mover source attaches to the markets paragraph
$links5 = array_merge( $links, array( array( 'title' => 'Net Gain Edtech Index Rises Two Percent', 'url' => 'https://z.test/f' ) ) );
$r5 = Net_Gain_Episode_Body::parse( $content, $links5 );
check( 'an extra source attaches to the markets paragraph', is_array( $r5 ) && array( 'https://z.test/f' ) === $r5['markets']['urls'] );

// plain text (no <p> tags) is read the same way
$plain = strip_tags( str_replace( '</p>', "\n\n", $content ) );
$rp = Net_Gain_Episode_Body::parse( $plain, $links );
check( 'plain text with blank lines parses like the tagged version', is_array( $rp ) && 3 === count( $rp['stories'] ) );

// a correction after the sign-off is kept as a note
$rc = Net_Gain_Episode_Body::parse( $content . '<p>CORRECTION, October 21st: an earlier version said the wrong state.</p>', $links );
check( 'a correction after the sign-off is kept', is_array( $rc ) && 1 === count( $rc['after'] ) && false !== strpos( Net_Gain_Episode_Body::render( $rc ), 'ng-note' ) );

// not an episode script: fall back
check( 'text that is not a script does not parse', null === Net_Gain_Episode_Body::parse( '<p>Hello.</p><p>World.</p>', $links ) );
check( 'no sign-off means no parse', null === Net_Gain_Episode_Body::parse( $teaser . $chegg . $pinel . $ransom . $markets . $watch, $links ) );

// earliest episodes said "Today:" rather than "Making news today:"
$old = str_replace( 'Making news today:', 'Today:', $content );
check( '"Today:" works as the summary marker', 0 === strpos( Net_Gain_Episode_Body::parse( $old, $links )['summary'], 'An activist' ) );

// a holiday greeting, a markets segment of two paragraphs, and a farewell after the sign-off
$holiday = str_replace( "Here's the latest from", 'Merry Christmas from', $teaser ) . $chegg . $pinel . $ransom
	. '<p>The markets were difficult for edtech today. Our Net Gain Edtech Index fell.</p>'
	. '<p>Because the Net Gain Edtech Index is our barometer, here is the year in review.</p>'
	. $watch . $signoff . '<p>We will resume on January 4th.</p>';
$rh = Net_Gain_Episode_Body::parse( $holiday, $links );
check( 'a holiday greeting still parses', is_array( $rh ) && 3 === count( $rh['stories'] ) );
$hh = $rh ? Net_Gain_Episode_Body::render( $rh ) : '';
check( 'both markets paragraphs sit under the one markets heading', 1 === substr_count( $hh, 'Edtech Market Movement Today' ) && false !== strpos( $hh, 'fell.</p><p>Because' ) );
check( 'the farewell after the sign-off is kept', false !== strpos( $hh, 'resume on January 4th' ) );
$member = '<p>G8 Education saw its shares fall. It is a member of the Net Gain Edtech Index.</p>';
check( 'an unlinked story that only mentions the Index is not taken for markets', null === Net_Gain_Episode_Body::parse( $teaser . $chegg . $pinel . $ransom . $member . $markets . $watch . $signoff, $links ) );

// share row
$tags = array( array( 'name' => 'Cyberattacks' ), array( 'name' => 'Florida' ), array( 'name' => 'Chegg' ), array( 'name' => 'Nikos Capital' ) );
check( 'the company named in the story beats an issue tag that is never named in it', 'Chegg' === Net_Gain_Share::extra_hashtag( $tags, $content ) );
check( 'with no company on the list, the issue tag is used', 'Cybersecurity' === Net_Gain_Share::extra_hashtag( array( array( 'name' => 'Cyberattacks' ), array( 'name' => 'Florida' ) ), $content ) );
check( 'tags that are not approved give no hashtag', '' === Net_Gain_Share::extra_hashtag( array( array( 'name' => 'Florida' ), array( 'name' => 'Nikos Capital' ) ), $content ) );
check( 'K-12 with a non-breaking hyphen matches the approved list', 'AIinEducation' === Net_Gain_Share::extra_hashtag( array( array( 'name' => "K\xE2\x80\x9112 AI policy" ) ), $content ) );
check( 'X: #EdTech plus the extra, else #K12', array( 'EdTech', 'Chegg' ) === Net_Gain_Share::platform_hashtags( 'x', 'Chegg' ) && array( 'EdTech', 'K12' ) === Net_Gain_Share::platform_hashtags( 'x', '' ) );
check( 'Bluesky: #EduSky #EdTech plus the extra', array( 'EduSky', 'EdTech', 'Chegg' ) === Net_Gain_Share::platform_hashtags( 'bluesky', 'Chegg' ) && array( 'EduSky', 'EdTech' ) === Net_Gain_Share::platform_hashtags( 'bluesky', '' ) );
check( 'Facebook: one hashtag', array( 'EdTech' ) === Net_Gain_Share::platform_hashtags( 'facebook', 'Chegg' ) );
check( 'LinkedIn carries no hashtags', array() === Net_Gain_Share::platform_hashtags( 'linkedin', 'Chegg' ) );
$l = Net_Gain_Share::links( 'https://netgain.news/edtech/e/', 'Headline, With Comma', 'Chegg' );
check( 'X link carries url, text and hashtags', false !== strpos( $l['x'][1], 'hashtags=EdTech%2CChegg' ) && false !== strpos( $l['x'][1], 'url=https%3A%2F%2Fnetgain.news%2Fedtech%2Fe%2F' ) );
check( 'Facebook link carries one encoded hashtag', false !== strpos( $l['fb'][1], 'hashtag=%23EdTech' ) );
check( 'LinkedIn link carries only the address', 'https://www.linkedin.com/sharing/share-offsite/?url=https%3A%2F%2Fnetgain.news%2Fedtech%2Fe%2F' === $l['li'][1] );
check( 'Bluesky text has headline, address and tags', false !== strpos( $l['bs'][1], rawurlencode( "#EduSky #EdTech #Chegg" ) ) );

echo $fail ? "\n$fail FAILED\n" : "\nALL PASSED\n";
exit( $fail ? 1 : 0 );
