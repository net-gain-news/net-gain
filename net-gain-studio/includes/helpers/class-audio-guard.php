<?php
/**
 * An uploaded recording publishes at once, so the two mistakes that are certain from the file itself are refused: a file only
 * a few seconds long, and one already used for another day's newscast. Nothing else is checked. Test shows are exempt.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Audio_Guard {

	const MIN_SECONDS = 30;

	/** A WP_Error saying what is wrong, or null. */
	public static function problem( $episode_id, $attachment_id ) {
		$show_id = (int) wp_get_post_parent_id( $episode_id );
		$file    = get_attached_file( $attachment_id );
		if ( ! $file || ! is_readable( $file ) || get_post_meta( $show_id, 'ng_is_test', true ) ) {
			return null;
		}

		require_once ABSPATH . 'wp-admin/includes/media.php';
		$data = wp_read_audio_metadata( $file );
		if ( isset( $data['length'] ) && (int) $data['length'] > 0 && (int) $data['length'] < self::MIN_SECONDS ) {
			return new WP_Error( 'ng_audio_too_short', sprintf( 'That file is only %d seconds long, so it was not published. Choose the full recording.', (int) $data['length'] ), array( 'status' => 400 ) );
		}

		$size     = filesize( $file );
		$episodes = get_posts( array(
			'post_type'      => Net_Gain_CPT_Episode::POST_TYPE,
			'post_status'    => 'any',
			'post_parent'    => $show_id,
			'posts_per_page' => 60,
			'exclude'        => array( (int) $episode_id ),
			'meta_key'       => 'ng_audio_attachment_id',
		) );
		$hash = '';
		foreach ( $episodes as $other ) {
			$other_file = get_attached_file( (int) get_post_meta( $other->ID, 'ng_audio_attachment_id', true ) );
			if ( ! $other_file || ! is_readable( $other_file ) || filesize( $other_file ) !== $size ) {
				continue;
			}
			$hash = $hash ? $hash : md5_file( $file );
			if ( md5_file( $other_file ) === $hash ) {
				return new WP_Error( 'ng_audio_reused', sprintf( 'That is the same recording as the %s newscast, so it was not published. Choose today\'s file.', get_post_meta( $other->ID, 'ng_episode_date', true ) ), array( 'status' => 400 ) );
			}
		}
		return null;
	}
}
