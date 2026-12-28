<?php
/**
 * Each show's tags as ordinary WordPress tags (2026-12-28): one tag list per show (taxonomy ng_tag_{show id}) on the public
 * newscast post, edited with WordPress's own tag box and tag screens.
 *
 * The newscast's stored tag list (ng_entities, with its note about each tag) remains what the related block and topic pages
 * read. The two are kept in step both ways: the background job's tags become WordPress tags, and an editor's change in the
 * tag box rewrites the stored list. Once an editor has changed a newscast's tags the job no longer touches them, so a
 * removed tag stays removed.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Show_Tags {

	const PREFIX = 'ng_tag_';
	const KIND   = 'ng_kind';
	const PARENT = 'ng_parent';
	const LEVEL  = 'ng_level';

	private static $syncing = false;

	public static function is_syncing() {
		return self::$syncing;
	}

	public static function register() {
		add_action( 'init', array( __CLASS__, 'register_taxonomies' ), 20 );
		add_action( 'added_post_meta', array( __CLASS__, 'meta_changed' ), 9, 4 );
		add_action( 'updated_post_meta', array( __CLASS__, 'meta_changed' ), 9, 4 );
		add_action( 'edited_term', array( __CLASS__, 'term_edited' ), 10, 3 );
		add_action( 'pre_delete_term', array( __CLASS__, 'term_deleting' ), 10, 2 );
	}

	public static function taxonomy( $show_id ) {
		return self::PREFIX . (int) $show_id;
	}

	private static function shows() {
		return get_posts( array( 'post_type' => 'ng_show', 'post_status' => 'any', 'posts_per_page' => -1, 'suppress_filters' => false ) );
	}

	public static function register_taxonomies() {
		foreach ( self::shows() as $show ) {
			$taxonomy = self::taxonomy( $show->ID );
			register_taxonomy(
				$taxonomy,
				'podcast',
				array(
					'labels'            => array(
						'name'                       => $show->post_title . ' tags',
						'singular_name'              => 'Tag',
						'menu_name'                  => $show->post_title . ' tags',
						'add_new_item'               => 'Add new tag',
						'edit_item'                  => 'Edit tag',
						'search_items'               => 'Search tags',
						'separate_items_with_commas' => 'Separate tags with commas',
						'choose_from_most_used'      => 'Choose from the most used tags',
						'add_or_remove_items'        => 'Add or remove tags',
					),
					'public'            => false,
					'show_ui'           => true,
					'show_in_rest'      => false,
					'show_admin_column' => false,
					'hierarchical'      => false,
					'rewrite'           => false,
					'query_var'         => false,
					// Assigning is open to any signed-in person because the only place to do it, the Newscast screen,
					// checks that they may edit that show's newscasts.
					'capabilities'      => array(
						'manage_terms' => 'edit_ng_shows',
						'edit_terms'   => 'edit_ng_shows',
						'delete_terms' => 'edit_ng_shows',
						'assign_terms' => 'read',
					),
				)
			);
			add_action( $taxonomy . '_edit_form_fields', array( __CLASS__, 'kind_field' ) );
			add_filter( 'manage_edit-' . $taxonomy . '_columns', array( __CLASS__, 'columns' ) );
			add_filter( 'manage_' . $taxonomy . '_custom_column', array( __CLASS__, 'column' ), 10, 3 );
		}
	}

	public static function columns( $columns ) {
		$columns['ng_kind'] = 'Type';
		return $columns;
	}

	public static function column( $out, $column, $term_id ) {
		if ( 'ng_kind' !== $column ) {
			return $out;
		}
		$kinds = Net_Gain_Entities::kinds();
		$kind  = (string) get_term_meta( $term_id, self::KIND, true );
		return isset( $kinds[ $kind ] ) ? esc_html( $kinds[ $kind ][0] ) : '';
	}

	public static function kind_field( $term ) {
		$current = (string) get_term_meta( $term->term_id, self::KIND, true );
		echo '<tr class="form-field"><th scope="row"><label for="ng_kind">Type</label></th><td><select name="ng_kind" id="ng_kind">';
		foreach ( Net_Gain_Entities::kinds() as $key => $labels ) {
			printf( '<option value="%1$s"%2$s>%3$s</option>', esc_attr( $key ), selected( $current, $key, false ), esc_html( $labels[0] ) );
		}
		echo '</select><p class="description">Topic pages group tags by type.</p></td></tr>';
	}

	/* ------------------------------------------------------------------ stored list -> WordPress tags */

	public static function meta_changed( $meta_id, $object_id, $meta_key, $value ) {
		if ( self::$syncing ) {
			return;
		}
		if ( 'ng_entities' === $meta_key ) {
			self::sync_from_entities( (int) $object_id );
		} elseif ( 'ng_website_post_id' === $meta_key && 'ng_episode' === get_post_type( $object_id ) ) {
			self::sync_from_entities( (int) $object_id );
		}
	}

	/** Makes the public post's WordPress tags match the newscast's stored tag list. */
	public static function sync_from_entities( $episode_id ) {
		if ( 'ng_episode' !== get_post_type( $episode_id ) ) {
			return false;
		}
		$podcast_id = (int) get_post_meta( $episode_id, 'ng_website_post_id', true );
		$taxonomy   = self::taxonomy( wp_get_post_parent_id( $episode_id ) );
		if ( ! $podcast_id || ! taxonomy_exists( $taxonomy ) ) {
			return false;
		}
		$ids     = array();
		$tags    = Net_Gain_Entities::clean_tags( get_post_meta( $episode_id, 'ng_entities', true ) );
		$retyped = false;
		foreach ( $tags as $i => $tag ) {
			$term = get_term_by( 'slug', $tag['slug'], $taxonomy );
			if ( ! $term ) {
				$made = wp_insert_term( wp_slash( $tag['name'] ), $taxonomy, array( 'slug' => $tag['slug'] ) );
				if ( is_wp_error( $made ) ) {
					continue;
				}
				$term_id = (int) $made['term_id'];
				update_term_meta( $term_id, self::KIND, $tag['kind'] );
				update_term_meta( $term_id, self::PARENT, $tag['parent'] );
				update_term_meta( $term_id, self::LEVEL, $tag['level'] );
			} else {
				$term_id = (int) $term->term_id;
				$has     = (string) get_term_meta( $term_id, self::KIND, true );
				if ( '' !== $has && $has !== $tag['kind'] ) {
					$tags[ $i ]['kind'] = $has;    // the type belongs to the tag, so the one it already has wins
					$retyped            = true;
				}
			}
			$ids[] = $term_id;
		}
		wp_set_object_terms( $podcast_id, $ids, $taxonomy, false );
		if ( $retyped ) {
			$was           = self::$syncing;
			self::$syncing = true;
			update_post_meta( $episode_id, 'ng_entities', wp_slash( $tags ) );
			self::$syncing = $was;
		}
		return true;
	}

	/* ------------------------------------------------------------------ WordPress tags -> stored list */

	/** Pure: the stored list for a set of tags, keeping each tag's note when it already had one. */
	public static function merge( array $terms, array $existing ) {
		$by_slug = array();
		foreach ( $existing as $tag ) {
			$by_slug[ $tag['slug'] ] = $tag;
		}
		$out = array();
		foreach ( $terms as $t ) {
			$old   = isset( $by_slug[ $t['slug'] ] ) ? $by_slug[ $t['slug'] ] : array();
			$out[] = array(
				'name'     => $t['name'],
				'slug'     => $t['slug'],
				'kind'     => '' !== $t['kind'] ? $t['kind'] : ( isset( $old['kind'] ) ? $old['kind'] : 'organization' ),
				'note'     => isset( $old['note'] ) ? $old['note'] : '',
				'parent'   => $t['parent'],
				'level'    => $t['level'],
				'evidence' => isset( $old['evidence'] ) ? $old['evidence'] : '',
			);
		}
		return $out;
	}

	/** Rewrites one newscast's stored list from its WordPress tags. */
	public static function write_entities( $episode_id ) {
		$podcast_id = (int) get_post_meta( $episode_id, 'ng_website_post_id', true );
		$taxonomy   = self::taxonomy( wp_get_post_parent_id( $episode_id ) );
		$terms      = $podcast_id ? wp_get_object_terms( $podcast_id, $taxonomy, array( 'orderby' => 'term_order' ) ) : array();
		if ( is_wp_error( $terms ) ) {
			return;
		}
		$rows = array();
		foreach ( $terms as $term ) {
			$rows[] = array(
				'name'   => html_entity_decode( $term->name, ENT_QUOTES, 'UTF-8' ),
				'slug'   => $term->slug,
				'kind'   => (string) get_term_meta( $term->term_id, self::KIND, true ),
				'parent' => (string) get_term_meta( $term->term_id, self::PARENT, true ),
				'level'  => (string) get_term_meta( $term->term_id, self::LEVEL, true ),
			);
		}
		$existing      = Net_Gain_Entities::clean_tags( get_post_meta( $episode_id, 'ng_entities', true ) );
		self::$syncing = true;
		update_post_meta( $episode_id, 'ng_entities', wp_slash( self::merge( $rows, $existing ) ) );
		self::$syncing = false;
		Net_Gain_Entities::flush();
	}

	private static function low( $name ) {
		$name = trim( (string) $name );
		return function_exists( 'mb_strtolower' ) ? mb_strtolower( $name, 'UTF-8' ) : strtolower( $name );
	}

	/**
	 * Pure: what an editor did in the four lists, from what each list held when the screen was opened and what it holds now
	 * (both: kind => names). Null when nothing was done. A tag left in the lists but now in a different one has changed type.
	 */
	public static function tag_changes( array $was, array $now ) {
		$old = array();
		foreach ( $was as $kind => $names ) {
			foreach ( $names as $name ) {
				$old[ self::low( $name ) ] = array( $name, $kind );
			}
		}
		$new = array();
		foreach ( $now as $kind => $names ) {
			foreach ( $names as $name ) {
				$new[ self::low( $name ) ]['name']    = $name;
				$new[ self::low( $name ) ]['kinds'][] = $kind;
			}
		}
		$out = array( 'add' => array(), 'remove' => array(), 'retype' => array() );
		foreach ( $new as $key => $tag ) {
			if ( ! isset( $old[ $key ] ) ) {
				$out['add'][ $tag['name'] ] = $tag['kinds'][0];
				continue;
			}
			$moved = array_values( array_diff( $tag['kinds'], array( $old[ $key ][1] ) ) );
			if ( $moved ) {
				$out['retype'][ $old[ $key ][0] ] = $moved[0];
			}
		}
		foreach ( $old as $key => $tag ) {
			if ( ! isset( $new[ $key ] ) ) {
				$out['remove'][] = $tag[0];
			}
		}
		return $out['add'] || $out['remove'] || $out['retype'] ? $out : null;
	}

	/** A tag's type belongs to the tag: change it on the tag and in the stored list of every newscast that uses it. */
	public static function retype( $term, $kind ) {
		if ( ! isset( Net_Gain_Entities::kinds()[ $kind ] ) ) {
			return;
		}
		update_term_meta( $term->term_id, self::KIND, $kind );
		foreach ( self::episodes_with_term( $term->term_id, $term->taxonomy ) as $episode_id ) {
			$tags = Net_Gain_Entities::clean_tags( get_post_meta( $episode_id, 'ng_entities', true ) );
			foreach ( $tags as &$tag ) {
				if ( $tag['slug'] === $term->slug ) {
					$tag['kind'] = $kind;
					if ( 'place' !== $kind ) {
						$tag['parent'] = '';
						$tag['level']  = '';
					}
				}
			}
			unset( $tag );
			self::$syncing = true;
			update_post_meta( $episode_id, 'ng_entities', wp_slash( $tags ) );
			self::$syncing = false;
		}
		Net_Gain_Entities::flush();
		Net_Gain_Site_Changes::touch();
	}

	/**
	 * Applies tag_changes() to one newscast. Only the tags named are touched. Returns 'changed' (bool) and 'kept'
	 * (name => kind) for tags added under one list that already exist under another: they keep their type.
	 */
	public static function set_from_editor( $episode_id, array $changes, $user_id ) {
		$result     = array( 'changed' => false, 'kept' => array() );
		$podcast_id = (int) get_post_meta( $episode_id, 'ng_website_post_id', true );
		$taxonomy   = self::taxonomy( wp_get_post_parent_id( $episode_id ) );
		if ( ! $podcast_id || ! taxonomy_exists( $taxonomy ) ) {
			return $result;
		}
		$before = wp_get_object_terms( $podcast_id, $taxonomy, array( 'fields' => 'names' ) );

		foreach ( $changes['remove'] as $name ) {
			$term = get_term_by( 'name', $name, $taxonomy );
			if ( $term ) {
				wp_remove_object_terms( $podcast_id, (int) $term->term_id, $taxonomy );
			}
		}
		foreach ( $changes['add'] as $name => $kind ) {
			$name = (string) $name;    // a name like 2026 arrives as a number
			$term = get_term_by( 'name', $name, $taxonomy );
			if ( $term ) {
				$has = (string) get_term_meta( $term->term_id, self::KIND, true );
				if ( '' !== $has && $has !== $kind ) {
					$result['kept'][ $name ] = $has;
				}
				$term_id = (int) $term->term_id;
			} else {
				$made = wp_insert_term( wp_slash( (string) $name ), $taxonomy );
				if ( is_wp_error( $made ) ) {
					continue;
				}
				$term_id = (int) $made['term_id'];
				update_term_meta( $term_id, self::KIND, $kind );
			}
			wp_set_object_terms( $podcast_id, array( $term_id ), $taxonomy, true );
		}

		$after = wp_get_object_terms( $podcast_id, $taxonomy, array( 'fields' => 'names' ) );
		sort( $before );
		sort( $after );
		$history = array();
		if ( $before !== $after ) {
			self::write_entities( $episode_id );
			Net_Gain_Newscast_Fields::mark_edited( $episode_id, array( 'tags' ) );
			$history['tags'] = implode( ', ', $before );
		}
		foreach ( $changes['retype'] as $name => $kind ) {
			$name = (string) $name;    // a name like 2026 arrives as a number
			$term = get_term_by( 'name', $name, $taxonomy );
			if ( $term && get_term_meta( $term->term_id, self::KIND, true ) !== $kind ) {
				$history[ 'type of ' . $name ] = (string) get_term_meta( $term->term_id, self::KIND, true );
				self::retype( $term, $kind );
			}
		}
		if ( $history ) {
			Net_Gain_Newscast_Fields::remember( $episode_id, $history, $user_id );
			$result['changed'] = true;
		}
		return $result;
	}

	private static function episodes_with_term( $term_id, $taxonomy ) {
		$posts = get_objects_in_term( (int) $term_id, $taxonomy );
		$out   = array();
		foreach ( is_wp_error( $posts ) ? array() : $posts as $podcast_id ) {
			$episode_id = (int) get_post_meta( $podcast_id, '_ng_source_episode_id', true );
			if ( $episode_id ) {
				$out[] = $episode_id;
			}
		}
		return $out;
	}

	/** A tag renamed or retyped on the Tags screen. */
	public static function term_edited( $term_id, $tt_id, $taxonomy ) {
		if ( 0 !== strpos( $taxonomy, self::PREFIX ) ) {
			return;
		}
		// phpcs:ignore WordPress.Security.NonceVerification.Missing -- WordPress has checked it for this screen
		if ( isset( $_POST['ng_kind'] ) ) {
			$kind = sanitize_key( wp_unslash( $_POST['ng_kind'] ) ); // phpcs:ignore WordPress.Security.NonceVerification.Missing
			if ( isset( Net_Gain_Entities::kinds()[ $kind ] ) ) {
				update_term_meta( $term_id, self::KIND, $kind );
			}
		}
		foreach ( self::episodes_with_term( $term_id, $taxonomy ) as $episode_id ) {
			self::write_entities( $episode_id );
		}
	}

	public static function term_deleting( $term_id, $taxonomy ) {
		if ( 0 !== strpos( $taxonomy, self::PREFIX ) ) {
			return;
		}
		$episodes = self::episodes_with_term( $term_id, $taxonomy );
		$term     = get_term( $term_id, $taxonomy );
		if ( ! $term || is_wp_error( $term ) ) {
			return;
		}
		foreach ( $episodes as $episode_id ) {
			$tags          = Net_Gain_Entities::clean_tags( get_post_meta( $episode_id, 'ng_entities', true ) );
			$tags          = array_values( array_filter( $tags, function ( $t ) use ( $term ) { return $t['slug'] !== $term->slug; } ) );
			self::$syncing = true;
			update_post_meta( $episode_id, 'ng_entities', wp_slash( $tags ) );
			self::$syncing = false;
			Net_Gain_Newscast_Fields::mark_edited( $episode_id, array( 'tags' ) );
		}
		Net_Gain_Entities::flush();
	}
}
