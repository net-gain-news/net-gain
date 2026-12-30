<?php
/**
 * Notes when something visitors see was changed. The server keeps copies of pages and this process cannot clear them, so
 * the background job does on its next pass (pipeline/site_cache.py), from the time recorded here.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Site_Changes {

	const OPTION = 'ng_site_changed_at';
	const META   = array( 'ng_page_content', 'ng_page_wording', 'ng_image_square_id', 'ng_image_1200x630_id', 'cover_image_id', 'ng_index_history', 'ng_index_snapshot' );

	public static function register() {
		add_action( 'save_post_page', array( __CLASS__, 'touch' ) );
		add_action( 'profile_update', array( __CLASS__, 'touch' ) );   // an anchor's bio page
		add_action( 'save_post_podcast', array( __CLASS__, 'touch' ) );
		add_action( 'added_post_meta', array( __CLASS__, 'meta' ), 10, 3 );
		add_action( 'updated_post_meta', array( __CLASS__, 'meta' ), 10, 3 );
		add_action( 'add_option_ng_site_wording', array( __CLASS__, 'touch' ) );
		add_action( 'update_option_ng_site_wording', array( __CLASS__, 'touch' ) );
		add_action( 'set_object_terms', array( __CLASS__, 'terms' ), 10, 4 );
	}

	public static function meta( $meta_id, $post_id, $key ) {
		if ( in_array( $key, self::META, true ) ) {
			self::touch();
		}
	}

	public static function terms( $post_id, $terms, $term_taxonomy_ids, $taxonomy ) {
		if ( 0 === strpos( (string) $taxonomy, 'ng_tag_' ) ) {
			self::touch();
		}
	}

	public static function touch() {
		update_option( self::OPTION, (string) microtime( true ), false );
	}

	public static function last() {
		return (string) get_option( self::OPTION, '' );
	}
}
