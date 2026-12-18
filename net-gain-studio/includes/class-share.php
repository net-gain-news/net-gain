<?php
/**
 * Share row on episode pages (2026-12-17): LinkedIn, X, Facebook, Bluesky, email and copy-link buttons.
 *
 * Plain links to each network's own share page - no third-party scripts, nothing loads from those networks until someone
 * clicks. Each platform gets only the hashtags that suit it (research, 2026-12-17):
 *   X         #EdTech plus one more (the story's topic or company when one is on the approved list, otherwise #K12)
 *   Bluesky   #EduSky #EdTech plus that one more
 *   Facebook  #EdTech only (its share dialog takes one hashtag)
 *   LinkedIn  none: its share link cannot carry text
 * The approved list is HASHTAG_MAP below; a topic not on it adds no hashtag, so a post never carries one nobody approved.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Share {

	/** Topic / company / organization name (lowercase, ordinary hyphen) => hashtag, without the #. Edit freely. */
	const HASHTAG_MAP = array(
		// issues
		'cyberattacks'                    => 'Cybersecurity',
		'k-12 ai policy'                  => 'AIinEducation',
		'student online safety'           => 'OnlineSafety',
		'student data privacy'            => 'StudentPrivacy',
		'e-rate program'                  => 'ERate',
		// companies
		'google'                          => 'Google',
		'microsoft'                       => 'Microsoft',
		'powerschool'                     => 'PowerSchool',
		'boxlight corporation'            => 'Boxlight',
		'skillsoft corporation'           => 'Skillsoft',
		'frontline education'             => 'FrontlineEducation',
		'anthropic'                       => 'Anthropic',
		'openai'                          => 'OpenAI',
		'chegg'                           => 'Chegg',
		'duolingo'                        => 'Duolingo',
		'nerdy'                           => 'Nerdy',
		'3p learning'                     => '3PLearning',
		'tribal group'                    => 'TribalGroup',
		'character.ai'                    => 'CharacterAI',
		// organizations
		'federal communications commission' => 'FCC',
		'1edtech'                         => '1EdTech',
		'educause'                        => 'EDUCAUSE',
		'it4k12 conference'               => 'IT4K12',
	);

	private static function key( $name ) {
		return mb_strtolower( str_replace( "\xE2\x80\x91", '-', trim( (string) $name ) ), 'UTF-8' );
	}

	/**
	 * The one extra hashtag for an episode: of its tags that are on the approved list, the one named earliest in the script
	 * (a topic whose name never appears in the text, such as "Cyberattacks", comes after those that do). '' when none.
	 */
	public static function extra_hashtag( array $tags, $script_text ) {
		$text = self::key( strip_tags( (string) $script_text ) );
		$best = '';
		$rank = null;
		foreach ( $tags as $order => $tag ) {
			$k = self::key( isset( $tag['name'] ) ? $tag['name'] : '' );
			if ( '' === $k || ! isset( self::HASHTAG_MAP[ $k ] ) ) {
				continue;
			}
			$pos  = '' === $text ? false : mb_strpos( $text, $k );
			$r    = ( false === $pos ? 1000000 : $pos ) * 1000 + $order;
			if ( null === $rank || $r < $rank ) {
				$rank = $r;
				$best = self::HASHTAG_MAP[ $k ];
			}
		}
		return $best;
	}

	/** Hashtags (no #) for a platform. */
	public static function platform_hashtags( $platform, $extra ) {
		switch ( $platform ) {
			case 'x':
				return array( 'EdTech', '' !== $extra ? $extra : 'K12' );
			case 'bluesky':
				return array_values( array_filter( array( 'EduSky', 'EdTech', $extra ) ) );
			case 'facebook':
				return array( 'EdTech' );
		}
		return array();
	}

	/** The share addresses. Returns [ key => [label, href] ]. */
	public static function links( $url, $title, $extra ) {
		$q  = static function ( $s ) {
			return rawurlencode( (string) $s );
		};
		$bs = array_map( static function ( $t ) {
			return '#' . $t;
		}, self::platform_hashtags( 'bluesky', $extra ) );
		return array(
			'li' => array( 'LinkedIn', 'https://www.linkedin.com/sharing/share-offsite/?url=' . $q( $url ) ),
			'x'  => array( 'X', 'https://twitter.com/intent/tweet?url=' . $q( $url ) . '&text=' . $q( $title ) . '&hashtags=' . $q( implode( ',', self::platform_hashtags( 'x', $extra ) ) ) ),
			'fb' => array( 'Facebook', 'https://www.facebook.com/sharer/sharer.php?u=' . $q( $url ) . '&hashtag=' . $q( '#' . self::platform_hashtags( 'facebook', $extra )[0] ) ),
			'bs' => array( 'Bluesky', 'https://bsky.app/intent/compose?text=' . $q( $title . "\n" . $url . "\n" . implode( ' ', $bs ) ) ),
			'em' => array( 'Email', 'mailto:?subject=' . $q( $title ) . '&body=' . $q( $title . "\n" . $url ) ),
		);
	}

	private static function svg( $path ) {
		return '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path fill="currentColor" d="' . $path . '"/></svg>';
	}

	private static function line_icon( $inner ) {
		return '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' . $inner . '</svg>';
	}

	/** The row for one published episode. */
	public static function render( $podcast_id ) {
		$podcast_id = (int) $podcast_id;
		$url        = get_permalink( $podcast_id );
		$title      = html_entity_decode( wp_strip_all_tags( get_the_title( $podcast_id ) ), ENT_QUOTES, 'UTF-8' );
		$tags       = class_exists( 'Net_Gain_Entities' ) ? Net_Gain_Entities::tags_for( $podcast_id ) : array();
		$extra      = self::extra_hashtag( $tags, get_post_field( 'post_content', $podcast_id ) );
		$icons      = array(
			'li' => self::svg( 'M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433c-1.144 0-2.063-.926-2.063-2.065 0-1.138.92-2.063 2.063-2.063 1.14 0 2.064.925 2.064 2.063 0 1.139-.925 2.065-2.064 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z' ),
			'x'  => self::svg( 'M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z' ),
			'fb' => self::svg( 'M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z' ),
			'bs' => self::svg( 'M5.202 2.857C7.954 4.922 10.913 9.11 12 11.358c1.087-2.247 4.046-6.436 6.798-8.501C20.783 1.366 24 .213 24 3.883c0 .732-.42 6.156-.667 7.037-.856 3.061-3.978 3.842-6.755 3.37 4.854.826 6.089 3.562 3.422 6.299-5.065 5.196-7.28-1.304-7.847-2.97-.104-.305-.152-.448-.153-.327 0-.121-.05.022-.153.327-.568 1.666-2.782 8.166-7.847 2.97-2.667-2.737-1.432-5.473 3.422-6.3-2.777.473-5.899-.308-6.755-3.369C.42 10.04 0 4.615 0 3.883c0-3.67 3.217-2.517 5.202-1.026' ),
			'em' => self::line_icon( '<rect x="3" y="5" width="18" height="14" rx="1"/><path d="m3.5 6.5 8.5 7 8.5-7"/>' ),
		);
		$out = '<div class="ng-share"><span class="mono ng-share-l">Share this newscast</span><div class="ng-share-links">';
		foreach ( self::links( $url, $title, $extra ) as $key => $row ) {
			$out .= '<a class="ng-sb ng-sb-' . $key . '" href="' . esc_url( $row[1] ) . '" target="_blank" rel="noopener nofollow" aria-label="Share on ' . esc_attr( $row[0] ) . '" title="Share on ' . esc_attr( $row[0] ) . '">' . $icons[ $key ] . '</a>';
		}
		$out .= '<button type="button" class="ng-sb ng-sb-cp" data-url="' . esc_attr( $url ) . '" aria-label="Copy link" title="Copy link">'
			. self::line_icon( '<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>' ) . '</button>';
		$out .= '</div></div>';
		$out .= '<script>(function(){var b=document.querySelector(".ng-sb-cp");if(!b)return;b.addEventListener("click",function(){var t=b.getAttribute("data-url");function done(){b.setAttribute("title","Link copied");b.setAttribute("aria-label","Link copied");setTimeout(function(){b.setAttribute("title","Copy link");b.setAttribute("aria-label","Copy link")},2000)}if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(done,function(){window.prompt("Copy this link",t)})}else{window.prompt("Copy this link",t)}})})();</script>';
		return $out;
	}
}
