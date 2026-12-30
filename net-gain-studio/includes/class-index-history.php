<?php
/**
 * Dated notes on changes to a show's index (companies added or removed, and why), written under
 * Net Gain Studio > Index History and listed at the bottom of that show's index page. Each show keeps its own.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Index_History {

	const META_KEY   = 'ng_index_history';
	const MENU_SLUG  = 'net-gain-index-history';
	const SAVE       = 'ng_index_history_save';
	const DELETE     = 'ng_index_history_delete';
	const CAPABILITY = 'manage_options';

	public static function register() {
		add_action( 'admin_menu', array( __CLASS__, 'add_menu' ), 20 );
		add_action( 'admin_post_' . self::SAVE, array( __CLASS__, 'save' ) );
		add_action( 'admin_post_' . self::DELETE, array( __CLASS__, 'delete' ) );
	}

	// --- the list itself (no WordPress, so it can be tested on its own) -----------------

	public static function valid_date( $date ) {
		$at = DateTimeImmutable::createFromFormat( '!Y-m-d', (string) $date );
		return $at && $at->format( 'Y-m-d' ) === $date;
	}

	/** The usable notes, newest first: by the date of the change, then by when the note was first written. */
	public static function ordered( $stored ) {
		$entries = array_values( array_filter( is_array( $stored ) ? $stored : array(), function ( $e ) {
			return is_array( $e ) && ! empty( $e['id'] ) && ! empty( $e['note'] ) && self::valid_date( $e['date'] ?? '' );
		} ) );
		usort( $entries, function ( $a, $b ) {
			return array( $b['date'], $b['added'] ?? 0 ) <=> array( $a['date'], $a['added'] ?? 0 );
		} );
		return $entries;
	}

	/** Adds the note, or replaces the one with the same id, keeping when that one was first written. */
	public static function with( array $entries, array $entry ) {
		foreach ( $entries as $i => $old ) {
			if ( $old['id'] === $entry['id'] ) {
				$entry['added'] = $old['added'] ?? $entry['added'];
				$entries[ $i ]  = $entry;
				return self::ordered( $entries );
			}
		}
		$entries[] = $entry;
		return self::ordered( $entries );
	}

	public static function without( array $entries, $id ) {
		return array_values( array_filter( $entries, function ( $e ) use ( $id ) {
			return $e['id'] !== $id;
		} ) );
	}

	public static function find( array $entries, $id ) {
		foreach ( $entries as $e ) {
			if ( $e['id'] === $id ) {
				return $e;
			}
		}
		return null;
	}

	// --- the public page ----------------------------------------------------------------

	public static function entries( $show_id ) {
		return $show_id ? self::ordered( get_post_meta( $show_id, self::META_KEY, true ) ) : array();
	}

	/** The fold at the bottom of the index page: closed until the visitor opens it. */
	public static function markup( array $entries, $heading, $empty ) {
		$out = '<details class="ng-history"><summary class="arch">' . esc_html( $heading ) . '</summary><div class="ng-history-body">';
		if ( ! $entries ) {
			$out .= '<p>' . esc_html( $empty ) . '</p>';
		}
		foreach ( $entries as $e ) {
			$date = DateTimeImmutable::createFromFormat( '!Y-m-d', $e['date'] );
			$out .= '<div class="ng-history-entry"><time class="mono" datetime="' . esc_attr( $e['date'] ) . '">' . esc_html( $date->format( 'M j, Y' ) ) . '</time>'
				. '<div>' . wpautop( wp_kses_post( $e['note'] ) ) . '</div></div>';
		}
		return $out . '</div></details>';
	}

	public static function section( $show_id, $heading, $empty ) {
		return self::markup( self::entries( $show_id ), $heading, $empty );
	}

	// --- the admin screen ---------------------------------------------------------------

	public static function add_menu() {
		add_submenu_page( 'net-gain-studio', 'Index History', 'Index History', self::CAPABILITY, self::MENU_SLUG, array( __CLASS__, 'render' ) );
	}

	/** Shows that have an index sheet, or notes left from when they had one. */
	private static function shows() {
		return array_values( array_filter(
			get_posts( array( 'post_type' => 'ng_show', 'post_status' => 'publish', 'posts_per_page' => -1, 'orderby' => 'title', 'order' => 'ASC' ) ),
			function ( $show ) {
				return get_post_meta( $show->ID, 'ng_index_sheet_url', true ) || self::entries( $show->ID );
			}
		) );
	}

	private static function screen_url( $show_id, array $more = array() ) {
		return add_query_arg( array_merge( array( 'page' => self::MENU_SLUG, 'show' => $show_id ), $more ), admin_url( 'admin.php' ) );
	}

	public static function render() {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			return;
		}
		$shows = self::shows();
		echo '<div class="wrap"><h1>Index History</h1>';
		if ( ! $shows ) {
			echo '<p>No show has an index yet.</p></div>';
			return;
		}

		$wanted = isset( $_GET['show'] ) ? absint( $_GET['show'] ) : 0;
		$show   = $shows[0];
		foreach ( $shows as $candidate ) {
			if ( $candidate->ID === $wanted ) {
				$show = $candidate;
			}
		}
		$entries = self::entries( $show->ID );
		$editing = isset( $_GET['edit'] ) ? self::find( $entries, sanitize_key( wp_unslash( $_GET['edit'] ) ) ) : null;
		$done    = isset( $_GET['done'] ) ? sanitize_key( wp_unslash( $_GET['done'] ) ) : '';
		$notices = array(
			'saved'   => array( 'success', 'Saved. The index page shows it within a minute or two.' ),
			'deleted' => array( 'success', 'Deleted.' ),
			'empty'   => array( 'error', 'Nothing was saved: a note needs a date and some text.' ),
		);
		if ( isset( $notices[ $done ] ) ) {
			echo '<div class="notice notice-' . esc_attr( $notices[ $done ][0] ) . '"><p>' . esc_html( $notices[ $done ][1] ) . '</p></div>';
		}

		if ( count( $shows ) > 1 ) {
			echo '<p>';
			foreach ( $shows as $candidate ) {
				echo '<a class="button' . ( $candidate->ID === $show->ID ? ' button-primary' : '' ) . '" href="' . esc_url( self::screen_url( $candidate->ID ) ) . '">' . esc_html( get_the_title( $candidate ) ) . '</a> ';
			}
			echo '</p>';
		}

		echo '<p>Notes for <strong>' . esc_html( get_the_title( $show ) ) . '</strong>. They are public: visitors see them at the bottom of the '
			. '<a href="' . esc_url( home_url( '/' . $show->post_name . '/index/' ) ) . '" target="_blank">index page</a>, under a fold that starts closed, newest first.</p>';

		echo '<h2>' . ( $editing ? 'Edit note' : 'Add a note' ) . '</h2>';
		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="max-width:760px">';
		wp_nonce_field( self::SAVE );
		echo '<input type="hidden" name="action" value="' . esc_attr( self::SAVE ) . '">';
		echo '<input type="hidden" name="show" value="' . (int) $show->ID . '">';
		echo '<input type="hidden" name="entry" value="' . esc_attr( $editing['id'] ?? '' ) . '">';
		echo '<p><label><strong>Date the change takes effect</strong><br><input type="date" name="date" required value="' . esc_attr( $editing['date'] ?? wp_date( 'Y-m-d' ) ) . '"></label></p>';
		echo '<p><strong>What changed, and why</strong></p>';
		wp_editor( $editing['note'] ?? '', 'ng_index_note', array( 'textarea_name' => 'note', 'media_buttons' => false, 'teeny' => true, 'textarea_rows' => 7 ) );
		echo '<p>';
		submit_button( $editing ? 'Save changes' : 'Publish note', 'primary', 'submit', false );
		if ( $editing ) {
			echo ' <a href="' . esc_url( self::screen_url( $show->ID ) ) . '">Cancel</a>';
		}
		echo '</p></form>';

		echo '<h2>Published notes</h2>';
		if ( ! $entries ) {
			echo '<p>None yet.</p></div>';
			return;
		}
		echo '<table class="widefat striped" style="max-width:900px"><thead><tr><th style="width:110px">Date</th><th>Note</th><th style="width:150px"></th></tr></thead><tbody>';
		foreach ( $entries as $e ) {
			echo '<tr><td>' . esc_html( $e['date'] ) . '</td><td>' . wp_kses_post( wpautop( $e['note'] ) ) . '</td><td>';
			echo '<a class="button button-small" href="' . esc_url( self::screen_url( $show->ID, array( 'edit' => $e['id'] ) ) ) . '">Edit</a> ';
			echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="display:inline" onsubmit="return confirm(\'Delete this note from the public page? This cannot be undone.\')">';
			wp_nonce_field( self::DELETE );
			echo '<input type="hidden" name="action" value="' . esc_attr( self::DELETE ) . '">';
			echo '<input type="hidden" name="show" value="' . (int) $show->ID . '">';
			echo '<input type="hidden" name="entry" value="' . esc_attr( $e['id'] ) . '">';
			echo '<button type="submit" class="button button-small button-link-delete">Delete</button></form></td></tr>';
		}
		echo '</tbody></table></div>';
	}

	/** The show a submitted form is for, after checking who sent it. */
	private static function submitted_show( $action ) {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			wp_die( 'You cannot do that.', 403 );
		}
		check_admin_referer( $action );
		$show_id = isset( $_POST['show'] ) ? absint( $_POST['show'] ) : 0;
		if ( 'ng_show' !== get_post_type( $show_id ) ) {
			wp_die( 'That show was not found.', 404 );
		}
		return $show_id;
	}

	private static function store( $show_id, array $entries, $done ) {
		update_post_meta( $show_id, self::META_KEY, wp_slash( $entries ) );
		wp_safe_redirect( self::screen_url( $show_id, array( 'done' => $done ) ) );
		exit;
	}

	public static function save() {
		$show_id = self::submitted_show( self::SAVE );
		$date    = isset( $_POST['date'] ) ? sanitize_text_field( wp_unslash( $_POST['date'] ) ) : '';
		$note    = isset( $_POST['note'] ) ? trim( wp_kses_post( wp_unslash( $_POST['note'] ) ) ) : '';
		$id      = isset( $_POST['entry'] ) ? sanitize_key( wp_unslash( $_POST['entry'] ) ) : '';

		if ( ! self::valid_date( $date ) || '' === trim( wp_strip_all_tags( $note ) ) ) {
			wp_safe_redirect( self::screen_url( $show_id, array( 'done' => 'empty' ) ) );
			exit;
		}

		$entry = array(
			'id'    => '' !== $id ? $id : strtolower( wp_generate_password( 12, false ) ),
			'date'  => $date,
			'note'  => $note,
			'added' => time(),
			'by'    => get_current_user_id(),
		);
		self::store( $show_id, self::with( self::entries( $show_id ), $entry ), 'saved' );
	}

	public static function delete() {
		$show_id = self::submitted_show( self::DELETE );
		$id      = isset( $_POST['entry'] ) ? sanitize_key( wp_unslash( $_POST['entry'] ) ) : '';
		self::store( $show_id, self::without( self::entries( $show_id ), $id ), 'deleted' );
	}
}
