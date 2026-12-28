<?php
/**
 * What an editor can change on the Newscast screen, and what a change does (2026-12-28).
 *
 * The rule: save only what was modified. A field is compared with what the form showed when it was opened; only a field the
 * editor changed is written, and nothing else is rewritten or carried across to other fields. A changed field is remembered in
 * ng_edited_fields so no later publish or regeneration puts the generated text back.
 *
 * The website is updated at once. Text already sent to Captivate, YouTube or LinkedIn is queued on the episode
 * (ng_pending_pushes) and the background job sends just the changed fields.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Newscast_Fields {

	const EDITED  = 'ng_edited_fields';
	const PUSHES  = 'ng_pending_pushes';
	const HISTORY = 'ng_history';

	const HISTORY_LIMIT = 30;

	/** Where a field already published is shown, so a change to it must be sent there. */
	const PUSH_MAP = array(
		'captivate_title'     => array( 'captivate', 'title' ),
		'captivate_notes'     => array( 'captivate', 'notes' ),
		'youtube_title'       => array( 'youtube', 'title' ),
		'youtube_description' => array( 'youtube', 'description' ),
		'youtube_tags'        => array( 'youtube', 'tags' ),
		'linkedin_text'       => array( 'linkedin', 'text' ),
	);

	const PICTURES = array( 'ng_image_square_id' => 'square', 'ng_image_16x9_id' => '16x9', 'ng_image_1200x630_id' => '1200x630' );

	/** What the background job writes => the editor's field that, once edited, the job may no longer overwrite. */
	const GUARDED = array(
		'ng_meta_aioseo_title'       => array( 'seo_title' ),
		'ng_meta_aioseo_description' => array( 'seo_description' ),
		'ng_meta_website_excerpt'    => array( 'excerpt' ),
		'ng_meta_captivate_title'    => array( 'captivate_title' ),
		'ng_meta_captivate_notes'    => array( 'captivate_notes' ),
		'ng_meta_youtube_title'      => array( 'youtube_title' ),
		'ng_meta_youtube_description' => array( 'youtube_description' ),
		'ng_meta_youtube_tags'       => array( 'youtube_tags' ),
		'ng_youtube_description_live' => array( 'youtube_description' ),
		'ng_linkedin_text'           => array( 'linkedin_text' ),
		'ng_headline'                => array( 'headline' ),
		'ng_entities'                => array( 'tags' ),
		'ng_page_content'            => Net_Gain_Episode_Content::SECTIONS,
		'ng_image_square_id'         => array( 'image_square' ),
		'ng_image_16x9_id'           => array( 'image_16x9' ),
		'ng_image_1200x630_id'       => array( 'image_1200x630' ),
	);

	private static $from_rest = false;

	public static function register() {
		add_action( 'added_post_meta', array( __CLASS__, 'picture_changed' ), 10, 4 );
		add_action( 'updated_post_meta', array( __CLASS__, 'picture_changed' ), 10, 4 );
		add_filter( 'rest_pre_dispatch', array( __CLASS__, 'note_request' ), 10, 3 );
		add_filter( 'update_post_metadata', array( __CLASS__, 'keep_edit' ), 10, 3 );
		add_filter( 'add_post_metadata', array( __CLASS__, 'keep_edit' ), 10, 3 );
	}

	public static function note_request( $result, $server, $request ) {
		$route = $request->get_route();
		if ( 0 === strpos( $route, '/wp/v2/ng_episode' ) || 0 === strpos( $route, '/net-gain/v1/' ) ) {
			self::$from_rest = true;
		}
		return $result;
	}

	/**
	 * The background job reaches episodes only through the REST API (the Newscast screen does not), so one rule here covers
	 * every step of it: a field an editor has changed stays as they left it, and the write is quietly skipped.
	 */
	public static function keep_edit( $check, $object_id, $meta_key ) {
		if ( ! self::$from_rest || ! isset( self::GUARDED[ $meta_key ] ) || Net_Gain_Show_Tags::is_syncing() ) {
			return $check;
		}
		$edited = get_post_meta( $object_id, self::EDITED, true );
		return is_array( $edited ) && array_intersect( self::GUARDED[ $meta_key ], $edited ) ? true : $check;
	}

	/** An editor asking for new pictures releases the ones they had put there. */
	public static function release( $episode_id, array $keys ) {
		$edited = get_post_meta( $episode_id, self::EDITED, true );
		if ( is_array( $edited ) ) {
			update_post_meta( $episode_id, self::EDITED, array_values( array_diff( $edited, $keys ) ) );
		}
	}

	/**
	 * Wherever a changed picture is already on show, it changes there too: the page's cover art, the podcast art in
	 * Captivate, the thumbnails on YouTube. Covers both an upload and a picture redrawn by the background job.
	 */
	public static function picture_changed( $meta_id, $episode_id, $meta_key, $value ) {
		if ( ! isset( self::PICTURES[ $meta_key ] ) || 'ng_episode' !== get_post_type( $episode_id ) || ! (int) $value ) {
			return;
		}
		if ( 'ng_image_square_id' === $meta_key ) {
			$post = self::podcast_post( $episode_id );
			if ( $post ) {
				update_post_meta( $post->ID, 'cover_image_id', (int) $value );
			}
			self::push( $episode_id, 'captivate', 'picture' );
		}
		if ( 'ng_image_16x9_id' === $meta_key ) {
			self::push( $episode_id, 'youtube', 'picture' );
			foreach ( self::clips( $episode_id ) as $clip ) {
				self::push( $episode_id, 'clips', $clip['video_id'] . ':picture' );
			}
		}
	}

	/* ------------------------------------------------------------------ pure */

	/** The same text for comparison whatever the browser did to line endings or the ends. */
	public static function norm( $value ) {
		return Net_Gain_Episode_Content::tidy( (string) $value );
	}

	/** What the form carries beside each box, to tell a box the editor changed from one the record changed underneath. */
	public static function stamp( $value ) {
		return md5( self::norm( is_array( $value ) ? wp_json_encode( $value ) : $value ) );
	}

	public static function changed( $submitted, $stamp ) {
		return '' !== (string) $stamp && self::stamp( $submitted ) !== (string) $stamp;
	}

	/** Captivate show-notes HTML as an editable box: blank lines between paragraphs, **bold**, [words](address). */
	public static function notes_to_text( $html ) {
		$t = (string) $html;
		$t = preg_replace_callback(
			'#<a\b[^>]*href=(["\'])(.*?)\1[^>]*>(.*?)</a>#is',
			function ( $m ) {
				$href  = html_entity_decode( $m[2], ENT_QUOTES, 'UTF-8' );
				$words = strip_tags( $m[3] );
				return html_entity_decode( $words, ENT_QUOTES, 'UTF-8' ) === $href ? $words : '[' . $words . '](' . $m[2] . ')';
			},
			$t
		);
		$t = preg_replace( '#<(strong|b)\b[^>]*>(.*?)</\1>#is', '**$2**', $t );
		$t = preg_replace( '#<(em|i)\b[^>]*>(.*?)</\1>#is', '_{$2}_', $t );
		$t = preg_replace( '#</(p|li|h[1-6]|ul|ol)>\s*#i', "\n\n", $t );
		$t = preg_replace( '#<li\b[^>]*>#i', '- ', $t );
		$t = preg_replace( '#<br\s*/?>\s*#i', "\n", $t );
		return Net_Gain_Episode_Content::tidy( html_entity_decode( strip_tags( $t ), ENT_QUOTES | ENT_HTML5, 'UTF-8' ) );
	}

	public static function text_to_notes( $text ) {
		$out = '';
		foreach ( preg_split( '/\n\s*\n/', Net_Gain_Episode_Content::tidy( $text ) ) as $p ) {
			if ( '' === trim( $p ) ) {
				continue;
			}
			$h = htmlspecialchars( trim( $p ), ENT_NOQUOTES, 'UTF-8' );
			$h = preg_replace_callback(
				'#\[([^\]]+)\]\((https?://[^\s)]+)\)|(?<![("\'>\]])(https?://[^\s<]+[^\s<.,;:!?)])#u',
				function ( $m ) {
					if ( ! empty( $m[2] ) ) {
						return '<a href="' . str_replace( '"', '%22', $m[2] ) . '">' . $m[1] . '</a>';
					}
					return '<a href="' . str_replace( '"', '%22', $m[3] ) . '" rel="nofollow">' . $m[3] . '</a>';
				},
				$h
			);
			$h    = preg_replace( '/\*\*(.+?)\*\*/u', '<strong>$1</strong>', $h );
			$h    = preg_replace( '/_\{(.+?)\}_/u', '<em>$1</em>', $h );
			$out .= '<p>' . str_replace( "\n", '<br>', $h ) . '</p>';
		}
		return $out;
	}

	/** WordPress's tag box splits on commas, so a comma inside a name is shown as this look-alike and turned back on save. */
	const COMMA_STANDIN = "\xE2\x80\x9A";

	public static function tag_for_box( $name ) {
		return str_replace( ',', self::COMMA_STANDIN, (string) $name );
	}

	public static function tags_from_line( $line ) {
		$out = array();
		foreach ( explode( ',', (string) $line ) as $tag ) {
			$tag = trim( preg_replace( '/\s+/u', ' ', str_replace( self::COMMA_STANDIN, ',', $tag ) ) );
			if ( '' !== $tag ) {
				$out[] = $tag;
			}
		}
		return array_values( array_unique( $out ) );
	}

	/** Adds fields to the queue for one destination, keeping what is already waiting there. */
	public static function queue( array $pushes, $destination, $field, $now ) {
		$entry  = isset( $pushes[ $destination ] ) ? $pushes[ $destination ] : array( 'fields' => array() );
		$fields = array_values( array_unique( array_merge( (array) $entry['fields'], array( $field ) ) ) );
		$pushes[ $destination ] = array(
			'fields'   => $fields,
			'seq'      => (int) ( isset( $entry['seq'] ) ? $entry['seq'] : 0 ) + 1,
			'attempts' => 0,
			'error'    => '',
			'queued'   => $now,
		);
		return $pushes;
	}

	/* ------------------------------------------------------------------ reading */

	private static function meta( $episode_id, $key ) {
		return (string) get_post_meta( $episode_id, $key, true );
	}

	public static function podcast_post( $episode_id ) {
		$id   = (int) get_post_meta( $episode_id, 'ng_website_post_id', true );
		$post = $id ? get_post( $id ) : null;
		return $post && 'trash' !== $post->post_status ? $post : null;
	}

	/** The clips made from the episode: [ {story, video_id, title, description, tags[]} ]. */
	public static function clips( $episode_id ) {
		$list = json_decode( self::meta( $episode_id, 'ng_youtube_clips' ), true );
		return is_array( $list ) ? $list : array();
	}

	/** The page's stored words; built from the published page the first time it is needed. */
	public static function content( $episode_id ) {
		$stored = Net_Gain_Episode_Content::get( $episode_id );
		if ( $stored ) {
			return $stored;
		}
		$post = self::podcast_post( $episode_id );
		if ( $post ) {
			$parsed = Net_Gain_Episode_Body::for_post( $post->ID );
			if ( $parsed ) {
				return Net_Gain_Episode_Content::from_parsed( $parsed );
			}
		}
		return null;
	}

	/** Every single-box field as the form shows it. */
	public static function values( $episode_id ) {
		$post = self::podcast_post( $episode_id );
		$tags = get_post_meta( $episode_id, 'ng_meta_youtube_tags', true );
		$full = self::meta( $episode_id, 'ng_youtube_description_live' );
		$headline = self::meta( $episode_id, 'ng_headline' );
		if ( '' === $headline ) {
			$headline = $post ? html_entity_decode( $post->post_title, ENT_QUOTES, 'UTF-8' ) : self::meta( $episode_id, 'ng_meta_aioseo_title' );
		}
		return array(
			'headline'            => $headline,
			'excerpt'             => $post ? html_entity_decode( $post->post_excerpt, ENT_QUOTES, 'UTF-8' ) : self::meta( $episode_id, 'ng_meta_website_excerpt' ),
			'seo_title'           => self::meta( $episode_id, 'ng_meta_aioseo_title' ),
			'seo_description'     => self::meta( $episode_id, 'ng_meta_aioseo_description' ),
			'captivate_title'     => self::meta( $episode_id, 'ng_meta_captivate_title' ),
			'captivate_notes'     => self::notes_to_text( self::meta( $episode_id, 'ng_meta_captivate_notes' ) ),
			'youtube_title'       => self::meta( $episode_id, 'ng_meta_youtube_title' ),
			'youtube_description' => '' !== $full ? $full : self::meta( $episode_id, 'ng_meta_youtube_description' ),
			'youtube_tags'        => implode( ', ', is_array( $tags ) ? $tags : array() ),
			'linkedin_text'       => self::meta( $episode_id, 'ng_linkedin_text' ),
		);
	}

	public static function is_published_to( $episode_id, $destination ) {
		if ( 'captivate' === $destination ) {
			return '' !== self::meta( $episode_id, 'ng_url_captivate' );
		}
		if ( 'youtube' === $destination || 'clips' === $destination ) {
			return '' !== self::meta( $episode_id, 'ng_youtube_video_id' );
		}
		if ( 'linkedin' === $destination ) {
			return '' !== self::meta( $episode_id, 'ng_linkedin_post_urn' );
		}
		return false;
	}

	/* ------------------------------------------------------------------ writing */

	public static function mark_edited( $episode_id, array $keys ) {
		if ( ! $keys ) {
			return;
		}
		$edited = get_post_meta( $episode_id, self::EDITED, true );
		$edited = array_values( array_unique( array_merge( is_array( $edited ) ? $edited : array(), $keys ) ) );
		update_post_meta( $episode_id, self::EDITED, $edited );
	}

	public static function is_edited( $episode_id, $key ) {
		$edited = get_post_meta( $episode_id, self::EDITED, true );
		return is_array( $edited ) && in_array( $key, $edited, true );
	}

	/** Keeps the earlier wording of everything a save changes. */
	public static function remember( $episode_id, array $before, $user_id ) {
		if ( ! $before ) {
			return;
		}
		$history = get_post_meta( $episode_id, self::HISTORY, true );
		$history = is_array( $history ) ? $history : array();
		array_unshift( $history, array( 'at' => current_time( 'mysql' ), 'user' => (int) $user_id, 'before' => $before ) );
		update_post_meta( $episode_id, self::HISTORY, wp_slash( array_slice( $history, 0, self::HISTORY_LIMIT ) ) );
	}

	/** Queues a changed field for a destination that already has the episode. */
	public static function push( $episode_id, $destination, $field ) {
		if ( ! self::is_published_to( $episode_id, $destination ) ) {
			return;
		}
		$pushes = get_post_meta( $episode_id, self::PUSHES, true );
		update_post_meta( $episode_id, self::PUSHES, wp_slash( self::queue( is_array( $pushes ) ? $pushes : array(), $destination, $field, time() ) ) );
	}

	/** A newly typed tag waiting to be given a type. */
	public static function queue_tag_kind( $episode_id, $term_id, $name ) {
		$pushes = get_post_meta( $episode_id, self::PUSHES, true );
		$pushes = self::queue( is_array( $pushes ) ? $pushes : array(), 'tags', (int) $term_id . ':' . $name, time() );
		update_post_meta( $episode_id, self::PUSHES, wp_slash( $pushes ) );
	}

	private static function set_meta( $episode_id, $key, $value ) {
		update_post_meta( $episode_id, $key, wp_slash( $value ) );
	}

	private static function update_post_fields( $episode_id, array $fields ) {
		$post = self::podcast_post( $episode_id );
		if ( ! $post ) {
			return;
		}
		// wp_update_post keeps the address (post_name) as it is when only these fields are given.
		wp_update_post( wp_slash( array_merge( array( 'ID' => $post->ID ), $fields ) ) );
	}

	/**
	 * Applies the fields that changed. $changes = field => new value as typed. Returns the keys written.
	 */
	public static function apply( $episode_id, array $changes, $user_id ) {
		if ( ! $changes ) {
			return array();
		}
		$current = self::values( $episode_id );
		$before  = array();
		$written = array();
		foreach ( $changes as $key => $value ) {
			if ( ! array_key_exists( $key, $current ) ) {
				continue;
			}
			$value          = self::norm( $value );
			$before[ $key ] = $current[ $key ];
			$written[]      = $key;
			switch ( $key ) {
				case 'headline':
					self::set_meta( $episode_id, 'ng_headline', $value );
					self::update_post_fields( $episode_id, array( 'post_title' => $value ) );
					break;
				case 'excerpt':
					self::set_meta( $episode_id, 'ng_meta_website_excerpt', $value );
					self::update_post_fields( $episode_id, array( 'post_excerpt' => $value ) );
					break;
				case 'seo_title':
				case 'seo_description':
					// The page heading was following the search title; fix it where it is before the search title moves.
					if ( 'seo_title' === $key && '' === self::meta( $episode_id, 'ng_headline' ) && '' !== $current['headline'] ) {
						self::set_meta( $episode_id, 'ng_headline', $current['headline'] );
					}
					self::set_meta( $episode_id, 'seo_title' === $key ? 'ng_meta_aioseo_title' : 'ng_meta_aioseo_description', $value );
					update_post_meta( $episode_id, 'ng_seo_hand_edited', current_time( 'mysql' ) );
					$post = self::podcast_post( $episode_id );
					if ( $post ) {
						Net_Gain_AIOSEO_Integration::sync_post( $post->ID, $episode_id );
					}
					break;
				case 'captivate_title':
					self::set_meta( $episode_id, 'ng_meta_captivate_title', $value );
					break;
				case 'captivate_notes':
					self::set_meta( $episode_id, 'ng_meta_captivate_notes', self::text_to_notes( $value ) );
					break;
				case 'youtube_title':
					self::set_meta( $episode_id, 'ng_meta_youtube_title', $value );
					break;
				case 'youtube_description':
					// Once uploaded this box holds the whole description on YouTube; before that, the generated part of it.
					self::set_meta( $episode_id, '' !== self::meta( $episode_id, 'ng_youtube_description_live' ) ? 'ng_youtube_description_live' : 'ng_meta_youtube_description', $value );
					break;
				case 'youtube_tags':
					update_post_meta( $episode_id, 'ng_meta_youtube_tags', wp_slash( self::tags_from_line( $value ) ) );
					break;
				case 'linkedin_text':
					self::set_meta( $episode_id, 'ng_linkedin_text', $value );
					break;
			}
			if ( isset( self::PUSH_MAP[ $key ] ) ) {
				self::push( $episode_id, self::PUSH_MAP[ $key ][0], self::PUSH_MAP[ $key ][1] );
			}
		}
		self::mark_edited( $episode_id, $written );
		self::remember( $episode_id, $before, $user_id );
		return $written;
	}

	/** Applies the page sections that changed (Net_Gain_Episode_Content::SECTIONS). */
	public static function apply_content( $episode_id, array $sections, $user_id ) {
		if ( ! $sections ) {
			return array();
		}
		$content = self::content( $episode_id );
		if ( ! $content ) {
			$content = Net_Gain_Episode_Content::blank();
		}
		$before = array();
		$keys   = array();
		foreach ( $sections as $section => $value ) {
			if ( ! in_array( $section, Net_Gain_Episode_Content::SECTIONS, true ) ) {
				continue;
			}
			$before[ $section ]  = $content[ $section ];
			$content[ $section ] = $value;
			$keys[]              = $section;
		}
		Net_Gain_Episode_Content::save( $episode_id, $content );
		self::update_post_fields( $episode_id, array( 'post_content' => Net_Gain_Episode_Content::post_content( Net_Gain_Episode_Content::sanitize( $content ) ) ) );
		self::mark_edited( $episode_id, $keys );
		self::remember( $episode_id, $before, $user_id );
		return $keys;
	}

	/** Changed clip titles, descriptions or tags. $changes = video_id => array( field => value ). */
	public static function apply_clips( $episode_id, array $changes, $user_id ) {
		$clips   = self::clips( $episode_id );
		$before  = array();
		$written = false;
		foreach ( $clips as &$clip ) {
			$id = isset( $clip['video_id'] ) ? $clip['video_id'] : '';
			if ( ! isset( $changes[ $id ] ) ) {
				continue;
			}
			foreach ( $changes[ $id ] as $field => $value ) {
				if ( ! in_array( $field, array( 'title', 'description', 'tags' ), true ) ) {
					continue;
				}
				$before[ "clip {$id} {$field}" ] = isset( $clip[ $field ] ) ? $clip[ $field ] : '';
				$clip[ $field ]                  = 'tags' === $field ? self::tags_from_line( $value ) : self::norm( $value );
				self::push( $episode_id, 'clips', "{$id}:{$field}" );
				$written = true;
			}
		}
		unset( $clip );
		if ( $written ) {
			self::set_meta( $episode_id, 'ng_youtube_clips', wp_json_encode( $clips ) );
			self::remember( $episode_id, $before, $user_id );
		}
		return $written;
	}

	/** A picture chosen or uploaded by an editor. $spec is square, 16x9 or 1200x630. */
	public static function set_picture( $episode_id, $spec, $attachment_id, $user_id ) {
		$key = 'ng_image_' . $spec . '_id';
		self::remember( $episode_id, array( 'picture ' . $spec => (int) get_post_meta( $episode_id, $key, true ) ), $user_id );
		update_post_meta( $episode_id, $key, (int) $attachment_id );
		self::mark_edited( $episode_id, array( 'image_' . $spec ) );
	}
}
