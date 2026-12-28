<?php
/**
 * One short notice shown on the site's home page and every show's home page (for example: on holiday until a date).
 * Set under Net Gain Studio > Announcement. It stops showing at its end time: the pages leave it out, the background
 * job is told to clear the server's page copies, and a copy of a page still held after that hides it in the browser.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Announcement {

	const OPTION     = 'ng_announcement';
	const MENU_SLUG  = 'net-gain-announcement';
	const ACTION     = 'ng_save_announcement';
	const CAPABILITY = 'manage_options';
	const ZONE       = 'America/New_York';

	public static function register() {
		add_action( 'admin_menu', array( __CLASS__, 'add_menu' ), 20 );
		add_action( 'admin_post_' . self::ACTION, array( __CLASS__, 'save' ) );
	}

	public static function get() {
		return array_merge(
			array( 'message' => '', 'link_text' => '', 'link_url' => '', 'until' => 0, 'zone' => self::ZONE, 'down' => false, 'expired' => false ),
			(array) get_option( self::OPTION, array() )
		);
	}

	/** Pure: 'empty', 'down', 'no_end', 'expired' or 'live'. */
	public static function state( array $notice, $now ) {
		if ( '' === trim( (string) $notice['message'] ) ) {
			return 'empty';
		}
		if ( ! empty( $notice['down'] ) ) {
			return 'down';
		}
		if ( (int) $notice['until'] <= 0 ) {
			return 'no_end';
		}
		return (int) $notice['until'] > $now ? 'live' : 'expired';
	}

	/** Pure: the moment a date and time mean in a zone, or 0 when either is missing or not real. */
	public static function until_from( $date, $time, $zone ) {
		$at = DateTimeImmutable::createFromFormat( '!Y-m-d H:i', "$date $time", new DateTimeZone( $zone ) );
		return $at && $at->format( 'Y-m-d H:i' ) === "$date $time" ? $at->getTimestamp() : 0;
	}

	/** Pure: the band as it appears on a page. */
	public static function markup( array $notice ) {
		$link = '';
		if ( '' !== $notice['link_url'] ) {
			$link = ' <a href="' . esc_url( $notice['link_url'] ) . '">' . esc_html( '' !== $notice['link_text'] ? $notice['link_text'] : 'Read more' ) . '</a>';
		}
		// data-nosnippet: a temporary notice must not become the page's description in search results.
		return '<div class="ng-notice" data-nosnippet data-ng-until="' . (int) $notice['until'] . '">'
			. '<span class="mono ng-notice-l">Notice</span><p class="ng-notice-t">' . esc_html( $notice['message'] ) . $link . '</p></div>'
			. '<script>!function(e){Date.now()>=1e3*e.getAttribute("data-ng-until")&&e.remove()}(document.currentScript.previousElementSibling)</script>';
	}

	/** For the templates: the band, or nothing when no notice is live. */
	public static function html() {
		$notice = self::get();
		return 'live' === self::state( $notice, time() ) ? self::markup( $notice ) : '';
	}

	/** Called on the background job's every pass: notes an end time that has passed, once, so the page copies are cleared. */
	public static function expire_if_due() {
		$notice = self::get();
		if ( empty( $notice['expired'] ) && 'expired' === self::state( $notice, time() ) ) {
			$notice['expired'] = true;
			update_option( self::OPTION, $notice );
			Net_Gain_Site_Changes::touch();
		}
	}

	public static function add_menu() {
		add_submenu_page( 'net-gain-studio', 'Announcement', 'Announcement', self::CAPABILITY, self::MENU_SLUG, array( __CLASS__, 'render_screen' ) );
	}

	public static function save() {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			wp_die( 'You are not allowed to do that.' );
		}
		check_admin_referer( self::ACTION );
		$notice = self::get();
		if ( isset( $_POST['ng_take_down'] ) ) {
			$notice['down'] = true;
		} else {
			$field = function ( $key ) {
				return isset( $_POST[ $key ] ) ? sanitize_text_field( wp_unslash( $_POST[ $key ] ) ) : '';
			};
			$zone   = Net_Gain_Timezones::sanitize( $field( 'zone' ) );
			$notice = array(
				'message'   => $field( 'message' ),
				'link_text' => $field( 'link_text' ),
				'link_url'  => isset( $_POST['link_url'] ) ? esc_url_raw( wp_unslash( $_POST['link_url'] ) ) : '',
				'zone'      => '' !== $zone ? $zone : Net_Gain_Timezones::site(),
				'down'      => false,
				'expired'   => false,
			);
			$notice['until'] = self::until_from( $field( 'until_date' ), $field( 'until_time' ), $notice['zone'] );
		}
		update_option( self::OPTION, $notice );
		Net_Gain_Site_Changes::touch();
		wp_safe_redirect( add_query_arg( array( 'page' => self::MENU_SLUG, 'saved' => '1' ), admin_url( 'admin.php' ) ) );
		exit;
	}

	public static function render_screen() {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			return;
		}
		$notice = self::get();
		$state  = self::state( $notice, time() );
		$zone   = Net_Gain_Timezones::is_valid( $notice['zone'] ) ? $notice['zone'] : self::ZONE;
		$at     = (int) $notice['until'] > 0 ? ( new DateTimeImmutable( '@' . (int) $notice['until'] ) )->setTimezone( new DateTimeZone( $zone ) ) : null;
		$when   = $at ? $at->format( 'l, F j, Y \a\t g:i A T' ) : '';
		$status = array(
			'empty'   => array( 'info', 'No notice. Nothing extra is showing on the site.' ),
			'down'    => array( 'info', 'Taken down. Save again to show it.' ),
			'no_end'  => array( 'warning', 'Not showing: give it a date and time to disappear.' ),
			'expired' => array( 'warning', "Not showing: it ended on $when." ),
			'live'    => array( 'success', "Showing now. It comes down on $when." ),
		);
		?>
		<div class="wrap">
			<h1>Announcement</h1>
			<div class="notice notice-<?php echo esc_attr( $status[ $state ][0] ); ?> inline"><p><?php echo esc_html( $status[ $state ][1] ); ?></p></div>
			<p style="max-width:700px">A short notice shown on the home page and on every show's home page, above the sponsor line where there is one. It reaches visitors within a minute or two of saving.</p>
			<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>">
				<input type="hidden" name="action" value="<?php echo esc_attr( self::ACTION ); ?>">
				<?php wp_nonce_field( self::ACTION ); ?>
				<table class="form-table" role="presentation">
					<tr>
						<th><label for="ng-an-message">Message</label></th>
						<td><textarea id="ng-an-message" name="message" rows="3" maxlength="300" class="large-text"><?php echo esc_textarea( $notice['message'] ); ?></textarea></td>
					</tr>
					<tr>
						<th><label for="ng-an-link-url">Link (optional)</label></th>
						<td>
							<p><input type="url" id="ng-an-link-url" name="link_url" class="regular-text" placeholder="https://" value="<?php echo esc_attr( $notice['link_url'] ); ?>"></p>
							<p><label for="ng-an-link-text">Link words</label> <input type="text" id="ng-an-link-text" name="link_text" class="regular-text" placeholder="Read more" value="<?php echo esc_attr( $notice['link_text'] ); ?>"></p>
						</td>
					</tr>
					<tr>
						<th><label for="ng-an-date">Disappears at</label></th>
						<td>
							<input type="date" id="ng-an-date" name="until_date" required value="<?php echo esc_attr( $at ? $at->format( 'Y-m-d' ) : '' ); ?>">
							<input type="time" name="until_time" required aria-label="Time it disappears" value="<?php echo esc_attr( $at ? $at->format( 'H:i' ) : '' ); ?>">
							<select name="zone" aria-label="Time zone"><?php echo Net_Gain_Timezones::select_options( $zone ); // phpcs:ignore WordPress.Security.EscapeOutput -- escaped in the helper ?></select>
						</td>
					</tr>
				</table>
				<p class="submit">
					<?php submit_button( 'Save and show', 'primary', 'ng_show', false ); ?>
					<?php if ( 'live' === $state ) : ?>
						<?php submit_button( 'Take down now', 'secondary', 'ng_take_down', false, array( 'formnovalidate' => 'formnovalidate' ) ); ?>
					<?php endif; ?>
				</p>
			</form>
		</div>
		<?php
	}
}
