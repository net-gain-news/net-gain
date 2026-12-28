<?php
/**
 * The background job's side of an edit made on the Newscast screen: it reports whether a changed field reached the service
 * it was queued for, and supplies a type for a tag an editor typed in.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_REST_Newscast {

	const MAX_ATTEMPTS = 5;

	public function register_routes() {
		$permission = function ( WP_REST_Request $request ) {
			return Net_Gain_REST_Permissions::can_manage_episode( (int) $request['id'] );
		};
		register_rest_route( 'net-gain/v1', '/episodes/(?P<id>\d+)/updates', array(
			'methods'             => 'POST',
			'callback'            => array( $this, 'report' ),
			'permission_callback' => $permission,
		) );
		register_rest_route( 'net-gain/v1', '/episodes/(?P<id>\d+)/tag-kinds', array(
			'methods'             => 'POST',
			'callback'            => array( $this, 'tag_kinds' ),
			'permission_callback' => $permission,
		) );
	}

	/**
	 * Pure: the queue after a report. A success only clears the entry it was about: if the field was edited again while the
	 * job was sending, the newer number stays queued.
	 */
	public static function after_report( array $pushes, $destination, $seq, $ok, $error ) {
		if ( ! isset( $pushes[ $destination ] ) || (int) $pushes[ $destination ]['seq'] !== (int) $seq ) {
			return $pushes;
		}
		if ( $ok ) {
			unset( $pushes[ $destination ] );
			return $pushes;
		}
		$pushes[ $destination ]['attempts'] = (int) $pushes[ $destination ]['attempts'] + 1;
		$pushes[ $destination ]['error']    = (string) $error;
		return $pushes;
	}

	public function report( WP_REST_Request $request ) {
		$episode_id = (int) $request['id'];
		$pushes     = get_post_meta( $episode_id, Net_Gain_Newscast_Fields::PUSHES, true );
		$pushes     = self::after_report(
			is_array( $pushes ) ? $pushes : array(),
			sanitize_key( $request->get_param( 'destination' ) ),
			(int) $request->get_param( 'seq' ),
			(bool) $request->get_param( 'ok' ),
			sanitize_text_field( (string) $request->get_param( 'error' ) )
		);
		if ( $pushes ) {
			update_post_meta( $episode_id, Net_Gain_Newscast_Fields::PUSHES, wp_slash( $pushes ) );
		} else {
			delete_post_meta( $episode_id, Net_Gain_Newscast_Fields::PUSHES );
		}
		return rest_ensure_response( array( 'pending' => $pushes ) );
	}

	public function tag_kinds( WP_REST_Request $request ) {
		$episode_id = (int) $request['id'];
		$taxonomy   = Net_Gain_Show_Tags::taxonomy( wp_get_post_parent_id( $episode_id ) );
		$kinds      = Net_Gain_Entities::kinds();
		foreach ( (array) $request->get_param( 'kinds' ) as $term_id => $kind ) {
			if ( isset( $kinds[ $kind ] ) && term_exists( (int) $term_id, $taxonomy ) ) {
				update_term_meta( (int) $term_id, Net_Gain_Show_Tags::KIND, $kind );
			}
		}
		Net_Gain_Show_Tags::write_entities( $episode_id );
		return rest_ensure_response( array( 'ok' => true ) );
	}

	/** Every newscast of a show with changes still to be sent, for the tick context. */
	public static function pending_for_show( $show_id ) {
		$episodes = get_posts( array(
			'post_type'      => Net_Gain_CPT_Episode::POST_TYPE,
			'post_status'    => 'publish',
			'post_parent'    => (int) $show_id,
			'posts_per_page' => 50,
			'meta_key'       => Net_Gain_Newscast_Fields::PUSHES,
		) );
		$out = array();
		foreach ( $episodes as $episode ) {
			$pushes = get_post_meta( $episode->ID, Net_Gain_Newscast_Fields::PUSHES, true );
			$due    = array();
			foreach ( is_array( $pushes ) ? $pushes : array() as $destination => $entry ) {
				if ( (int) $entry['attempts'] < self::MAX_ATTEMPTS ) {
					$due[ $destination ] = $entry;
				}
			}
			if ( $due ) {
				$out[] = array(
					'id'           => $episode->ID,
					'episode_date' => get_post_meta( $episode->ID, 'ng_episode_date', true ),
					'pushes'       => $due,
				);
			}
		}
		return $out;
	}
}
