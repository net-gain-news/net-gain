<?php
/**
 * Episode page body (2026-12-17): the script, shown as the page's readable text instead of folded show notes and transcript.
 *
 * What the page shows, built from the episode's own script and its story links (nothing new is generated):
 *  - summary:  the opening line's list of stories, i.e. what follows "Making news today:" (or "Today:" on the earliest episodes);
 *  - one section per story: an H2 with the story's name, the story's paragraph, and its source link(s) at the bottom
 *    (a story with no link simply has no source line);
 *  - the markets paragraph and the "what to watch" paragraph, each under its own H2;
 *  - any note added after the sign-off (a correction).
 * The spoken greeting and the sign-off are left out; the sponsor strip and the player already say that.
 *
 * Story names are the captions of the story links (the editor already reads them). A caption is matched to its paragraph by
 * the words it shares with it, keeping the script's story order (a rule the pipeline enforces), so a story with no link, or a
 * paragraph with two sources, is handled. When anything cannot be matched with confidence, parse() returns null and the
 * theme shows the earlier layout instead: a wrong heading over the wrong paragraph is worse than the old page.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Episode_Body {

	const MIN_MATCH = 0.25;   // share of a caption's words that must appear in the paragraph it is matched to (when the counts do not line up)

	/* ------------------------------------------------------------------ pure parsing (unit-tested) */

	/** The script's paragraphs as HTML strings, empty ones dropped. Works on wpautop'd content and on plain text. */
	public static function paragraphs( $content ) {
		$content = (string) $content;
		if ( preg_match_all( '/<p[^>]*>(.*?)<\/p>/s', $content, $m ) ) {
			$list = $m[1];
		} else {
			$list = preg_split( '/\R\s*\R/u', trim( $content ) );
		}
		$out = array();
		foreach ( $list as $p ) {
			$p = trim( (string) $p );
			if ( '' !== trim( strip_tags( $p ) ) ) {
				$out[] = $p;
			}
		}
		return $out;
	}

	/** Consecutive links with the same caption are one story with several sources. Returns [ {title, urls[]} ]. */
	public static function group_links( array $links ) {
		$groups = array();
		foreach ( $links as $l ) {
			$title = isset( $l['title'] ) ? trim( (string) $l['title'] ) : '';
			$url   = isset( $l['url'] ) ? trim( (string) $l['url'] ) : '';
			$last  = count( $groups ) - 1;
			if ( $last >= 0 && $groups[ $last ]['title'] === $title ) {
				if ( '' !== $url ) {
					$groups[ $last ]['urls'][] = $url;
				}
			} else {
				$groups[] = array( 'title' => $title, 'urls' => '' !== $url ? array( $url ) : array() );
			}
		}
		return $groups;
	}

	private static function tokens( $text ) {
		static $stop = array( 'the', 'and', 'for', 'with', 'over', 'from', 'into', 'that', 'this', 'are', 'was', 'has', 'have', 'its', 'new', 'says', 'will', 'after', 'about', 'their', 'than', 'more', 'also', 'but', 'not', 'who', 'how', 'out', 'all' );
		$text = mb_strtolower( html_entity_decode( strip_tags( (string) $text ), ENT_QUOTES, 'UTF-8' ), 'UTF-8' );
		$text = str_replace( "\xE2\x80\x91", '-', $text );
		preg_match_all( '/[\p{L}\p{N}]{3,}/u', $text, $m );
		$set = array();
		foreach ( $m[0] as $w ) {
			if ( ! in_array( $w, $stop, true ) ) {
				$set[ $w ] = true;
			}
		}
		return $set;
	}

	/** 0..1: the share of the caption's words found in the paragraph. */
	public static function similarity( $caption, $paragraph ) {
		$c = self::tokens( $caption );
		if ( ! $c ) {
			return 0.0;
		}
		$p    = self::tokens( $paragraph );
		$hits = 0;
		foreach ( $c as $w => $_ ) {
			if ( isset( $p[ $w ] ) ) {
				$hits++;
			} else {
				// a plural, a verb ending or a possessive ("district"/"districts", "sues"/"sued") still counts
				$stem = mb_substr( $w, 0, max( 4, mb_strlen( $w ) - 2 ) );
				foreach ( $p as $pw => $__ ) {
					if ( 0 === mb_strpos( $pw, $stem ) ) {
						$hits++;
						break;
					}
				}
			}
		}
		return $hits / count( $c );
	}

	/**
	 * Matches each caption group to one paragraph, in order (a paragraph may take several groups). Returns the paragraph index per
	 * group, or null when any group matches too weakly.
	 */
	public static function align( array $groups, array $paras ) {
		$m = count( $groups );
		$n = count( $paras );
		if ( 0 === $m ) {
			return array();
		}
		if ( 0 === $n ) {
			return null;
		}
		$sim = array();
		for ( $i = 0; $i < $m; $i++ ) {
			for ( $j = 0; $j < $n; $j++ ) {
				$sim[ $i ][ $j ] = self::similarity( $groups[ $i ]['title'], $paras[ $j ] );
			}
		}
		// best[i][j]: best total when group i sits on paragraph j and every earlier group is on the same or an earlier paragraph
		$best = array();
		$from = array();
		for ( $j = 0; $j < $n; $j++ ) {
			$best[0][ $j ] = $sim[0][ $j ];
		}
		for ( $i = 1; $i < $m; $i++ ) {
			for ( $j = 0; $j < $n; $j++ ) {
				$top = -1.0;
				$arg = 0;
				for ( $k = 0; $k <= $j; $k++ ) {
					if ( $best[ $i - 1 ][ $k ] > $top ) {
						$top = $best[ $i - 1 ][ $k ];
						$arg = $k;
					}
				}
				$best[ $i ][ $j ] = $top + $sim[ $i ][ $j ];
				$from[ $i ][ $j ] = $arg;
			}
		}
		$j = 0;
		$top = -1.0;
		for ( $k = 0; $k < $n; $k++ ) {
			if ( $best[ $m - 1 ][ $k ] > $top ) {
				$top = $best[ $m - 1 ][ $k ];
				$j   = $k;
			}
		}
		$assign = array();
		for ( $i = $m - 1; $i >= 0; $i-- ) {
			$assign[ $i ] = $j;
			if ( $i > 0 ) {
				$j = $from[ $i ][ $j ];
			}
		}
		ksort( $assign );
		foreach ( $assign as $i => $pj ) {
			if ( $sim[ $i ][ $pj ] < self::MIN_MATCH ) {
				return null;
			}
		}
		return array_values( $assign );
	}

	/**
	 * Splits an episode into its parts. $names is an optional map of story position (0-based, among the stories) to a name, for a
	 * story that has no link caption. Returns null when the script does not have the expected shape or a story cannot be named.
	 */
	public static function parse( $content, array $links, array $names = array() ) {
		$paras = self::paragraphs( $content );
		if ( count( $paras ) < 4 ) {
			return null;
		}
		$text = static function ( $p ) {
			return trim( html_entity_decode( strip_tags( $p ), ENT_QUOTES, 'UTF-8' ) );
		};

		// The greeting changes on holidays ("Merry Christmas from Net Gain ..."), so the story list's lead-in is enough on its own.
		if ( ! preg_match( '/^(?:Here.s the latest|Welcome)|Making news today\s*:/iu', $text( $paras[0] ) ) ) {
			return null;
		}
		$summary = null;
		if ( preg_match( '/(?:Making news today|Today)\s*:\s*(.+)$/isu', $paras[0], $m ) ) {
			$summary = trim( strip_tags( $m[1] ) );
			$summary = mb_strtoupper( mb_substr( $summary, 0, 1, 'UTF-8' ), 'UTF-8' ) . mb_substr( $summary, 1, null, 'UTF-8' );
		}

		// from the end: [extra notes after the sign-off], sign-off, what to watch, markets
		$signoff = null;
		foreach ( $paras as $i => $p ) {
			if ( $i > 0 && preg_match( '/^That.s Net Gain /iu', $text( $p ) ) ) {
				$signoff = $i;
			}
		}
		if ( null === $signoff ) {
			return null;
		}
		$after = array_slice( $paras, $signoff + 1 );
		$end   = $signoff - 1;                 // last paragraph before the sign-off
		$watch = null;
		if ( $end >= 1 && preg_match( '/^What to watch/iu', $text( $paras[ $end ] ) ) ) {
			$watch = $paras[ $end ];
			$end--;
		}
		$markets = null;
		if ( $end >= 1 && false !== stripos( $text( $paras[ $end ] ), 'Net Gain Edtech Index' ) ) {
			$markets = $paras[ $end ];
			$end--;
		}
		$groups = self::group_links( $links );
		// The markets segment can run to more than one paragraph (a year in review before a break). An earlier paragraph joins it
		// only when there are more paragraphs than linked stories and its opening sentence is itself about the markets or the Index.
		while ( null !== $markets && $end > 1 && $end > count( $groups )
			&& preg_match( '/^[^.!?]*(?:\bmarkets?\b|Net Gain Edtech Index)/iu', $text( $paras[ $end ] ) )
			&& false !== stripos( $text( $paras[ $end ] ), 'Net Gain Edtech Index' ) ) {
			$markets = $paras[ $end ] . '</p><p>' . $markets;
			$end--;
		}
		$story_paras = array_slice( $paras, 1, $end );
		if ( ! $story_paras ) {
			return null;
		}

		// Match captions to paragraphs. One caption per story is the usual case and the pipeline keeps the order, so equal counts
		// pair up by position. Otherwise (a story with no link, one paragraph with two sources, a source for the markets or
		// "what to watch" paragraph) the words each caption shares with each paragraph decide, still in order.
		$n       = count( $story_paras );
		$extras  = array();
		if ( null !== $markets ) {
			$extras[] = 'markets';
		}
		if ( null !== $watch ) {
			$extras[] = 'watch';
		}
		if ( count( $groups ) === $n ) {
			$assign = range( 0, $n - 1 );
		} else {
			$targets = $story_paras;
			if ( null !== $markets ) {
				$targets[] = $markets;
			}
			if ( null !== $watch ) {
				$targets[] = $watch;
			}
			$assign = self::align( $groups, $targets );
			if ( null === $assign ) {
				return null;
			}
		}
		$stories = array();
		foreach ( $story_paras as $j => $p ) {
			$stories[ $j ] = array( 'name' => '', 'html' => $p, 'urls' => array() );
		}
		$extra_urls = array( 'markets' => array(), 'watch' => array() );
		foreach ( $assign as $gi => $pj ) {
			if ( $pj >= $n ) {
				$key                = $extras[ $pj - $n ];
				$extra_urls[ $key ] = array_merge( $extra_urls[ $key ], $groups[ $gi ]['urls'] );
				continue;
			}
			if ( '' === $stories[ $pj ]['name'] ) {
				$stories[ $pj ]['name'] = $groups[ $gi ]['title'];
			}
			$stories[ $pj ]['urls'] = array_merge( $stories[ $pj ]['urls'], $groups[ $gi ]['urls'] );
		}
		foreach ( $stories as $j => &$s ) {
			if ( '' === $s['name'] && isset( $names[ $j ] ) && '' !== trim( (string) $names[ $j ] ) ) {
				$s['name'] = trim( (string) $names[ $j ] );
			}
			if ( '' === $s['name'] ) {
				return null;
			}
			$s['urls'] = array_values( array_unique( $s['urls'] ) );
		}
		unset( $s );

		return array(
			'summary' => $summary,
			'stories' => array_values( $stories ),
			'markets' => null === $markets ? null : array( 'html' => $markets, 'urls' => array_values( array_unique( $extra_urls['markets'] ) ) ),
			'watch'   => null === $watch ? null : array( 'html' => $watch, 'urls' => array_values( array_unique( $extra_urls['watch'] ) ) ),
			'after'   => $after,
		);
	}

	/* ------------------------------------------------------------------ rendering */

	/** "6ix.com" from an address. */
	public static function site_label( $url ) {
		$host = parse_url( (string) $url, PHP_URL_HOST );
		$host = $host ? preg_replace( '/^www\./i', '', $host ) : (string) $url;
		return $host;
	}

	private static function esc( $s ) {
		return function_exists( 'esc_html' ) ? esc_html( $s ) : htmlspecialchars( (string) $s, ENT_QUOTES, 'UTF-8' );
	}

	private static function esc_url( $s ) {
		return function_exists( 'esc_url' ) ? esc_url( $s ) : htmlspecialchars( (string) $s, ENT_QUOTES, 'UTF-8' );
	}

	private static function kses( $html ) {
		return function_exists( 'wp_kses_post' ) ? wp_kses_post( $html ) : $html;
	}

	/** The source line at the bottom of a section; nothing at all when the section has no link. */
	public static function sources_html( array $urls ) {
		if ( ! $urls ) {
			return '';
		}
		$items = array();
		foreach ( $urls as $u ) {
			$items[] = '<a href="' . self::esc_url( $u ) . '" target="_blank" rel="noopener nofollow">' . self::esc( self::site_label( $u ) ) . ' <span aria-hidden="true">&#8599;</span></a>';
		}
		return '<p class="ng-src"><span class="mono ng-src-l">' . ( count( $urls ) > 1 ? 'Sources' : 'Source' ) . '</span>' . implode( '', $items ) . '</p>';
	}

	private static function section( $heading, $html, array $urls = array() ) {
		return '<section class="ng-story"><h2 class="arch">' . self::esc( $heading ) . '</h2><p>' . self::kses( $html ) . '</p>' . self::sources_html( $urls ) . '</section>';
	}

	public static function render( array $parsed ) {
		$out = '<div id="transcript" class="ng-body">';
		foreach ( $parsed['stories'] as $s ) {
			$out .= self::section( $s['name'], $s['html'], $s['urls'] );
		}
		if ( $parsed['markets'] ) {
			$out .= self::section( 'Edtech Market Movement Today', $parsed['markets']['html'], $parsed['markets']['urls'] );
		}
		if ( $parsed['watch'] ) {
			$watch = preg_replace( '/^\s*What to watch for [^:]*:\s*/iu', '', $parsed['watch']['html'] );
			$watch = mb_strtoupper( mb_substr( $watch, 0, 1, 'UTF-8' ), 'UTF-8' ) . mb_substr( $watch, 1, null, 'UTF-8' );
			$out  .= self::section( 'What To Watch For Tomorrow', $watch, $parsed['watch']['urls'] );
		}
		foreach ( $parsed['after'] as $note ) {
			$out .= '<section class="ng-story ng-note"><p>' . self::kses( $note ) . '</p></section>';
		}
		return $out . '</div>';
	}

	/* ------------------------------------------------------------------ WordPress glue */

	/** The parsed episode for a public podcast post, or null (the theme then keeps the earlier layout). */
	public static function for_post( $podcast_id ) {
		$content = get_post_field( 'post_content', $podcast_id );
		$links   = function_exists( 'ng_episode_story_links' ) ? ng_episode_story_links( $podcast_id ) : array();
		$names   = get_post_meta( $podcast_id, 'ng_story_names', true );
		return self::parse( $content, is_array( $links ) ? $links : array(), is_array( $names ) ? $names : array() );
	}
}

/** Theme helpers. */
function net_gain_episode_body( $podcast_id ) {
	// Stored fields first (class-episode-content.php); the caption matching below only serves a page that has none.
	$stored = Net_Gain_Episode_Content::get( (int) get_post_meta( $podcast_id, '_ng_source_episode_id', true ) );
	if ( Net_Gain_Episode_Content::has_body( $stored ) ) {
		return array( 'summary' => $stored['summary'], 'html' => Net_Gain_Episode_Content::render( $stored ) );
	}
	$parsed = Net_Gain_Episode_Body::for_post( $podcast_id );
	return $parsed ? array( 'summary' => $parsed['summary'], 'html' => Net_Gain_Episode_Body::render( $parsed ) ) : null;
}

function net_gain_share_html( $podcast_id ) {
	return Net_Gain_Share::render( $podcast_id );
}
