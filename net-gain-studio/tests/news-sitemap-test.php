<?php
/**
 * Unit checks for Net_Gain_News_Sitemap::build_xml (the pure part of includes/class-news-sitemap.php).
 *
 *     php net-gain-studio/tests/news-sitemap-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );
require __DIR__ . '/../includes/class-news-sitemap.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }

$xml = Net_Gain_News_Sitemap::build_xml( array(
	array( 'loc' => 'https://netgain.news/edtech/a/', 'name' => 'Net Gain Edtech', 'language' => 'en', 'date' => '2026-10-09T13:56:05-07:00', 'title' => 'Teachers & "AI": a <big> day' ),
) );
$doc = simplexml_load_string( $xml );
check( 'document parses as XML', $doc !== false );
$doc->registerXPathNamespace( 's', 'http://www.sitemaps.org/schemas/sitemap/0.9' );
$doc->registerXPathNamespace( 'n', 'http://www.google.com/schemas/sitemap-news/0.9' );
check( 'one url with the right loc', (string) $doc->xpath( '//s:url/s:loc' )[0] === 'https://netgain.news/edtech/a/' );
check( 'publication name and language', (string) $doc->xpath( '//n:publication/n:name' )[0] === 'Net Gain Edtech' && (string) $doc->xpath( '//n:publication/n:language' )[0] === 'en' );
check( 'publication date is ISO 8601', (string) $doc->xpath( '//n:publication_date' )[0] === '2026-10-09T13:56:05-07:00' );
check( 'title with &, quotes and tags round-trips escaped', (string) $doc->xpath( '//n:title' )[0] === 'Teachers & "AI": a <big> day' );

$empty = simplexml_load_string( Net_Gain_News_Sitemap::build_xml( array() ) );
check( 'no recent episodes: a valid, empty urlset', $empty !== false && count( $empty->children( 'http://www.sitemaps.org/schemas/sitemap/0.9' ) ) === 0 );

check( 'show slug from the per-show path', Net_Gain_News_Sitemap::show_slug( 'news-sitemap-edtech.xml' ) === 'edtech' );
check( 'hyphenated show slug', Net_Gain_News_Sitemap::show_slug( 'news-sitemap-real-estate.xml' ) === 'real-estate' );
check( 'the old single-file path and other paths are not a show', Net_Gain_News_Sitemap::show_slug( 'news-sitemap.xml' ) === '' && Net_Gain_News_Sitemap::show_slug( 'sitemap.xml' ) === '' && Net_Gain_News_Sitemap::show_slug( 'news-sitemap-.xml' ) === '' && Net_Gain_News_Sitemap::show_slug( 'news-sitemap-a/b.xml' ) === '' );

check( 'gone paths are listed and are not shows', in_array( 'sitemap.rss', Net_Gain_News_Sitemap::GONE_PATHS, true ) && in_array( 'news-sitemap.xml', Net_Gain_News_Sitemap::GONE_PATHS, true ) && Net_Gain_News_Sitemap::show_slug( 'sitemap.rss' ) === '' );

$base  = "User-agent: *\nDisallow: /search/\n\nSitemap: https://netgain.news/sitemap.xml\n";
$news  = 'https://netgain.news/news-sitemap-edtech.xml';
$robot = Net_Gain_News_Sitemap::robots_with_sitemaps( $base, array( $news ) );
check( 'robots.txt gains the news sitemap and keeps the rest', $robot === $base . "Sitemap: $news\n" );
check( 'a sitemap already named is not added twice', Net_Gain_News_Sitemap::robots_with_sitemaps( $robot, array( $news ) ) === $robot );
check( 'no shows: nothing added', Net_Gain_News_Sitemap::robots_with_sitemaps( $base, array() ) === $base );

echo $fail ? "FAILED: $fail\n" : "ALL PASSED\n";
exit( $fail ? 1 : 0 );
