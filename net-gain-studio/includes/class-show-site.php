<?php
/**
 * The things on the website that belong to one show: its sponsor, where its listen links go, the menu label for its
 * index, and its email signup forms. Edited on the show's settings screen and held on the show.
 *
 * Wording that reads the same for every show stays in Net_Gain_Site_Wording.
 *
 * Pages with no show of their own (the company home page, the header everywhere) use the first show.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Show_Site {

	const PREFIX = 'ng_site_';
	const LOGO   = 'ng_site_sponsor_logo_id';

	/** key => type. Stored as show meta under PREFIX . key. */
	const FIELDS = array(
		'sponsor_name'     => 'text',
		'sponsor_url'      => 'url',
		'sponsor_label'    => 'text',
		'sponsor_button'   => 'text',
		'follow_url'       => 'url',
		'apple_url'        => 'url',
		'spotify_url'      => 'url',
		'amazon_url'       => 'url',
		'overcast_url'     => 'url',
		'pocketcasts_url'  => 'url',
		'rss_url'          => 'url',
		'nav_index'        => 'text',
		'form_signup_id'   => 'digits',
		'form_signup_uid'  => 'code',
		'form_news_id'     => 'digits',
		'form_news_uid'    => 'code',
		'form_profile_id'  => 'digits',
		'form_profile_uid' => 'code',
	);

	/** Every show meta key this class owns. */
	public static function meta_keys() {
		$keys = array( self::LOGO );
		foreach ( self::FIELDS as $key => $type ) {
			$keys[] = self::PREFIX . $key;
		}
		return $keys;
	}

	/** The show used where a page belongs to none: the first one that is not a test show. */
	public static function default_show_id() {
		static $id = null;
		if ( null === $id ) {
			$id = 0;
			$shows = get_posts(
				array(
					'post_type'   => Net_Gain_CPT_Show::POST_TYPE,
					'post_status' => 'publish',
					'numberposts' => -1,
					'orderby'     => 'ID',
					'order'       => 'ASC',
					'fields'      => 'ids',
				)
			);
			foreach ( $shows as $show_id ) {
				if ( ! get_post_meta( $show_id, 'ng_is_test', true ) ) {
					$id = (int) $show_id;
					break;
				}
			}
		}
		return $id;
	}

	/** The show's value, unescaped, or $standard when the field is empty. */
	public static function get( $key, $standard = '', $show_id = 0 ) {
		if ( ! isset( self::FIELDS[ $key ] ) ) {
			return $standard;
		}
		$show_id = $show_id ? (int) $show_id : self::default_show_id();
		$value   = $show_id ? (string) get_post_meta( $show_id, self::PREFIX . $key, true ) : '';
		return '' !== trim( $value ) ? $value : $standard;
	}

	/** The sponsor logo's attachment id. The older site-wide setting stands in until the show has its own. */
	public static function logo_id( $show_id = 0 ) {
		$show_id = $show_id ? (int) $show_id : self::default_show_id();
		$id      = $show_id ? (int) get_post_meta( $show_id, self::LOGO, true ) : 0;
		return $id ? $id : (int) get_option( 'ng_edsby_logo_id' );
	}

	/**
	 * An email signup form: array( form number, form code ). The two belong together, so the standard pair is used
	 * unless the show has both.
	 */
	public static function form( $which, $standard_id, $standard_uid, $show_id = 0 ) {
		$id  = self::get( 'form_' . $which . '_id', '', $show_id );
		$uid = self::get( 'form_' . $which . '_uid', '', $show_id );
		return ( '' !== $id && '' !== $uid ) ? array( $id, $uid ) : array( (string) $standard_id, (string) $standard_uid );
	}

	/** Pure: one submitted value as it is stored. */
	public static function clean( $value, $type ) {
		$value = trim( (string) $value );
		if ( 'url' === $type ) {
			return esc_url_raw( $value );
		}
		if ( 'digits' === $type ) {
			return preg_replace( '/\D/', '', $value );
		}
		if ( 'code' === $type ) {
			return preg_replace( '/[^A-Za-z0-9]/', '', $value );
		}
		return sanitize_text_field( $value );
	}

	/** Saves the submitted fields; a field that was not submitted is left as it is. */
	public static function save( $show_id, array $submitted, $logo_id = null ) {
		foreach ( self::FIELDS as $key => $type ) {
			if ( isset( $submitted[ $key ] ) && is_string( $submitted[ $key ] ) ) {
				update_post_meta( $show_id, self::PREFIX . $key, wp_slash( self::clean( $submitted[ $key ], $type ) ) );
			}
		}
		if ( null !== $logo_id ) {
			update_post_meta( $show_id, self::LOGO, (int) $logo_id );
		}
	}
}
