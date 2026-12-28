<?php
/**
 * The newscast page's words as stored fields (2026-12-28): summary, one entry per story (heading, text, source links,
 * original-reporting sentence), the markets and "what to watch" paragraphs, the closing note and a correction.
 *
 * Kept on the internal episode record as ng_page_content (a JSON string). The public page is drawn from it, so nothing is
 * matched against captions or set phrases once it exists, and an editor's change shows exactly as typed. Text is stored as
 * plain text; a blank line starts a new paragraph.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Episode_Content {

	const META      = 'ng_page_content';
	const LEAD      = 'Original reporting by Net Gain News.';
	const SECTIONS  = array( 'summary', 'stories', 'markets', 'watch', 'closing', 'correction' );

	/* ------------------------------------------------------------------ pure */

	public static function blank() {
		return array(
			'summary'    => '',
			'stories'    => array(),
			'markets'    => array( 'text' => '', 'urls' => array() ),
			'watch'      => array( 'text' => '', 'urls' => array() ),
			'closing'    => '',
			'correction' => array( 'text' => '', 'date' => '' ),
		);
	}

	/** Line endings, trailing spaces and runs of blank lines made uniform, so an untouched box never reads as edited. */
	public static function tidy( $text ) {
		$text = str_replace( array( "\r\n", "\r" ), "\n", (string) $text );
		$text = preg_replace( '/[ \t]+\n/', "\n", $text );
		$text = preg_replace( '/\n{3,}/', "\n\n", $text );
		return trim( $text );
	}

	private static function urls( $raw ) {
		if ( is_string( $raw ) ) {
			$raw = preg_split( '/[\s]+/u', $raw );
		}
		$out = array();
		foreach ( (array) $raw as $url ) {
			$url = trim( (string) $url );
			if ( preg_match( '#^https?://[^\s<>"\']+$#i', $url ) ) {
				$out[] = $url;
			}
		}
		return array_values( array_unique( $out ) );
	}

	/** Any input reduced to the stored shape. A story with neither heading nor text is dropped. */
	public static function sanitize( $raw ) {
		$out = self::blank();
		if ( ! is_array( $raw ) ) {
			return $out;
		}
		$out['summary'] = self::tidy( isset( $raw['summary'] ) ? $raw['summary'] : '' );
		$out['closing'] = self::tidy( isset( $raw['closing'] ) ? $raw['closing'] : '' );
		foreach ( (array) ( isset( $raw['stories'] ) ? $raw['stories'] : array() ) as $story ) {
			$name = self::tidy( isset( $story['name'] ) ? $story['name'] : '' );
			$text = self::tidy( isset( $story['text'] ) ? $story['text'] : '' );
			if ( '' === $name && '' === $text ) {
				continue;
			}
			$out['stories'][] = array(
				'name'      => $name,
				'text'      => $text,
				'urls'      => self::urls( isset( $story['urls'] ) ? $story['urls'] : array() ),
				'reporting' => self::tidy( isset( $story['reporting'] ) ? $story['reporting'] : '' ),
			);
		}
		foreach ( array( 'markets', 'watch' ) as $key ) {
			$part        = isset( $raw[ $key ] ) && is_array( $raw[ $key ] ) ? $raw[ $key ] : array();
			$out[ $key ] = array(
				'text' => self::tidy( isset( $part['text'] ) ? $part['text'] : '' ),
				'urls' => self::urls( isset( $part['urls'] ) ? $part['urls'] : array() ),
			);
		}
		$correction        = isset( $raw['correction'] ) && is_array( $raw['correction'] ) ? $raw['correction'] : array();
		$out['correction'] = array(
			'text' => self::tidy( isset( $correction['text'] ) ? $correction['text'] : '' ),
			'date' => self::tidy( isset( $correction['date'] ) ? $correction['date'] : '' ),
		);
		return $out;
	}

	/** Markup from the old matched layout turned back into plain text. */
	public static function plain( $html ) {
		$text = preg_replace( '#</p>\s*<p[^>]*>#i', "\n\n", (string) $html );
		$text = preg_replace( '#<br\s*/?>\s*#i', "\n", $text );
		$text = html_entity_decode( strip_tags( $text ), ENT_QUOTES | ENT_HTML5, 'UTF-8' );
		return self::tidy( $text );
	}

	/** The result of Net_Gain_Episode_Body::parse() as stored fields, so a converted page reads exactly as it did. */
	public static function from_parsed( array $parsed ) {
		$out            = self::blank();
		$out['summary'] = self::plain( (string) $parsed['summary'] );
		foreach ( $parsed['stories'] as $s ) {
			$out['stories'][] = array(
				'name'      => self::tidy( $s['name'] ),
				'text'      => self::plain( $s['html'] ),
				'urls'      => array_values( $s['urls'] ),
				'reporting' => '',
			);
		}
		if ( ! empty( $parsed['markets'] ) ) {
			$out['markets'] = array( 'text' => self::plain( $parsed['markets']['html'] ), 'urls' => $parsed['markets']['urls'] );
		}
		if ( ! empty( $parsed['watch'] ) ) {
			$watch        = preg_replace( '/^\s*What to watch for [^:]*:\s*/iu', '', self::plain( $parsed['watch']['html'] ) );
			$watch        = mb_strtoupper( mb_substr( $watch, 0, 1, 'UTF-8' ), 'UTF-8' ) . mb_substr( $watch, 1, null, 'UTF-8' );
			$out['watch'] = array( 'text' => $watch, 'urls' => $parsed['watch']['urls'] );
		}
		$out['closing'] = self::tidy( implode( "\n\n", array_map( array( __CLASS__, 'plain' ), (array) $parsed['after'] ) ) );
		return $out;
	}

	public static function has_body( $content ) {
		return is_array( $content ) && ! empty( $content['stories'] );
	}

	private static function esc( $s ) {
		return function_exists( 'esc_html' ) ? esc_html( $s ) : htmlspecialchars( (string) $s, ENT_QUOTES, 'UTF-8' );
	}

	private static function esc_url( $s ) {
		return function_exists( 'esc_url' ) ? esc_url( $s ) : htmlspecialchars( (string) $s, ENT_QUOTES, 'UTF-8' );
	}

	/** One <p> per paragraph, escaped. */
	public static function paragraphs_html( $text ) {
		$out = '';
		foreach ( preg_split( '/\n\s*\n/', self::tidy( $text ) ) as $p ) {
			if ( '' !== trim( $p ) ) {
				$html = self::esc( trim( $p ) );
				if ( function_exists( 'make_clickable' ) ) {
					$html = str_replace( '<a href=', '<a rel="nofollow noopener" href=', make_clickable( $html ) );
				}
				$out .= '<p>' . str_replace( "\n", '<br>', $html ) . '</p>';
			}
		}
		return $out;
	}

	private static function links_html( array $urls ) {
		$items = '';
		foreach ( $urls as $u ) {
			$host = parse_url( (string) $u, PHP_URL_HOST );
			$host = $host ? preg_replace( '/^www\./i', '', $host ) : (string) $u;
			$items .= '<a href="' . self::esc_url( $u ) . '" target="_blank" rel="noopener nofollow">' . self::esc( $host ) . ' <span aria-hidden="true">&#8599;</span></a>';
		}
		return $items;
	}

	/**
	 * The line under a story. With an original-reporting sentence, that sentence stands where "Source" would and any links
	 * follow it; without one, the usual Source line, and nothing when there is no link.
	 */
	public static function source_line( array $urls, $reporting = '' ) {
		$reporting = self::tidy( $reporting );
		if ( '' !== $reporting ) {
			$lead = '';
			if ( 0 === strpos( $reporting, self::LEAD ) ) {
				$lead      = '<strong>' . self::esc( self::LEAD ) . '</strong> ';
				$reporting = trim( substr( $reporting, strlen( self::LEAD ) ) );
			}
			return '<p class="ng-src ng-orig"><span class="ng-orig-t">' . $lead . self::esc( $reporting ) . '</span>' . self::links_html( $urls ) . '</p>';
		}
		if ( ! $urls ) {
			return '';
		}
		return '<p class="ng-src"><span class="mono ng-src-l">' . ( count( $urls ) > 1 ? 'Sources' : 'Source' ) . '</span>' . self::links_html( $urls ) . '</p>';
	}

	private static function section( $heading, $text, array $urls, $reporting = '' ) {
		return '<section class="ng-story"><h2 class="arch">' . self::esc( $heading ) . '</h2>' . self::paragraphs_html( $text )
			. self::source_line( $urls, $reporting ) . '</section>';
	}

	public static function correction_text( array $content ) {
		$text = isset( $content['correction']['text'] ) ? $content['correction']['text'] : '';
		if ( '' === $text ) {
			return '';
		}
		$date = isset( $content['correction']['date'] ) ? $content['correction']['date'] : '';
		return 'Correction' . ( '' !== $date ? ', ' . $date : '' ) . ': ' . $text;
	}

	public static function render( array $c ) {
		$out = '<div id="transcript" class="ng-body">';
		foreach ( $c['stories'] as $s ) {
			$out .= self::section( $s['name'], $s['text'], $s['urls'], $s['reporting'] );
		}
		if ( '' !== $c['markets']['text'] ) {
			$out .= self::section( 'Edtech Market Movement Today', $c['markets']['text'], $c['markets']['urls'] );
		}
		if ( '' !== $c['watch']['text'] ) {
			$out .= self::section( 'What To Watch For Tomorrow', $c['watch']['text'], $c['watch']['urls'] );
		}
		foreach ( array( $c['closing'], self::correction_text( $c ) ) as $note ) {
			if ( '' !== $note ) {
				$out .= '<section class="ng-story ng-note">' . self::paragraphs_html( $note ) . '</section>';
			}
		}
		return $out . '</div>';
	}

	/** The same words as simple HTML for the post's content field (on-site search, feeds, the news schema). */
	public static function post_content( array $c ) {
		$parts = array();
		if ( '' !== $c['summary'] ) {
			$parts[] = self::paragraphs_html( $c['summary'] );
		}
		foreach ( $c['stories'] as $s ) {
			$parts[] = '<h2>' . self::esc( $s['name'] ) . '</h2>' . self::paragraphs_html( $s['text'] )
				. ( '' !== $s['reporting'] ? self::paragraphs_html( $s['reporting'] ) : '' );
		}
		foreach ( array( $c['markets']['text'], $c['watch']['text'], $c['closing'], self::correction_text( $c ) ) as $text ) {
			if ( '' !== $text ) {
				$parts[] = self::paragraphs_html( $text );
			}
		}
		return implode( "\n", $parts );
	}

	/** Story names in order (LinkedIn's list and anything else that names the stories). */
	public static function story_names( array $c ) {
		return array_values( array_filter( array_map( function ( $s ) { return $s['name']; }, $c['stories'] ) ) );
	}

	/* ------------------------------------------------------------------ WordPress glue */

	/** The stored content, or null when the episode has none yet. */
	public static function get( $episode_id ) {
		$raw = get_post_meta( (int) $episode_id, self::META, true );
		if ( ! is_string( $raw ) || '' === $raw ) {
			return null;
		}
		$data = json_decode( $raw, true );
		return is_array( $data ) ? self::sanitize( $data ) : null;
	}

	public static function save( $episode_id, array $content ) {
		// update_post_meta strips one level of slashes, which would break the JSON.
		update_post_meta( (int) $episode_id, self::META, wp_slash( wp_json_encode( self::sanitize( $content ) ) ) );
	}
}
