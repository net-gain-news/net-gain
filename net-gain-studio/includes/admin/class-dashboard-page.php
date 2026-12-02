<?php
/**
 * Operations dashboard (Spec Section 10): one day at a time, rows = Active
 * shows, columns = the 8 pipeline steps. Test shows (Section 13) live in a
 * native <details> disclosure, collapsed by default - the literal "turning
 * triangle" the spec describes, with zero JS. Only Active shows appear in
 * the main grid - a Paused/Concluded show will never produce a new episode,
 * so an endless blank gray row for it every day would just be noise; its
 * history is still reachable via the Episodes list (Phase 4).
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Dashboard_Page {

	const SLUG = 'net-gain-studio';

	// Order matches actual processing order (Phase 8): images render
	// immediately once audio is received, independent of publish timing
	// (Section 8.3) - metadata is deliberately deferred until publish time,
	// alongside the three publish steps that depend on it. Images-before-
	// metadata reflects that, not an arbitrary preference (2026-09-12).
	const COLUMNS = array(
		'script_generated'    => 'Script',
		'script_reviewed'     => 'Reviewed',
		'audio_received'      => 'Audio',
		'images_rendered'     => 'Images',
		'metadata_generated'  => 'Metadata',
		'captivate_published' => 'Captivate',
		'website_published'   => 'Website',
		'youtube_published'   => 'YouTube',
		'kit_emailed'         => 'Email',
		'linkedin_posted'     => 'LinkedIn',
	);

	public static function render() {
		if ( ! current_user_can( Net_Gain_Admin_Menu::CAPABILITY ) ) {
			wp_die( 'You do not have permission to access this page.' );
		}

		$date = self::selected_date();
		?>
		<div class="wrap ng-dashboard">
			<h1><?php echo esc_html( gmdate( 'l, F j, Y', self::to_timestamp( $date ) ) ); ?></h1>
			<p>
				<a class="button" href="<?php echo esc_url( self::date_url( self::shift_date( $date, -1 ) ) ); ?>">&larr; Previous day</a>
				<a class="button" href="<?php echo esc_url( self::date_url( self::default_today() ) ); ?>">Today</a>
				<a class="button" href="<?php echo esc_url( self::date_url( self::shift_date( $date, 1 ) ) ); ?>">Next day &rarr;</a>
			</p>

			<?php
			$all_shows  = self::get_shows();
			$live_shows = array_filter( $all_shows, fn( $s ) => empty( $s['is_test'] ) );
			$test_shows = array_filter( $all_shows, fn( $s ) => ! empty( $s['is_test'] ) );
			?>

			<?php if ( empty( $live_shows ) ) : ?>
				<p>No active shows yet.</p>
			<?php else : ?>
				<?php self::render_table( $live_shows, $date ); ?>
			<?php endif; ?>

			<?php if ( ! empty( $test_shows ) ) : ?>
				<details class="ng-test-shows">
					<summary>Test shows (<?php echo count( $test_shows ); ?>)</summary>
					<?php self::render_table( $test_shows, $date ); ?>
				</details>
			<?php endif; ?>
		</div>
		<?php
	}

	private static function render_table( $shows, $date ) {
		?>
		<table class="wp-list-table widefat fixed striped ng-dashboard-table">
			<thead>
				<tr>
					<th>Show</th>
					<?php foreach ( self::COLUMNS as $label ) : ?>
						<th><?php echo esc_html( $label ); ?></th>
					<?php endforeach; ?>
				</tr>
			</thead>
			<tbody>
				<?php foreach ( $shows as $show ) : ?>
					<?php self::render_row( $show, $date ); ?>
				<?php endforeach; ?>
			</tbody>
		</table>
		<?php
	}

	private static function render_row( $show, $date ) {
		$episode = self::find_episode_for_date( $show['id'], $date );
		?>
		<tr>
			<?php // No .ng-cell-label here - the show name is already self-explanatory as the mobile card's title, unlike the bare LED dots in every other cell. ?>
			<td class="ng-show-cell">
				<strong><?php echo esc_html( $show['name'] ); ?></strong>
				<?php self::render_episode_links( $episode ); ?>
			</td>
			<?php foreach ( array_keys( self::COLUMNS ) as $step_key ) : ?>
				<?php self::render_cell( $step_key, $episode, $show ); ?>
			<?php endforeach; ?>
		</tr>
		<?php
	}

	/**
	 * The two ways into the selected day's episode: its settings (this plugin's episode screen, with the publishing buttons)
	 * and its content (the public podcast post in the WordPress editor). The status dots also link to things, but nothing
	 * about a dot says so. The podcast post only exists once the episode's website page has been published.
	 */
	private static function render_episode_links( $episode ) {
		if ( ! $episode ) {
			return;
		}
		$settings_url = add_query_arg(
			array( 'page' => Net_Gain_Episode_Detail_Page::SLUG, 'episode_id' => $episode['id'] ),
			admin_url( 'admin.php' )
		);
		$content_id  = $episode['website_post_id'];
		$content     = $content_id ? get_post( $content_id ) : null;
		$content_url = ( $content && 'trash' !== $content->post_status && current_user_can( 'edit_post', $content_id ) )
			? get_edit_post_link( $content_id, 'raw' )
			: '';
		?>
		<span class="ng-episode-links">
			<?php if ( Net_Gain_REST_Permissions::can_manage_episode( $episode['id'] ) ) : ?>
				<a href="<?php echo esc_url( $settings_url ); ?>" target="_blank" rel="noopener">Episode settings</a>
			<?php endif; ?>
			<?php if ( $content_url ) : ?>
				<a href="<?php echo esc_url( $content_url ); ?>" target="_blank" rel="noopener">Episode content</a>
			<?php elseif ( ! $content ) : ?>
				<span class="ng-episode-links-none">No episode content until the website page is published.</span>
			<?php endif; ?>
		</span>
		<?php
	}

	private static function render_cell( $step_key, $episode, $show ) {
		// The mobile card label is a real element (.ng-cell-label), not CSS-
		// generated content (content: attr(data-label) on a <td> switched to
		// display:flex) - confirmed live (2026-09-17) that combination silently
		// drops the generated text on at least one real mobile browser while
		// the surrounding flex layout still renders fine, which is a known-flaky
		// pattern (pseudo-element content on a table cell repurposed as a flex
		// container). A real span has no such edge case, in any browser.
		$label = sprintf( '<span class="ng-cell-label">%s</span>', esc_html( self::COLUMNS[ $step_key ] ) );

		if ( ! $episode ) {
			printf( '<td>%1$s<span class="ng-led ng-led-pending" title="No episode for this show on this date yet."></span></td>', $label );
			return;
		}

		$step_status  = $episode['step_status'];
		$finalization = $episode['finalization'];
		$cell_status  = Net_Gain_Dashboard_Status::compute_cell_status( $step_key, $step_status, $finalization, $show );
		$tooltip      = Net_Gain_Dashboard_Status::tooltip( $step_key, $cell_status, $step_status, $show );
		$url          = self::artifact_url( $step_key, $episode );

		$led = sprintf(
			'<span class="ng-led ng-led-%1$s" title="%2$s"></span>',
			esc_attr( $cell_status ),
			esc_attr( $tooltip )
		);

		echo '<td>' . $label;
		if ( $url ) {
			printf( '<a href="%1$s" target="_blank" rel="noopener">%2$s</a>', esc_url( $url ), $led );
		} else {
			echo $led;
		}
		echo '</td>';
	}

	private static function artifact_url( $step_key, $episode ) {
		$review_url = add_query_arg(
			array( 'page' => Net_Gain_Script_Review_Page::SLUG, 'episode_id' => $episode['id'] ),
			admin_url( 'admin.php' )
		);
		$detail_url = add_query_arg(
			array( 'page' => Net_Gain_Episode_Detail_Page::SLUG, 'episode_id' => $episode['id'] ),
			admin_url( 'admin.php' )
		);

		switch ( $step_key ) {
			case 'script_generated':
			case 'script_reviewed':
				return 'ready' === Net_Gain_Step_Status::script_phase( $episode['step_status'] ) ? $review_url : '';
			case 'audio_received':
				return $episode['audio_id'] ? wp_get_attachment_url( $episode['audio_id'] ) : '';
			case 'metadata_generated':
			case 'images_rendered':
				return $detail_url;
			case 'captivate_published':
				return $episode['url_captivate'];
			case 'website_published':
				return $episode['url_website'];
			case 'youtube_published':
				return $episode['url_youtube'];
			case 'kit_emailed':
				return '';
			case 'linkedin_posted':
				return $episode['linkedin_urn'] ? 'https://www.linkedin.com/feed/update/' . rawurlencode( $episode['linkedin_urn'] ) . '/' : '';
		}
		return '';
	}

	private static function find_episode_for_date( $show_id, $date ) {
		$posts = get_posts(
			array(
				'post_type'      => Net_Gain_CPT_Episode::POST_TYPE,
				'post_parent'    => $show_id,
				'posts_per_page' => 1,
				'meta_key'       => 'ng_episode_date',
				'meta_value'     => $date,
			)
		);
		if ( empty( $posts ) ) {
			return null;
		}

		$post = $posts[0];
		$step_status = get_post_meta( $post->ID, 'ng_step_status', true );
		$finalization = get_post_meta( $post->ID, 'ng_finalization', true );

		return array(
			'id'            => $post->ID,
			'step_status'   => is_array( $step_status ) ? $step_status : Net_Gain_Step_Status::default_status(),
			'finalization'  => is_array( $finalization ) ? $finalization : array(),
			'audio_id'      => (int) get_post_meta( $post->ID, 'ng_audio_attachment_id', true ),
			'url_captivate' => get_post_meta( $post->ID, 'ng_url_captivate', true ),
			'url_website'   => get_post_meta( $post->ID, 'ng_url_website', true ),
			'website_post_id' => (int) get_post_meta( $post->ID, 'ng_website_post_id', true ),
			'url_youtube'   => get_post_meta( $post->ID, 'ng_url_youtube', true ),
			'linkedin_urn'  => (string) get_post_meta( $post->ID, 'ng_linkedin_post_urn', true ),
		);
	}

	private static function get_shows() {
		$posts = get_posts(
			array(
				'post_type'      => Net_Gain_CPT_Show::POST_TYPE,
				'posts_per_page' => -1,
				'meta_key'       => 'ng_status',
				'meta_value'     => 'active',
				'orderby'        => 'title',
				'order'          => 'ASC',
			)
		);

		return array_map(
			function ( $post ) {
				return array(
					'id'      => $post->ID,
					'name'    => $post->post_title,
					'is_test' => (bool) get_post_meta( $post->ID, 'ng_is_test', true ),
					'publish_mode' => get_post_meta( $post->ID, 'ng_publish_mode', true ),
					// Drives youtube_published's pending/failure tooltips below - 'not
					// connected' is a valid, expected state for a show that doesn't
					// publish to YouTube, not an error (Spec Section 6.3).
					'youtube_connected' => Net_Gain_Secrets::exists( 'show', $post->ID, 'youtube_oauth' ),
					// Drives kit_emailed's pending tooltip: a show that does not email through Kit is not behind, it just has no email step.
					'kit_enabled'       => (bool) get_post_meta( $post->ID, 'ng_kit_enabled', true ),
					// Drives linkedin_posted's pending tooltip, the same way.
					'linkedin_enabled'  => (bool) get_post_meta( $post->ID, 'ng_linkedin_enabled', true ),
				);
			},
			$posts
		);
	}

	private static function selected_date() {
		if ( ! empty( $_GET['ng_date'] ) ) {
			$date = sanitize_text_field( wp_unslash( $_GET['ng_date'] ) );
			if ( preg_match( '/^\d{4}-\d{2}-\d{2}$/', $date ) ) {
				return $date;
			}
		}
		return self::default_today();
	}

	/**
	 * "Today" has no single correct answer once shows can have different
	 * script time zones (ng_script_timezone, Section 4) - the site's own configured
	 * timezone (what current_time() would use) has no necessary relationship
	 * to any show's. Confirmed live (2026-09-10): the site's timezone was UTC
	 * while a show's script time zone was America/Vancouver, and defaulting
	 * to the site's "today" landed a day ahead of the show's actual recording
	 * day, so a freshly generated episode's row appeared to not exist at all.
	 *
	 * Defaults to the EARLIEST local date across all active shows' script
	 * time zones - the show that has least recently rolled over to a new day -
	 * so a freshly generated episode is never skipped past by a more easterly
	 * show having already turned its calendar page. The tradeoff: a more
	 * easterly show's row may show one day "ahead" of its own local date
	 * until you page forward - acceptable, since Previous/Next day navigation
	 * is right there, and understating how far a day has progressed is safer
	 * than skipping a day's episode entirely.
	 */
	private static function default_today() {
		$today_dates = array();
		foreach ( self::active_show_timezones() as $tz_name ) {
			try {
				$tz = new DateTimeZone( $tz_name ?: 'UTC' );
			} catch ( Exception $e ) {
				$tz = new DateTimeZone( 'UTC' );
			}
			$today_dates[] = ( new DateTime( 'now', $tz ) )->format( 'Y-m-d' );
		}

		if ( empty( $today_dates ) ) {
			return current_time( 'Y-m-d' );
		}

		sort( $today_dates );
		return $today_dates[0];
	}

	private static function active_show_timezones() {
		$show_ids = get_posts(
			array(
				'post_type'      => Net_Gain_CPT_Show::POST_TYPE,
				'posts_per_page' => -1,
				'meta_key'       => 'ng_status',
				'meta_value'     => 'active',
				'fields'         => 'ids',
			)
		);

		return array_map( array( 'Net_Gain_Timezones', 'script_zone' ), $show_ids );
	}

	private static function shift_date( $date, $days ) {
		return gmdate( 'Y-m-d', self::to_timestamp( $date ) + ( $days * DAY_IN_SECONDS ) );
	}

	/**
	 * Parses a "Y-m-d" string as UTC explicitly, unlike strtotime() (which uses
	 * PHP's configured local timezone to parse a bare date string) combined with
	 * gmdate() (always UTC) - that mismatch can silently shift the displayed date
	 * by a day depending on server timezone config. Spec Section 1: never assume.
	 */
	private static function to_timestamp( $date ) {
		list( $year, $month, $day ) = array_map( 'intval', explode( '-', $date ) );
		return gmmktime( 0, 0, 0, $month, $day, $year );
	}

	private static function date_url( $date ) {
		return add_query_arg( array( 'page' => self::SLUG, 'ng_date' => $date ), admin_url( 'admin.php' ) );
	}
}
