<?php
/**
 * News-article structured data for episode pages (2026-10-09, revised 2026-10-10).
 *
 * AIOSEO's podcast post-type default is Article / NewsArticle, which gives each episode a NewsArticle node with
 * headline, author, dates and section. Two things Google's article guidance recommends were missing, and this
 * fills them in through AIOSEO's own `aioseo_schema_output` filter (no second JSON-LD block):
 *
 *   - image: the episode's own art (1200x630 first, then 16:9 and square), which hangs off the internal ng_episode
 *     post rather than the public post, so AIOSEO could not find it.
 *   - The publisher stays the SITE's organization ("Net Gain News"), not the individual show - Google News keys a
 *     publication to the website and names it from the site name, so the sitemap, the publisher and the site name
 *     all agree. Its logo is the one set in AIOSEO (Search Appearance > Organization logo). The show stays visible
 *     as the NewsArticle's articleSection and the episode's PodcastSeries.
 *
 *   - description: AIOSEO leaves the NewsArticle without one. It is filled from the episode's own SEO description
 *     (ng_meta_aioseo_description, the text already used as the page's meta description), falling back to the
 *     episode excerpt, so every published episode - and every future one - carries it with no per-episode step.
 *
 *   - audio: an AudioObject on the NewsArticle (contentUrl, encodingFormat, duration from the served file's own
 *     attachment metadata, so it always matches the file a listener gets). The PodcastEpisode block
 *     (class-schema-output.php) carries the same AudioObject.
 *
 *   - headquarters: the site Organization gets a PostalAddress of region and country only (BC, CA) on every page -
 *     deliberately no street, city or phone.
 *
 * The BreadcrumbList is rewritten to Home > show > <listing page title> > episode (see context()).
 *
 * Nothing changes for an episode without art.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_News_Schema {

	public static function register() {
		add_filter( 'aioseo_schema_output', array( __CLASS__, 'enrich_graph' ), 20 );
	}

	/** Region and country only, by the operator's choice. */
	public static function headquarters() {
		return array( '@type' => 'PostalAddress', 'addressRegion' => 'BC', 'addressCountry' => 'CA' );
	}

	public static function enrich_graph( $graphs ) {
		if ( ! is_array( $graphs ) ) {
			return $graphs;
		}

		$context = array( 'address' => self::headquarters() );

		if ( is_singular( 'podcast' ) ) {
			$episode_id = (int) get_post_meta( get_the_ID(), '_ng_source_episode_id', true );
			if ( $episode_id ) {
				$context = array_merge( $context, self::context( $episode_id ) );
			}
		}

		return self::apply( $graphs, $context );
	}

	/**
	 * The episode's audio as the page serves it: the public post's audio file, with the length WordPress read from
	 * that very file (the stored Captivate length includes the post-roll the website copy does not have). Null when
	 * the episode has no audio yet.
	 */
	public static function audio_context( $post_id, $episode_id ) {
		$attachment_id = $episode_id ? (int) get_post_meta( $episode_id, 'ng_audio_attachment_id', true ) : 0;
		$url           = (string) get_post_meta( $post_id, 'audio_file', true );
		if ( '' === $url && $attachment_id ) {
			$url = (string) wp_get_attachment_url( $attachment_id );
		}
		if ( '' === $url ) {
			return null;
		}

		$seconds = 0;
		$mime    = 'audio/mpeg';
		if ( $attachment_id ) {
			$meta    = wp_get_attachment_metadata( $attachment_id );
			$seconds = is_array( $meta ) && ! empty( $meta['length'] ) ? (int) $meta['length'] : 0;
			$type    = get_post_mime_type( $attachment_id );
			if ( $type ) {
				$mime = $type;
			}
		}

		return array( 'url' => $url, 'seconds' => $seconds, 'mime' => $mime );
	}

	/** Pure: schema.org duration (ISO 8601) from whole seconds, '' when unknown. */
	public static function iso_duration( $seconds ) {
		$seconds = (int) $seconds;
		if ( $seconds <= 0 ) {
			return '';
		}
		$h = intdiv( $seconds, 3600 );
		$m = intdiv( $seconds % 3600, 60 );
		$s = $seconds % 60;
		return 'PT' . ( $h ? $h . 'H' : '' ) . ( $m ? $m . 'M' : '' ) . ( $s || ( ! $h && ! $m ) ? $s . 'S' : '' );
	}

	/** Pure: the AudioObject node. $parts = array( 'id', 'name', 'description', 'published' ). */
	public static function audio_object( array $audio, array $parts ) {
		$object = array(
			'@type'          => 'AudioObject',
			'@id'            => $parts['id'],
			'name'           => $parts['name'],
			'contentUrl'     => $audio['url'],
			'encodingFormat' => $audio['mime'],
			'inLanguage'     => 'en-US',
		);
		if ( ! empty( $parts['description'] ) ) {
			$object['description'] = $parts['description'];
		}
		$duration = self::iso_duration( $audio['seconds'] );
		if ( '' !== $duration ) {
			$object['duration'] = $duration;
		}
		if ( ! empty( $parts['published'] ) ) {
			$object['uploadDate'] = $parts['published'];
		}
		return $object;
	}

	/** Everything the graph needs, read from WordPress: the episode's images. Pure data out. */
	private static function context( $episode_id ) {
		$context = array( 'images' => array(), 'breadcrumbs' => array(), 'description' => '', 'audio' => null );
		$context['audio'] = self::audio_context( get_the_ID(), $episode_id );

		$description = trim( (string) get_post_meta( $episode_id, 'ng_meta_aioseo_description', true ) );
		if ( '' === $description ) {
			$description = trim( wp_strip_all_tags( get_the_excerpt() ) );
		}
		$context['description'] = $description;

		foreach ( array( 'ng_image_1200x630_id', 'ng_image_16x9_id', 'ng_image_square_id' ) as $key ) {
			$attachment_id = (int) get_post_meta( $episode_id, $key, true );
			$src           = $attachment_id ? wp_get_attachment_image_src( $attachment_id, 'full' ) : false;
			if ( $src ) {
				$context['images'][] = array( 'url' => $src[0], 'width' => (int) $src[1], 'height' => (int) $src[2] );
			}
		}

		// Breadcrumbs: Home > the show > the show's listing page > this episode. The listing page's own title is the crumb's name
		// ("Newscasts"), so the markup and the page it links to always agree. AIOSEO's own trail points at the /podcast/ and
		// /series/ archive pages, which are duplicates of the show and episode list pages and are kept out of search.
		$terms = get_the_terms( get_the_ID(), 'series' );
		$term  = ( ! empty( $terms ) && ! is_wp_error( $terms ) ) ? $terms[0] : null;
		if ( $term ) {
			$show_page     = get_page_by_path( $term->slug );
			$episodes_page = get_page_by_path( $term->slug . '/episodes' );
			if ( $show_page && $episodes_page ) {
				$context['breadcrumbs'] = array(
					array( 'name' => 'Home', 'url' => home_url( '/' ) ),
					array( 'name' => $term->name, 'url' => get_permalink( $show_page ) ),
					array( 'name' => html_entity_decode( get_the_title( $episodes_page ), ENT_QUOTES, 'UTF-8' ), 'url' => get_permalink( $episodes_page ) ),
					array( 'name' => html_entity_decode( get_the_title(), ENT_QUOTES, 'UTF-8' ), 'url' => '' ),
				);
			}
		}

		return $context;
	}

	/**
	 * Pure: add image to every NewsArticle node.
	 * $context = array( 'images' => list of array(url,width,height), ... ).
	 */
	public static function apply( array $graphs, array $context ) {
		$organization_id = home_url( '/#organization' );

		foreach ( $graphs as $i => $node ) {
			if ( ! is_array( $node ) ) {
				continue;
			}

			if ( isset( $node['@type'] ) && 'BreadcrumbList' === $node['@type'] && ! empty( $context['breadcrumbs'] ) ) {
				$items = array();
				foreach ( array_values( $context['breadcrumbs'] ) as $position => $crumb ) {
					$item = array( '@type' => 'ListItem', 'position' => $position + 1, 'name' => $crumb['name'] );
					if ( '' !== $crumb['url'] ) {
						$item['item'] = $crumb['url'];
					}
					$items[] = $item;
				}
				$node['itemListElement'] = $items;
				$graphs[ $i ]            = $node;
			}

			if ( self::is_news_article( $node ) && ! empty( $context['images'] ) ) {
				$node['image'] = array_map( array( __CLASS__, 'image_object' ), $context['images'] );
				$graphs[ $i ]  = $node;
			}

			if ( self::is_news_article( $node ) && empty( $node['description'] ) && ! empty( $context['description'] ) ) {
				$node['description'] = $context['description'];
				$graphs[ $i ]        = $node;
			}

			if ( self::is_news_article( $node ) && ! empty( $context['audio'] ) && empty( $node['audio'] ) ) {
				$base          = isset( $node['@id'] ) ? preg_replace( '/#.*$/', '', $node['@id'] ) : '';
				$node['audio'] = self::audio_object( $context['audio'], array(
					'id'          => $base . '#audio',
					'name'        => isset( $node['headline'] ) ? $node['headline'] : '',
					'description' => isset( $node['description'] ) ? $node['description'] : '',
					'published'   => isset( $node['datePublished'] ) ? $node['datePublished'] : '',
				) );
				$graphs[ $i ]  = $node;
			}

			if ( isset( $node['@id'], $node['@type'] ) && $organization_id === $node['@id'] && 'Organization' === $node['@type']
				&& empty( $node['address'] ) && ! empty( $context['address'] ) ) {
				$node['address'] = $context['address'];
				$graphs[ $i ]    = $node;
			}
		}

		return $graphs;
	}

	private static function is_news_article( array $node ) {
		$type = isset( $node['@type'] ) ? $node['@type'] : '';
		return in_array( 'NewsArticle', (array) $type, true );
	}

	private static function image_object( array $image, $id = null ) {
		$object = array(
			'@type'  => 'ImageObject',
			'url'    => $image['url'],
			'width'  => $image['width'],
			'height' => $image['height'],
		);
		if ( $id ) {
			$object['@id'] = $id;
		}
		return $object;
	}
}
