<?php
/**
 * The Newscast screen (2026-12-28): everything about one newscast on one screen, for the show's anchors and administrators.
 * It replaces the separate "Episode settings" and "Episode content" screens.
 *
 * Every box is filled by the background job; an editor changes only what they choose, and saving writes only what they
 * changed (class-newscast-fields.php).
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Newscast_Page {

	const SLUG   = 'net-gain-episode-detail'; // the old "Episode settings" address, so existing links keep working
	const ACTION = 'ng_save_newscast';
	const NONCE  = 'ng_newscast_nonce';

	const PICTURES = array(
		'square'   => array( 'Podcast art', '3000 × 3000', 'Captivate and podcast apps; website cover art.', 1400, 1.0 ),
		'16x9'     => array( 'Video thumbnail', '1280 × 720', 'YouTube and the daily email.', 1280, 1.7778 ),
		'1200x630' => array( 'Website picture', '1200 × 630', 'Episode page, newscast lists, link previews and LinkedIn.', 1200, 1.9048 ),
	);

	public static function register() {
		add_action( 'admin_post_' . self::ACTION, array( __CLASS__, 'save' ) );
		add_filter( 'get_edit_post_link', array( __CLASS__, 'edit_link' ), 10, 2 );
		add_action( 'add_meta_boxes_podcast', array( __CLASS__, 'add_editor_box' ) );
		add_action( 'rest_after_insert_podcast', array( __CLASS__, 'keep_editor_edits' ), 10, 2 );
		add_action( 'post_updated', array( __CLASS__, 'keep_quick_edits' ), 10, 3 );
		add_filter( 'wp_insert_post_data', array( __CLASS__, 'keep_paragraphs' ), 10, 2 );
		add_filter( 'ajax_term_search_results', array( __CLASS__, 'suggestions' ), 10, 2 );
	}

	public static function url( $episode_id, array $args = array() ) {
		return add_query_arg( array_merge( array( 'page' => self::SLUG, 'episode_id' => (int) $episode_id ), $args ), admin_url( 'admin.php' ) );
	}

	/** WordPress's own editor for a newscast's public page: publish date, address, SEO panel and the other standard settings. */
	public static function wp_editor_url( $post_id ) {
		return admin_url( 'post.php?post=' . (int) $post_id . '&action=edit' );
	}

	/** Pure: should an "Edit" link to a newscast's page lead to this screen? Not while the editor is saving its own boxes. */
	public static function sends_here( $method, array $query ) {
		return 'GET' === $method && ! isset( $query['meta-box-loader'] );
	}

	private static function episode_of( $post_id ) {
		$episode_id = 'podcast' === get_post_type( $post_id ) ? (int) get_post_meta( $post_id, '_ng_source_episode_id', true ) : 0;
		return $episode_id && get_post( $episode_id ) ? $episode_id : 0;
	}

	/** "Edit" links (the page's admin bar, post lists) open this screen; WordPress's editor is reached from it. */
	public static function edit_link( $link, $post_id ) {
		$method = isset( $_SERVER['REQUEST_METHOD'] ) ? sanitize_text_field( wp_unslash( $_SERVER['REQUEST_METHOD'] ) ) : '';
		if ( ! self::sends_here( $method, $_GET ) ) { // phpcs:ignore WordPress.Security.NonceVerification.Recommended
			return $link;
		}
		$episode_id = self::episode_of( $post_id );
		return $episode_id ? self::url( $episode_id ) : $link;
	}

	/** A headline or short summary changed in WordPress's editor is kept on the newscast, so this screen and a republish agree. */
	public static function keep_editor_edits( $post, $request ) {
		$episode_id = self::episode_of( $post->ID );
		if ( $episode_id ) {
			self::keep( $episode_id, $post, null !== $request->get_param( 'title' ), null !== $request->get_param( 'excerpt' ) );
		}
	}

	/** The same for Quick Edit in the post list. */
	public static function keep_quick_edits( $post_id, $after, $before ) {
		$episode_id = doing_action( 'wp_ajax_inline-save' ) ? self::episode_of( $post_id ) : 0;
		if ( $episode_id ) {
			self::keep( $episode_id, $after, $after->post_title !== $before->post_title, $after->post_excerpt !== $before->post_excerpt );
		}
	}

	private static function keep( $episode_id, $post, $title, $excerpt ) {
		$fields = array();
		if ( $title ) {
			$fields['headline'] = array( 'ng_headline', $post->post_title );
		}
		if ( $excerpt ) {
			$fields['excerpt'] = array( 'ng_meta_website_excerpt', $post->post_excerpt );
		}
		foreach ( $fields as $key => $field ) {
			$value = trim( html_entity_decode( $field[1], ENT_QUOTES, 'UTF-8' ) );
			if ( '' !== $value ) {
				update_post_meta( $episode_id, $field[0], wp_slash( $value ) );
				Net_Gain_Newscast_Fields::mark_edited( $episode_id, array( $key ) );
			}
		}
	}

	/** Pure: is this page text plain blocks that have lost their paragraph tags? WordPress's editor removes them on save. */
	public static function lacks_paragraphs( $content ) {
		return '' !== trim( (string) $content ) && false === stripos( $content, '<p' ) && false === strpos( $content, '<!-- wp:' );
	}

	/** A newscast page is stored with its paragraph tags: without them AIOSEO reads the whole page as one paragraph. */
	public static function keep_paragraphs( $data, $postarr ) {
		if ( 'podcast' === $data['post_type'] && ! empty( $postarr['ID'] ) && self::episode_of( (int) $postarr['ID'] ) && self::lacks_paragraphs( $data['post_content'] ) ) {
			$data['post_content'] = wp_slash( wpautop( wp_unslash( $data['post_content'] ) ) );
		}
		return $data;
	}

	public static function add_editor_box( $post ) {
		if ( self::episode_of( $post->ID ) ) {
			add_meta_box( 'ng-newscast-link', 'Newscast', array( __CLASS__, 'editor_box' ), 'podcast', 'side', 'high' );
		}
	}

	public static function editor_box( $post ) {
		echo '<p><a class="button" href="' . esc_url( self::url( self::episode_of( $post->ID ) ) ) . '">Back to the Newscast screen</a></p>';
		echo '<p>Pictures, stories and the other channels’ text are edited there. Saving stories there replaces the page text shown here.</p>';
	}

	public static function enqueue() {
		wp_enqueue_script( 'tags-box' );
		wp_enqueue_script( 'tags-suggest' );
	}

	private static function allowed( $episode_id ) {
		$episode = $episode_id ? get_post( $episode_id ) : null;
		if ( ! $episode || Net_Gain_CPT_Episode::POST_TYPE !== $episode->post_type ) {
			wp_die( 'Newscast not found.' );
		}
		if ( ! Net_Gain_REST_Permissions::can_act_on_episode_finalization( $episode_id ) ) {
			wp_die( 'You do not have permission to edit this newscast.' );
		}
		return $episode;
	}

	/* ------------------------------------------------------------------ saving */

	private static function posted( $key ) {
		// phpcs:ignore WordPress.Security.NonceVerification.Missing, WordPress.Security.ValidatedSanitizedInput.InputNotSanitized -- checked in save(); escaped on output
		return isset( $_POST[ $key ] ) ? wp_unslash( $_POST[ $key ] ) : array();
	}

	private static function text( $value ) {
		return Net_Gain_Episode_Content::tidy( wp_check_invalid_utf8( is_string( $value ) ? $value : '' ) );
	}

	private static function part( array $post, $key ) {
		return isset( $post[ $key ] ) ? $post[ $key ] : array();
	}

	/**
	 * What the editor changed, compared with what the form showed when it was opened. Writes nothing.
	 * $post is the submitted form (unslashed). Returns array( fields, sections, clips, tags (or null), errors ).
	 */
	public static function changes( $episode_id, array $post ) {
		$out = array( 'fields' => array(), 'sections' => array(), 'clips' => array(), 'tags' => null, 'errors' => array() );

		$stamps = (array) self::part( $post, 's' );
		foreach ( (array) self::part( $post, 'f' ) as $key => $value ) {
			$value = self::text( $value );
			if ( in_array( $key, array( 'headline', 'seo_title', 'captivate_title', 'youtube_title' ), true ) ) {
				$value = wp_strip_all_tags( $value );
			}
			if ( Net_Gain_Newscast_Fields::changed( $value, isset( $stamps[ $key ] ) ? $stamps[ $key ] : '' ) ) {
				if ( '' === $value && 'headline' === $key ) {
					$out['errors'][] = 'The headline cannot be empty.';
					continue;
				}
				$out['fields'][ sanitize_key( $key ) ] = $value;
			}
		}

		$raw = (array) self::part( $post, 'c' );
		if ( $raw ) {
			$stories = array();
			foreach ( (array) ( isset( $raw['stories'] ) ? $raw['stories'] : array() ) as $story ) {
				$story['urls'] = isset( $story['urls'] ) ? $story['urls'] : '';
				$stories[]     = $story;
			}
			$raw['stories'] = $stories;
			foreach ( array( 'markets', 'watch' ) as $half ) {
				$raw[ $half ]['urls'] = isset( $raw[ $half ]['urls'] ) ? $raw[ $half ]['urls'] : '';
			}
			$submitted      = Net_Gain_Episode_Content::sanitize( $raw );
			$section_stamps = (array) self::part( $post, 'cs' );
			foreach ( Net_Gain_Episode_Content::SECTIONS as $section ) {
				if ( Net_Gain_Newscast_Fields::changed( wp_json_encode( $submitted[ $section ] ), isset( $section_stamps[ $section ] ) ? $section_stamps[ $section ] : '' ) ) {
					$out['sections'][ $section ] = $submitted[ $section ];
				}
			}
		}

		$clip_stamps = (array) self::part( $post, 'clips' );
		foreach ( (array) self::part( $post, 'clip' ) as $video_id => $fields ) {
			foreach ( (array) $fields as $field => $value ) {
				$value = self::text( $value );
				if ( Net_Gain_Newscast_Fields::changed( $value, isset( $clip_stamps[ $video_id ][ $field ] ) ? $clip_stamps[ $video_id ][ $field ] : '' ) ) {
					$out['clips'][ $video_id ][ $field ] = $value;
				}
			}
		}

		// Four of WordPress's tag boxes, one per type. Each posts its names as a comma-separated line, with the line it
		// was opened with beside it.
		$now = (array) self::part( $post, 'ng_tags' );
		$was = (array) self::part( $post, 'ng_tags_was' );
		if ( $now && $was ) {
			$lists = function ( array $lines ) {
				$out = array();
				foreach ( array_keys( Net_Gain_Entities::kinds() ) as $kind ) {
					$line         = isset( $lines[ $kind ] ) && is_string( $lines[ $kind ] ) ? $lines[ $kind ] : '';
					$out[ $kind ] = array_map( 'sanitize_text_field', Net_Gain_Newscast_Fields::tags_from_line( $line ) );
				}
				return $out;
			};
			$out['tags'] = Net_Gain_Show_Tags::tag_changes( $lists( $was ), $lists( $now ) );
		}
		return $out;
	}

	/** Suggested tag names go into the same comma-split box (see Net_Gain_Newscast_Fields::COMMA_STANDIN). */
	public static function suggestions( $names, $taxonomy ) {
		if ( 0 !== strpos( $taxonomy->name, 'ng_tag_' ) ) {
			return $names;
		}
		return array_map( array( 'Net_Gain_Newscast_Fields', 'tag_for_box' ), $names );
	}

	public static function save() {
		// phpcs:disable WordPress.Security.NonceVerification.Missing
		$episode_id = isset( $_POST['episode_id'] ) ? (int) $_POST['episode_id'] : 0;
		check_admin_referer( self::ACTION . '_' . $episode_id, self::NONCE );
		self::allowed( $episode_id );
		$user_id = get_current_user_id();
		$changes = self::changes( $episode_id, (array) wp_unslash( $_POST ) ); // phpcs:ignore WordPress.Security.ValidatedSanitizedInput.InputNotSanitized -- cleaned field by field; escaped on output
		$errors  = $changes['errors'];

		$saved = Net_Gain_Newscast_Fields::apply( $episode_id, $changes['fields'], $user_id );
		$saved = array_merge( $saved, Net_Gain_Newscast_Fields::apply_content( $episode_id, $changes['sections'], $user_id ) );
		if ( $changes['clips'] && Net_Gain_Newscast_Fields::apply_clips( $episode_id, $changes['clips'], $user_id ) ) {
			$saved[] = 'clips';
		}
		if ( null !== $changes['tags'] ) {
			$tagged = Net_Gain_Show_Tags::set_from_editor( $episode_id, $changes['tags'], $user_id );
			if ( $tagged['changed'] ) {
				$saved[] = 'tags';
			}
			foreach ( $tagged['kept'] as $name => $kind ) {
				$errors[] = $name . ' was added, and stays under ' . Net_Gain_Entities::kinds()[ $kind ][1] . ', its existing type. To change that, move it to another list and save again.';
			}
		}

		// Uploaded pictures.
		foreach ( array_keys( self::PICTURES ) as $spec ) {
			if ( ! empty( $_FILES[ 'pic_' . $spec ]['name'] ) ) {
				$result = self::upload_picture( $episode_id, $spec, $user_id );
				if ( is_wp_error( $result ) ) {
					$errors[] = self::PICTURES[ $spec ][0] . ': ' . $result->get_error_message();
				} else {
					$saved[] = 'picture';
				}
			}
		}

		// A button that asks the background job for new pictures.
		$do = isset( $_POST['do'] ) ? sanitize_text_field( wp_unslash( $_POST['do'] ) ) : '';
		if ( 0 === strpos( $do, 'regen:' ) ) {
			$spec = substr( $do, 6 );
			self::request_pictures( $episode_id, isset( self::PICTURES[ $spec ] ) ? $spec : '', 0, $user_id );
			$saved[] = 'picture_requested';
		} elseif ( 0 === strpos( $do, 'pick:' ) ) {
			$photo = (int) substr( $do, 5 );
			if ( get_post( $photo ) && Net_Gain_Photo_Library::POST_TYPE === get_post_type( $photo ) && (int) get_post( $photo )->post_parent === (int) wp_get_post_parent_id( $episode_id ) ) {
				self::request_pictures( $episode_id, '', $photo, $user_id );
				$saved[] = 'picture_requested';
			}
		}
		// phpcs:enable

		set_transient( 'ng_newscast_notice_' . $user_id, array( 'saved' => array_values( array_unique( $saved ) ), 'errors' => $errors ), 120 );
		wp_safe_redirect( self::url( $episode_id ) );
		exit;
	}

	private static function upload_picture( $episode_id, $spec, $user_id ) {
		require_once ABSPATH . 'wp-admin/includes/file.php';
		require_once ABSPATH . 'wp-admin/includes/media.php';
		require_once ABSPATH . 'wp-admin/includes/image.php';
		list( $label, , , $min_width, $ratio ) = self::PICTURES[ $spec ];

		// phpcs:ignore WordPress.Security.ValidatedSanitizedInput.InputNotSanitized -- a server-made temporary path
		$tmp  = isset( $_FILES[ 'pic_' . $spec ]['tmp_name'] ) ? $_FILES[ 'pic_' . $spec ]['tmp_name'] : '';
		$size = $tmp ? @getimagesize( $tmp ) : false; // phpcs:ignore WordPress.PHP.NoSilencedErrors.Discouraged
		if ( ! $size || ! in_array( $size['mime'], array( 'image/jpeg', 'image/png', 'image/webp' ), true ) ) {
			return new WP_Error( 'ng_picture', 'that file is not a JPEG, PNG or WebP picture.' );
		}
		if ( $size[0] < $min_width || abs( ( $size[0] / max( 1, $size[1] ) ) - $ratio ) > 0.04 ) {
			return new WP_Error( 'ng_picture', sprintf( 'it is %d × %d; this one needs to be %s shaped and at least %d wide.', $size[0], $size[1], self::PICTURES[ $spec ][1], $min_width ) );
		}
		$id = media_handle_upload( 'pic_' . $spec, 0 );
		if ( is_wp_error( $id ) ) {
			return $id;
		}
		Net_Gain_Newscast_Fields::set_picture( $episode_id, $spec, $id, $user_id );
		return $id;
	}

	/** Queues new pictures for the background job: one size or all three, from a new photo or the one chosen. */
	private static function request_pictures( $episode_id, $spec, $photo_id, $user_id ) {
		$show_id = (int) wp_get_post_parent_id( $episode_id );
		$pending = get_post_meta( $show_id, 'ng_pending_actions', true );
		$pending = is_array( $pending ) ? $pending : array();
		$pending[] = array(
			'id'           => wp_generate_uuid4(),
			'action'       => 'generate_images',
			'episode_date' => get_post_meta( $episode_id, 'ng_episode_date', true ),
			'requested_at' => current_time( 'mysql' ),
			'requested_by' => (int) $user_id,
			'status'       => 'pending',
			'force'        => true,
			'episode_id'   => (int) $episode_id,
			'spec'         => $spec,
			'photo_id'     => (int) $photo_id,
			'fresh'        => ! $photo_id,
		);
		update_post_meta( $show_id, 'ng_pending_actions', $pending );
		$specs = $spec ? array( $spec ) : array_keys( self::PICTURES );
		Net_Gain_Newscast_Fields::release( $episode_id, array_map( function ( $s ) { return 'image_' . $s; }, $specs ) );
	}

	/* ------------------------------------------------------------------ rendering helpers */

	private static function box_open( $title, $class = '' ) {
		echo '<div class="postbox ' . esc_attr( $class ) . '"><div class="postbox-header"><h2 class="hndle">' . esc_html( $title ) . '</h2></div><div class="inside">';
	}

	private static function box_close() {
		echo '</div></div>';
	}

	/** A labelled box with the stamp that tells a changed value from an untouched one. */
	private static function input( $name, $stamp_name, $label, $value, $args = array() ) {
		$args  = array_merge( array( 'rows' => 0, 'hint' => '', 'edited' => false, 'count' => false, 'big' => false ), $args );
		$id    = 'ng-' . preg_replace( '/[^a-z0-9]+/i', '-', $name );
		$value = (string) $value;
		echo '<div class="ng-field"><div class="ng-field-head"><label for="' . esc_attr( $id ) . '">' . esc_html( $label ) . '</label>';
		if ( $args['edited'] ) {
			echo ' <span class="ng-tag-edited">Edited</span>';
		}
		if ( $args['count'] ) {
			echo '<span class="ng-count" data-for="' . esc_attr( $id ) . '"></span>';
		}
		echo '</div>';
		if ( $args['rows'] ) {
			// The newline after the tag is the one browsers drop, so a value starting with a blank line survives.
			echo '<textarea id="' . esc_attr( $id ) . '" name="' . esc_attr( $name ) . '" rows="' . (int) $args['rows'] . '">' . "\n" . esc_textarea( $value ) . '</textarea>';
		} else {
			echo '<input type="text" id="' . esc_attr( $id ) . '" name="' . esc_attr( $name ) . '" value="' . esc_attr( $value ) . '"' . ( $args['big'] ? ' class="ng-big"' : '' ) . '>';
		}
		if ( $stamp_name ) {
			echo '<input type="hidden" name="' . esc_attr( $stamp_name ) . '" value="' . esc_attr( Net_Gain_Newscast_Fields::stamp( $value ) ) . '">';
		}
		if ( $args['hint'] ) {
			echo '<p class="description">' . esc_html( $args['hint'] ) . '</p>';
		}
		echo '</div>';
	}

	private static function field( $key, $label, array $values, $episode_id, array $args = array() ) {
		$args['edited'] = Net_Gain_Newscast_Fields::is_edited( $episode_id, $key );
		self::input( "f[{$key}]", "s[{$key}]", $label, $values[ $key ], $args );
	}

	private static function tabs( $group, array $items ) {
		echo '<div class="ng-tabs">';
		$i = 0;
		foreach ( $items as $item ) {
			echo '<input type="radio" class="ng-tr" name="ngtab_' . esc_attr( $group ) . '" id="ngtab-' . esc_attr( $group . $i ) . '"' . ( 0 === $i ? ' checked' : '' ) . ' form="ng-none">';
			$i++;
		}
		echo '<div class="ng-tabbar">';
		$i = 0;
		foreach ( $items as $item ) {
			echo '<label class="ng-tab" for="ngtab-' . esc_attr( $group . $i ) . '">' . esc_html( $item[0] ) . '</label>';
			$i++;
		}
		echo '</div><div class="ng-panes">';
		foreach ( $items as $item ) {
			echo '<div class="ng-pane">';
			call_user_func( $item[1] );
			echo '</div>';
		}
		echo '</div></div>';
	}

	private static function story_row( $index, array $story ) {
		$n = 'c[stories][' . $index . ']';
		echo '<div class="ng-story-row"><div class="ng-story-tools"><strong>Story</strong>'
			. '<button type="button" class="button button-small" data-ng="up">&uarr; Up</button>'
			. '<button type="button" class="button button-small" data-ng="down">&darr; Down</button>'
			. '<button type="button" class="button button-small ng-remove" data-ng="remove">Remove</button></div>';
		self::input( $n . '[name]', '', 'Heading', $story['name'] );
		self::input( $n . '[text]', '', 'Text', $story['text'], array( 'rows' => 7 ) );
		self::input( $n . '[urls]', '', 'Source links', implode( "\n", $story['urls'] ), array( 'rows' => 2, 'hint' => 'One address per line.' ) );
		self::input( $n . '[reporting]', '', 'Original reporting', $story['reporting'], array( 'rows' => 2, 'hint' => 'Shown where "Source" goes. Leave empty if the story is not Net Gain\'s own reporting.' ) );
		echo '</div>';
	}

	private static function step_line( $label, $step, array $status, $url, array $pushes, $destination ) {
		$state = isset( $status[ $step ]['status'] ) ? $status[ $step ]['status'] : 'pending';
		$dot   = in_array( $state, array( 'done' ), true ) ? 'ok' : ( 'failed' === $state ? 'bad' : ( 'degraded' === $state ? 'warn' : 'wait' ) );
		$note  = in_array( $state, array( 'failed', 'degraded' ), true ) && ! empty( $status[ $step ]['note'] ) ? $status[ $step ]['note'] : '';
		if ( $destination && ! empty( $pushes[ $destination ] ) ) {
			$entry = $pushes[ $destination ];
			$dot   = empty( $entry['error'] ) ? 'wait' : 'bad';
			$note  = empty( $entry['error'] ) ? 'Sending your changes…' : 'Changes not sent: ' . $entry['error'];
		}
		echo '<div class="ng-pub"><span class="ng-dot ng-' . esc_attr( $dot ) . '"></span><span>' . esc_html( $label ) . '</span>';
		if ( $url ) {
			echo '<a href="' . esc_url( $url ) . '" target="_blank" rel="noopener">View</a>';
		}
		echo '</div>';
		if ( $note ) {
			echo '<p class="description ng-pub-note">' . esc_html( $note ) . '</p>';
		}
	}

	private static function notice() {
		$key    = 'ng_newscast_notice_' . get_current_user_id();
		$notice = get_transient( $key );
		if ( $notice ) {
			delete_transient( $key );
			foreach ( (array) $notice['errors'] as $error ) {
				echo '<div class="notice notice-error"><p>' . esc_html( $error ) . '</p></div>';
			}
			$saved = (array) $notice['saved'];
			if ( in_array( 'picture_requested', $saved, true ) ) {
				echo '<div class="notice notice-success is-dismissible"><p>New pictures requested. They take a minute or two; reload to see them.</p></div>';
			} elseif ( $saved ) {
				echo '<div class="notice notice-success is-dismissible"><p>Saved. Only what you changed was updated. Visitors see it within a minute or two.</p></div>';
			} elseif ( ! $notice['errors'] ) {
				echo '<div class="notice notice-info is-dismissible"><p>Nothing had changed.</p></div>';
			}
		}
		$legacy = isset( $_GET['ng_notice'] ) ? sanitize_key( wp_unslash( $_GET['ng_notice'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Recommended
		if ( 'action_queued' === $legacy ) {
			echo '<div class="notice notice-success is-dismissible"><p>Queued. The background job picks this up within a minute or so.</p></div>';
		} elseif ( 'audio_replacement_queued' === $legacy ) {
			echo '<div class="notice notice-success is-dismissible"><p>Audio replaced. Captivate and YouTube are being brought up to date over the next few minutes. No text or picture was changed.</p></div>';
		}
	}

	/* ------------------------------------------------------------------ the screen */

	public static function render() {
		$episode_id = isset( $_GET['episode_id'] ) ? (int) $_GET['episode_id'] : 0; // phpcs:ignore WordPress.Security.NonceVerification.Recommended
		self::allowed( $episode_id );

		$show_id = (int) wp_get_post_parent_id( $episode_id );
		$date    = (string) get_post_meta( $episode_id, 'ng_episode_date', true );
		$status  = get_post_meta( $episode_id, 'ng_step_status', true );
		$status  = $status ? $status : Net_Gain_Step_Status::default_status();
		$post    = Net_Gain_Newscast_Fields::podcast_post( $episode_id );
		$values  = Net_Gain_Newscast_Fields::values( $episode_id );
		$content = Net_Gain_Newscast_Fields::content( $episode_id );
		$pushes  = get_post_meta( $episode_id, Net_Gain_Newscast_Fields::PUSHES, true );
		$pushes  = is_array( $pushes ) ? $pushes : array();
		$admin   = current_user_can( 'edit_ng_shows' );
		$when    = $date ? date_i18n( 'l, F j, Y', strtotime( $date ) ) : '';

		self::styles();
		echo '<div class="wrap ng-newscast">';
		echo '<p><a href="' . esc_url( admin_url( 'admin.php?page=' . ( $admin ? Net_Gain_Admin_Menu::LIST_SLUG : Net_Gain_My_Show_Page::SLUG ) ) ) . '">&larr; Back</a></p>';
		echo '<h1>Newscast: ' . esc_html( $when ) . ' <span class="ng-sub">' . esc_html( get_the_title( $show_id ) ) . ( $post ? ' · Published' : ' · Not yet published' ) . '</span></h1>';
		self::notice();

		echo '<div class="ng-cols"><div class="ng-main">';

		echo '<form id="ng-newscast" method="post" enctype="multipart/form-data" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '">';
		echo '<input type="hidden" name="action" value="' . esc_attr( self::ACTION ) . '"><input type="hidden" name="episode_id" value="' . (int) $episode_id . '">';
		wp_nonce_field( self::ACTION . '_' . $episode_id, self::NONCE );
		// Pressing Enter in a box submits with the first button in the form: make that a plain save.
		echo '<button type="submit" name="do" value="save" class="screen-reader-text" tabindex="-1">Save</button>';

		if ( '' === $values['headline'] && ! $content ) {
			self::box_open( 'Not ready yet' );
			echo '<p>The headline, pictures and summaries are written once today\'s recording is uploaded.</p>';
			self::box_close();
		} else {
			self::box_open( 'Headline' );
			self::field( 'headline', 'Headline', $values, $episode_id, array( 'big' => true, 'count' => true, 'hint' => 'Changing it does not change the page\'s address.' ) );
			self::box_close();

			self::pictures_box( $episode_id, $show_id );
			self::summaries_box( $episode_id, $values, $content );
			if ( $content ) {
				self::stories_boxes( $content );
			}
			if ( $post ) {
				self::tags_box( $post, $show_id );
			}
		}

		$script = (string) get_post_meta( $episode_id, 'ng_script_final', true );
		if ( '' !== $script ) {
			echo '<details class="postbox ng-script"><summary>Recorded script (read only)</summary><div class="inside"><pre>' . esc_html( $script ) . '</pre></div></details>';
		}
		echo '</form></div>';

		echo '<div class="ng-side">';
		self::box_open( 'Save' );
		echo '<p><button type="submit" form="ng-newscast" name="do" value="save" class="button button-primary button-large">Save changes</button> ';
		if ( $post ) {
			echo '<a class="button button-large" href="' . esc_url( get_permalink( $post ) ) . '" target="_blank" rel="noopener">View page</a>';
		}
		echo '</p><p class="description">Only what you change is saved and sent on. Nothing else is rewritten.</p>';
		self::history( $episode_id );
		self::box_close();

		if ( $post && current_user_can( 'edit_post', $post->ID ) ) {
			self::box_open( 'SEO and page settings' );
			echo '<p><a class="button button-large" href="' . esc_url( self::wp_editor_url( $post->ID ) ) . '">Open in WordPress editor</a></p>';
			echo '<p class="description">AIOSEO, publish date, address, author, featured image, tags and comments. Changing the address breaks links already sent out.</p>';
			self::box_close();
		}

		self::audio_box( $episode_id );
		self::publishing_box( $episode_id, $show_id, $date, $status, $post, $pushes, $admin );
		echo '</div></div></div>';
		self::script();
	}

	private static function pictures_box( $episode_id, $show_id ) {
		self::box_open( 'Pictures' );
		echo '<p><button type="submit" name="do" value="regen:all" class="button button-primary">Regenerate all three</button></p>';
		$items = array();
		foreach ( self::PICTURES as $spec => $info ) {
			$items[] = array(
				$info[0],
				function () use ( $episode_id, $spec, $info ) {
					$id  = (int) get_post_meta( $episode_id, 'ng_image_' . $spec . '_id', true );
					$url = $id ? wp_get_attachment_image_url( $id, 'large' ) : '';
					echo '<div class="ng-picrow"><div>' . ( $url ? '<img src="' . esc_url( $url ) . '" alt="">' : '<p><em>No picture yet.</em></p>' ) . '</div><div>';
					echo '<p><strong>' . esc_html( $info[1] ) . '</strong></p><p class="description">' . esc_html( $info[2] ) . '</p>';
					echo '<p><button type="submit" name="do" value="regen:' . esc_attr( $spec ) . '" class="button">Regenerate</button></p>';
					echo '<p><label>Upload your own<br><input type="file" name="pic_' . esc_attr( $spec ) . '" accept="image/jpeg,image/png,image/webp"></label><br><span class="description">Then press Save changes.</span></p>';
					echo '</div></div>';
				},
			);
		}
		self::tabs( 'pic', $items );

		$photos = array_filter(
			Net_Gain_Photo_Library::list_for_show( $show_id ),
			function ( $p ) { return Net_Gain_Photo_Library::STATUS_READY === $p['status']; }
		);
		if ( $photos ) {
			$nonce = wp_create_nonce( 'wp_rest' );
			echo '<details class="ng-library"><summary>Choose a photo from the library</summary><p class="description">Pressing a photo redraws all three pictures from it.</p><div class="ng-grid">';
			foreach ( array_slice( array_values( $photos ), 0, 120 ) as $photo ) {
				echo '<button type="submit" name="do" value="pick:' . (int) $photo['id'] . '" title="' . esc_attr( $photo['description'] ) . '">'
					. '<img loading="lazy" src="' . esc_url( add_query_arg( '_wpnonce', $nonce, $photo['thumb_url'] ) ) . '" alt="' . esc_attr( $photo['description'] ) . '"></button>';
			}
			echo '</div></details>';
		}
		echo '<p class="description">A changed picture also updates Captivate and the YouTube thumbnail. The picture inside the YouTube video, and emails and LinkedIn posts already sent, keep the old one.</p>';
		self::box_close();
	}

	private static function summaries_box( $episode_id, array $values, $content ) {
		$field = function ( $key, $label, $args = array() ) use ( $values, $episode_id ) {
			self::field( $key, $label, $values, $episode_id, $args );
		};
		$items = array();
		if ( $content ) {
			$items[] = array(
				'Page',
				function () use ( $content ) {
					self::input( 'c[summary]', 'cs_summary_raw', 'Opening summary', $content['summary'], array( 'rows' => 4, 'hint' => 'At the top of the episode page.' ) );
					echo '<input type="hidden" name="cs[summary]" value="' . esc_attr( Net_Gain_Newscast_Fields::stamp( wp_json_encode( $content['summary'] ) ) ) . '">';
				},
			);
		}
		$items[] = array( 'Lists', function () use ( $field ) { $field( 'excerpt', 'Short summary', array( 'rows' => 3, 'count' => true, 'hint' => 'Newscast lists, the home page and on-site search.' ) ); } );
		$items[] = array(
			'Search',
			function () use ( $field ) {
				$field( 'seo_title', 'Search title', array( 'count' => true, 'hint' => 'Google and Bing.' ) );
				$field( 'seo_description', 'Search description', array( 'rows' => 3, 'count' => true, 'hint' => 'Google and Bing. Best at 121 to 160 characters.' ) );
			},
		);
		$items[] = array(
			'Podcast apps',
			function () use ( $field ) {
				$field( 'captivate_title', 'Episode title', array( 'count' => true ) );
				$field( 'captivate_notes', 'Show notes', array( 'rows' => 14, 'hint' => 'A blank line starts a new paragraph. **bold**, [words](https://address).' ) );
			},
		);
		$uploaded = '' !== (string) get_post_meta( $episode_id, 'ng_youtube_video_id', true );
		$items[]  = array(
			'YouTube',
			function () use ( $field, $uploaded ) {
				$field( 'youtube_title', 'Video title', array( 'count' => true ) );
				$field( 'youtube_description', 'Description', array( 'rows' => 14, 'count' => true, 'hint' => $uploaded ? 'The whole description, as it appears on YouTube.' : 'The link, footer and hashtags are added when the video is uploaded.' ) );
				$field( 'youtube_tags', 'Tags', array( 'rows' => 2, 'hint' => 'Separated by commas.' ) );
			},
		);
		$clips = Net_Gain_Newscast_Fields::clips( $episode_id );
		if ( $clips ) {
			$items[] = array(
				'YouTube clips',
				function () use ( $clips ) {
					foreach ( $clips as $clip ) {
						$id = $clip['video_id'];
						echo '<div class="ng-story-row"><div class="ng-story-tools"><strong>Story ' . (int) $clip['story'] . ' clip</strong> <a href="' . esc_url( 'https://www.youtube.com/watch?v=' . $id ) . '" target="_blank" rel="noopener">View</a></div>';
						if ( ! isset( $clip['title'] ) ) {
							echo '<p class="description">This clip\'s wording has not been read back from YouTube.</p></div>';
							continue;
						}
						self::input( "clip[{$id}][title]", "clips[{$id}][title]", 'Title', $clip['title'], array( 'count' => true ) );
						self::input( "clip[{$id}][description]", "clips[{$id}][description]", 'Description', isset( $clip['description'] ) ? $clip['description'] : '', array( 'rows' => 6 ) );
						self::input( "clip[{$id}][tags]", "clips[{$id}][tags]", 'Tags', implode( ', ', isset( $clip['tags'] ) ? (array) $clip['tags'] : array() ) );
						echo '</div>';
					}
				},
			);
		}
		$posted  = '' !== (string) get_post_meta( $episode_id, 'ng_linkedin_post_urn', true );
		$items[] = array(
			'LinkedIn',
			function () use ( $field, $posted, $values ) {
				if ( ! $posted || '' === $values['linkedin_text'] ) {
					echo '<p class="description">' . ( $posted ? 'This post\'s wording has not been read back from LinkedIn.' : 'The post is written and published by the background job; it can be edited here afterwards.' ) . '</p>';
					return;
				}
				$field( 'linkedin_text', 'Post text', array( 'rows' => 16, 'count' => true, 'hint' => 'Saving updates the post. Its picture and link card cannot be changed.' ) );
			},
		);
		$subject = (string) get_post_meta( $episode_id, 'ng_kit_subject', true );
		$preview = (string) get_post_meta( $episode_id, 'ng_kit_preview', true );
		$items[] = array(
			'Email',
			function () use ( $subject, $preview ) {
				if ( '' === $subject ) {
					echo '<p class="description">No email record for this newscast. A sent email cannot be changed.</p>';
					return;
				}
				echo '<p><strong>Subject</strong><br>' . esc_html( $subject ) . '</p><p><strong>Inbox preview line</strong><br>' . esc_html( $preview ) . '</p><p class="description">Sent. It cannot be changed.</p>';
			},
		);
		self::box_open( 'Summaries' );
		self::tabs( 'sum', $items );
		self::box_close();
	}

	private static function stories_boxes( array $content ) {
		$stamp = function ( $section ) use ( $content ) {
			echo '<input type="hidden" name="cs[' . esc_attr( $section ) . ']" value="' . esc_attr( Net_Gain_Newscast_Fields::stamp( wp_json_encode( $content[ $section ] ) ) ) . '">';
		};
		self::box_open( 'Stories' );
		echo '<div id="ng-stories">';
		foreach ( $content['stories'] as $i => $story ) {
			self::story_row( $i, $story );
		}
		echo '</div><p><button type="button" class="button" data-ng="add">+ Add story</button></p>';
		$stamp( 'stories' );
		echo '<template id="ng-story-template">';
		self::story_row( '__i__', array( 'name' => '', 'text' => '', 'urls' => array(), 'reporting' => '' ) );
		echo '</template>';
		self::box_close();

		foreach ( array( 'markets' => 'Edtech Market Movement Today', 'watch' => 'What To Watch For Tomorrow' ) as $key => $title ) {
			self::box_open( $title );
			self::input( "c[{$key}][text]", '', 'Text', $content[ $key ]['text'], array( 'rows' => 6 ) );
			self::input( "c[{$key}][urls]", '', 'Source links', implode( "\n", $content[ $key ]['urls'] ), array( 'rows' => 2 ) );
			$stamp( $key );
			self::box_close();
		}

		self::box_open( 'Closing note and correction' );
		self::input( 'c[closing]', '', 'Closing note', $content['closing'], array( 'rows' => 3, 'hint' => 'Shown in italics at the end of the page.' ) );
		$stamp( 'closing' );
		self::input( 'c[correction][text]', '', 'Correction', $content['correction']['text'], array( 'rows' => 3, 'hint' => 'Shown at the end of the page with its date.' ) );
		self::input( 'c[correction][date]', '', 'Correction date', $content['correction']['date'], array( 'hint' => 'For example January 5, 2027.' ) );
		$stamp( 'correction' );
		self::box_close();
	}

	private static function tags_box( $post, $show_id ) {
		$taxonomy = Net_Gain_Show_Tags::taxonomy( $show_id );
		if ( ! taxonomy_exists( $taxonomy ) ) {
			return;
		}
		$kinds = Net_Gain_Entities::kinds();
		$lists = array_fill_keys( array_keys( $kinds ), array() );
		$terms = wp_get_object_terms( $post->ID, $taxonomy );
		foreach ( is_wp_error( $terms ) ? array() : $terms as $term ) {
			$kind = (string) get_term_meta( $term->term_id, Net_Gain_Show_Tags::KIND, true );
			$lists[ isset( $kinds[ $kind ] ) ? $kind : 'organization' ][] = Net_Gain_Newscast_Fields::tag_for_box( html_entity_decode( $term->name, ENT_QUOTES, 'UTF-8' ) );
		}
		self::box_open( 'Tags' );
		echo '<p class="ng-hint">To change a tag\'s type, remove it from one list and add it to another. The type belongs to the tag, so the change applies to every newscast that uses it. A new tag takes the type of the list you add it to.</p>';
		foreach ( $kinds as $kind => $label ) {
			$id   = 'ng-tags-' . $kind;
			$line = implode( ',', $lists[ $kind ] );
			echo '<div class="ng-kind"><h3>' . esc_html( $label[1] ) . '</h3><div class="tagsdiv" id="' . esc_attr( $id ) . '"><div class="jaxtag">'
				. '<div class="nojs-tags hide-if-js"><textarea name="ng_tags[' . esc_attr( $kind ) . ']" rows="3" class="the-tags" aria-label="' . esc_attr( $label[1] ) . '">' . esc_textarea( $line ) . '</textarea></div>'
				. '<div class="ajaxtag hide-if-no-js"><input type="text" data-wp-taxonomy="' . esc_attr( $taxonomy ) . '" id="new-tag-' . esc_attr( $id ) . '" class="newtag form-input-tip" size="24" autocomplete="off" value="" aria-label="' . esc_attr( 'Add to ' . $label[1] ) . '"> '
				. '<input type="button" class="button tagadd" value="Add"></div>'
				. '</div><ul class="tagchecklist" role="list"></ul></div>'
				. '<input type="hidden" name="ng_tags_was[' . esc_attr( $kind ) . ']" value="' . esc_attr( $line ) . '"></div>';
		}
		if ( current_user_can( 'edit_ng_shows' ) ) {
			echo '<p><a href="' . esc_url( admin_url( 'edit-tags.php?taxonomy=' . $taxonomy . '&post_type=podcast' ) ) . '">Rename or delete tags for the whole show</a></p>';
		}
		self::box_close();
	}

	private static function history( $episode_id ) {
		$history = get_post_meta( $episode_id, Net_Gain_Newscast_Fields::HISTORY, true );
		if ( ! $history ) {
			return;
		}
		echo '<details><summary>Earlier versions (' . count( $history ) . ')</summary>';
		foreach ( $history as $entry ) {
			$user = get_userdata( $entry['user'] );
			echo '<p><strong>' . esc_html( $entry['at'] ) . '</strong> ' . esc_html( $user ? $user->display_name : '' ) . '</p>';
			foreach ( (array) $entry['before'] as $key => $value ) {
				$text = is_string( $value ) ? $value : wp_json_encode( $value, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE );
				echo '<details class="ng-old"><summary>' . esc_html( str_replace( '_', ' ', $key ) ) . '</summary><textarea readonly rows="4">' . esc_textarea( (string) $text ) . '</textarea></details>';
			}
		}
		echo '</details>';
	}

	private static function audio_box( $episode_id ) {
		self::box_open( 'Audio' );
		$audio_id = (int) get_post_meta( $episode_id, 'ng_audio_attachment_id', true );
		if ( $audio_id ) {
			echo '<p class="ng-file">' . esc_html( basename( (string) get_attached_file( $audio_id ) ) ) . '</p>';
			echo '<audio controls preload="none" src="' . esc_url( wp_get_attachment_url( $audio_id ) ) . '"></audio><p>';
			Net_Gain_Audio_Replacement::render_control( $episode_id );
			echo '</p><p class="description">Replacing the audio changes no text or pictures.</p>';
		} else {
			echo '<p>No audio uploaded yet. Upload it from the My Show screen.</p>';
		}
		self::box_close();
	}

	private static function publishing_box( $episode_id, $show_id, $date, array $status, $post, array $pushes, $admin ) {
		self::box_open( 'Publishing' );
		$url_captivate = get_post_meta( $episode_id, 'ng_url_captivate', true );
		$url_youtube   = get_post_meta( $episode_id, 'ng_url_youtube', true );
		$urn           = (string) get_post_meta( $episode_id, 'ng_linkedin_post_urn', true );
		self::step_line( 'Website', 'website_published', $status, $post ? get_permalink( $post ) : '', $pushes, '' );
		self::step_line( 'Captivate', 'captivate_published', $status, $url_captivate, $pushes, 'captivate' );
		self::step_line( 'YouTube', 'youtube_published', $status, $url_youtube, $pushes, 'youtube' );
		if ( ! empty( $pushes['clips'] ) ) {
			self::step_line( 'YouTube clips', 'youtube_published', $status, '', $pushes, 'clips' );
		}
		if ( get_post_meta( $show_id, 'ng_kit_enabled', true ) ) {
			self::step_line( 'Email', 'kit_emailed', $status, '', $pushes, '' );
		}
		if ( get_post_meta( $show_id, 'ng_linkedin_enabled', true ) ) {
			self::step_line( 'LinkedIn', 'linkedin_posted', $status, $urn ? 'https://www.linkedin.com/feed/update/' . rawurlencode( $urn ) . '/' : '', $pushes, 'linkedin' );
		}
		if ( get_post_meta( $show_id, 'ng_facebook_enabled', true ) ) {
			$facebook_id = (string) get_post_meta( $episode_id, 'ng_facebook_post_id', true );
			self::step_line( 'Facebook', 'facebook_posted', $status, $facebook_id ? 'https://www.facebook.com/' . rawurlencode( $facebook_id ) : '', $pushes, '' );
		}

		$script_link = 'ready' === Net_Gain_Step_Status::script_phase( $status )
			? add_query_arg( array( 'page' => Net_Gain_Script_Review_Page::SLUG, 'episode_id' => $episode_id ), admin_url( 'admin.php' ) ) : '';
		if ( $script_link ) {
			echo '<p><a href="' . esc_url( $script_link ) . '">Open Script Review</a></p>';
		}
		if ( $admin ) {
			echo '<details><summary>Run a step again</summary><div class="ng-run">';
			self::trigger( $show_id, $date, 'generate_script', 'script_generated', $status, 'Write the script' );
			self::trigger( $show_id, $date, 'publish_captivate', 'captivate_published', $status, 'Captivate' );
			self::trigger( $show_id, $date, 'publish_youtube', 'youtube_published', $status, 'YouTube' );
			if ( get_post_meta( $show_id, 'ng_kit_enabled', true ) ) {
				self::trigger( $show_id, $date, 'send_kit_email', 'kit_emailed', $status, 'Email' );
			}
			if ( get_post_meta( $show_id, 'ng_linkedin_enabled', true ) ) {
				self::trigger( $show_id, $date, 'post_linkedin', 'linkedin_posted', $status, 'LinkedIn' );
			}
			if ( get_post_meta( $show_id, 'ng_facebook_enabled', true ) ) {
				self::trigger( $show_id, $date, 'post_facebook', 'facebook_posted', $status, 'Facebook' );
			}
			echo '</div></details>';
		}
		self::box_close();
	}

	private static function trigger( $show_id, $date, $action, $step, array $status, $label ) {
		$blocked = Net_Gain_Step_Status::unmet_prerequisite( $step, $status );
		$current = isset( $status[ $step ]['status'] ) ? $status[ $step ]['status'] : 'pending';
		if ( $blocked ) {
			echo '<button type="button" class="button" disabled title="Requires ' . esc_attr( $blocked ) . ' first">' . esc_html( $label ) . '</button> ';
			return;
		}
		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" class="ng-run-form">';
		wp_nonce_field( 'ng_enqueue_action', 'ng_enqueue_action_nonce' );
		echo '<input type="hidden" name="action" value="ng_enqueue_action"><input type="hidden" name="show_id" value="' . (int) $show_id . '">'
			. '<input type="hidden" name="episode_action" value="' . esc_attr( $action ) . '"><input type="hidden" name="episode_date" value="' . esc_attr( $date ) . '">'
			. '<input type="hidden" name="force" value="' . ( in_array( $current, array( 'done', 'degraded' ), true ) ? '1' : '0' ) . '">'
			. '<button type="submit" class="button">' . esc_html( $label ) . '</button></form> ';
	}

	private static function styles() {
		?>
		<style>
		.ng-newscast .ng-sub{font-size:13px;color:#646970;font-weight:400;margin-left:8px}
		.ng-cols{display:flex;gap:20px;align-items:flex-start}.ng-main{flex:1 1 auto;min-width:0}.ng-side{flex:0 0 290px}
		@media (max-width:960px){.ng-cols{flex-direction:column}.ng-side{flex:1 1 auto;width:100%}}
		.ng-newscast .postbox .inside{margin:0;padding:12px}.ng-newscast .postbox-header h2{padding:8px 12px;margin:0;font-size:14px}
		.ng-field{margin:0 0 14px}.ng-field-head{display:flex;gap:8px;align-items:baseline;margin-bottom:4px}.ng-field-head label{font-weight:600}
		.ng-field input[type=text],.ng-field textarea{width:100%;max-width:100%}.ng-field input.ng-big{font-size:18px;padding:6px 10px}
		.ng-count{margin-left:auto;color:#646970;font-size:12px}
		.ng-tag-edited{font-size:11px;background:#fcf0c8;border-radius:8px;padding:0 7px}
		.ng-tr{position:absolute;opacity:0;width:1px;height:1px}
		.ng-tabbar{display:flex;flex-wrap:wrap;gap:2px;border-bottom:1px solid #c3c4c7;margin:0 0 12px}
		.ng-tab{padding:7px 12px;cursor:pointer;border:1px solid transparent;border-bottom:0;margin-bottom:-1px;color:#2271b1;font-weight:600}
		.ng-pane{display:none}
		<?php
		for ( $i = 1; $i <= 10; $i++ ) {
			echo ".ng-tabs>.ng-tr:nth-of-type({$i}):checked~.ng-panes>.ng-pane:nth-child({$i}){display:block}";
			echo ".ng-tabs>.ng-tr:nth-of-type({$i}):checked~.ng-tabbar>.ng-tab:nth-child({$i}){background:#fff;border-color:#c3c4c7;color:#1d2327}";
			echo ".ng-tabs>.ng-tr:nth-of-type({$i}):focus-visible~.ng-tabbar>.ng-tab:nth-child({$i}){outline:2px solid #2271b1}";
		}
		?>
		.ng-picrow{display:grid;grid-template-columns:minmax(0,360px) minmax(0,1fr);gap:16px}.ng-picrow img{width:100%;height:auto;display:block}
		@media (max-width:700px){.ng-picrow{grid-template-columns:minmax(0,1fr)}}
		.ng-library{margin:8px 0}.ng-library summary{cursor:pointer;color:#2271b1}
		.ng-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:6px;max-height:380px;overflow:auto}
		.ng-grid button{padding:0;border:1px solid #c3c4c7;background:none;cursor:pointer}.ng-grid img{width:100%;height:80px;object-fit:cover;display:block}
		.ng-story-row{border:1px solid #dcdcde;border-radius:4px;padding:10px 12px;margin-bottom:12px;background:#fbfbfc}
		.ng-story-tools{display:flex;gap:6px;align-items:center;margin-bottom:8px}.ng-story-tools strong{margin-right:auto}
		.ng-remove{color:#b32d2e!important;border-color:#b32d2e!important}
		.ng-pub{display:flex;gap:8px;align-items:center;padding:4px 0}.ng-pub a{margin-left:auto}
		.ng-dot{width:9px;height:9px;border-radius:50%;background:#c3c4c7;flex:none}.ng-ok{background:#00a32a}.ng-bad{background:#d63638}.ng-warn{background:#dba617}
		.ng-pub-note{margin:0 0 4px 17px}
		.ng-side audio{width:100%}.ng-file{word-break:break-all}
		.ng-old textarea{width:100%}
		.ng-kind{border-top:1px solid #dcdcde;padding:6px 0 2px}.ng-kind h3{margin:4px 0 6px;font-size:13px}.ng-run{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.ng-run-form{display:inline}
		.ng-script summary{cursor:pointer;padding:10px 12px;font-weight:600}.ng-script pre{white-space:pre-wrap;font-family:inherit;margin:0}
		</style>
		<?php
	}

	private static function script() {
		?>
		<script>
		(function () {
			var form = document.getElementById('ng-newscast');
			if (!form) return;
			var next = 1000;
			form.addEventListener('click', function (e) {
				var b = e.target.closest('[data-ng]');
				if (!b) return;
				var list = document.getElementById('ng-stories');
				var row = b.closest('.ng-story-row');
				var what = b.getAttribute('data-ng');
				if ('add' === what) {
					var html = document.getElementById('ng-story-template').innerHTML.split('__i__').join(next).split('-i-').join('-' + next + '-');
					next++;
					list.insertAdjacentHTML('beforeend', html);
				} else if ('remove' === what) {
					if (window.confirm('Remove this story from the page?')) row.remove();
				} else if ('up' === what && row.previousElementSibling) {
					list.insertBefore(row, row.previousElementSibling);
				} else if ('down' === what && row.nextElementSibling) {
					list.insertBefore(row.nextElementSibling, row);
				}
				dirty = true;
			});
			var counts = form.querySelectorAll('.ng-count');
			function count() {
				counts.forEach(function (c) {
					var el = document.getElementById(c.getAttribute('data-for'));
					if (el) c.textContent = Array.from(el.value.replace(/^\n/, '')).length + ' characters';
				});
			}
			var dirty = false;
			form.addEventListener('input', function (e) { if (!e.target.classList.contains('ng-tr')) dirty = true; count(); });
			count();
			var submitting = false;
			form.addEventListener('submit', function () {
				submitting = true;
				if (window.tagBox && window.jQuery) {
					window.jQuery(form).find('.tagsdiv').each(function () {
						if (window.jQuery(this).find('input.newtag').val()) window.tagBox.flushTags(this, false, 1);
					});
				}
			});
			window.addEventListener('beforeunload', function (e) { if (dirty && !submitting) { e.preventDefault(); e.returnValue = ''; } });
			function tagBoxes() { if (window.tagBox) window.tagBox.init(); }
			if (window.jQuery) window.jQuery(tagBoxes); else window.addEventListener('load', tagBoxes);
		})();
		</script>
		<?php
	}
}
