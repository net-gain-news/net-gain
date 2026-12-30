<?php
/**
 * Add/Edit Show: every field in Spec Section 11, in five tabs over one form and one Save button.
 *
 *   Show       the basics and the daily timetable
 *   Editorial  what the scripts follow
 *   Sponsor    everything about the sponsor, wherever it appears
 *   Channels   where episodes and listeners go: listening links, Captivate, YouTube, LinkedIn, email
 *   Graphics   how episode pictures are made
 *
 * Every panel is part of the one form, so hiding a tab never drops a value. Rarely changed settings sit in a closed
 * "Advanced" block on their tab. YouTube connect and disconnect are plain nonce-protected links, since each only
 * starts or ends an OAuth flow.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Edit_Show_Page {

	const TABS = array(
		'show'      => 'Show',
		'editorial' => 'Editorial',
		'sponsor'   => 'Sponsor',
		'channels'  => 'Channels',
		'graphics'  => 'Graphics',
	);

	/** @var array Saved show meta. */
	private static $meta = array();

	public static function render() {
		if ( ! current_user_can( Net_Gain_Admin_Menu::CAPABILITY ) ) {
			wp_die( 'You do not have permission to access this page.' );
		}

		$show_id = isset( $_GET['show_id'] ) ? (int) $_GET['show_id'] : 0;
		$is_new  = 0 === $show_id;
		$show    = $is_new ? null : get_post( $show_id );

		if ( ! $is_new && ! $show ) {
			wp_die( 'Show not found.' );
		}

		self::$meta = array();
		if ( ! $is_new ) {
			foreach ( array_merge( Net_Gain_CPT_Show::meta_keys(), Net_Gain_Show_Site::meta_keys() ) as $key ) {
				self::$meta[ $key ] = get_post_meta( $show_id, $key, true );
			}
		}

		$tab = isset( $_GET['tab'] ) ? sanitize_key( wp_unslash( $_GET['tab'] ) ) : 'show';
		if ( ! isset( self::TABS[ $tab ] ) ) {
			$tab = 'show';
		}

		self::render_notices();
		?>
		<div class="wrap ng-edit-show">
			<h1><?php echo $is_new ? 'Add New Show' : 'Edit Show: ' . esc_html( $show->post_title ); ?></h1>

			<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>">
				<?php wp_nonce_field( 'ng_save_show', 'ng_save_show_nonce' ); ?>
				<input type="hidden" name="action" value="ng_save_show">
				<input type="hidden" name="show_id" value="<?php echo esc_attr( $show_id ); ?>">
				<input type="hidden" name="ng_tab" id="ng_tab" value="<?php echo esc_attr( $tab ); ?>">

				<h2 class="nav-tab-wrapper ng-tabs">
					<?php foreach ( self::TABS as $key => $label ) : ?>
						<a href="#ng-panel-<?php echo esc_attr( $key ); ?>" class="nav-tab<?php echo $key === $tab ? ' nav-tab-active' : ''; ?>" data-tab="<?php echo esc_attr( $key ); ?>"><?php echo esc_html( $label ); ?></a>
					<?php endforeach; ?>
				</h2>

				<?php
				foreach ( self::TABS as $key => $label ) {
					printf( '<div class="ng-panel%s" id="ng-panel-%s" data-tab="%s">', $key === $tab ? ' is-active' : '', esc_attr( $key ), esc_attr( $key ) );
					call_user_func( array( __CLASS__, 'panel_' . $key ), $show_id, $show );
					echo '</div>';
				}
				?>

				<?php submit_button( 'Save changes' ); ?>
			</form>
		</div>
		<?php
	}

	/* ------------------------------------------------------------------------------------------------ tabs */

	private static function panel_show( $show_id, $show ) {
		$is_new = ! $show_id;
		self::table_open();

		self::row( 'Show name', 'ng_title' );
		?>
		<input type="text" id="ng_title" name="ng_title" class="regular-text" required value="<?php echo esc_attr( $show ? $show->post_title : '' ); ?>">
		<?php
		self::help( 'Shown on the website, in Captivate and on YouTube.' );

		if ( $is_new ) {
			self::row( 'Vertical template', 'ng_vertical_id' );
			?>
			<select id="ng_vertical_id" name="ng_vertical_id">
				<option value="0">— None (start with blank guidelines) —</option>
				<?php foreach ( self::get_verticals() as $vertical ) : ?>
					<option value="<?php echo esc_attr( $vertical->ID ); ?>"><?php echo esc_html( $vertical->post_title ); ?></option>
				<?php endforeach; ?>
			</select>
			<a href="<?php echo esc_url( admin_url( 'post-new.php?post_type=' . Net_Gain_CPT_Vertical::POST_TYPE ) ); ?>" target="_blank" rel="noopener">+ Add New Vertical</a>
			<?php
			self::help( 'The starting editorial guidelines.', 'This choice is made once. After saving, the guidelines are an ordinary text you edit on the Editorial tab.' );
		}

		$status = self::get( 'ng_status', 'active' );
		self::row( 'Status', 'ng_status' );
		?>
		<select id="ng_status" name="ng_status">
			<option value="active" <?php selected( 'active', $status ); ?>>Active</option>
			<option value="paused" <?php selected( 'paused', $status ); ?>>Paused</option>
			<option value="concluded" <?php selected( 'concluded', $status ); ?>>Concluded</option>
		</select>
		<?php
		self::help( 'Paused stops all automation until you switch it back.', 'Concluded stops new episodes only. Published episodes are never removed or hidden.' );

		$primary = $is_new ? 0 : Net_Gain_Talent_Assignments::get_effective_talent( $show_id, current_time( 'Y-m-d' ) );
		$users   = get_users( array( 'role__in' => array( Net_Gain_Roles::TALENT_ROLE, 'administrator' ) ) );
		self::row( 'Primary anchor', 'ng_primary_talent' );
		if ( empty( $users ) ) {
			self::help( 'No eligible users yet. Add one under Users, with the role "Net Gain Talent" or "Administrator".' );
		} else {
			?>
			<select id="ng_primary_talent" name="ng_primary_talent">
				<option value="0">— None —</option>
				<?php foreach ( $users as $user ) : ?>
					<option value="<?php echo esc_attr( $user->ID ); ?>" <?php selected( (int) $primary, $user->ID ); ?>><?php echo esc_html( $user->display_name ); ?></option>
				<?php endforeach; ?>
			</select>
			<?php
			self::help( 'Records and is credited as the author of new episodes.', 'Changing this affects future episodes only.' );
		}

		$days = $is_new ? array() : (array) self::get( 'ng_recording_days', array() );
		self::row( 'Recording days' );
		foreach ( array( 'mon' => 'Mon', 'tue' => 'Tue', 'wed' => 'Wed', 'thu' => 'Thu', 'fri' => 'Fri', 'sat' => 'Sat', 'sun' => 'Sun' ) as $key => $label ) {
			?>
			<label style="margin-right:12px"><input type="checkbox" name="ng_recording_days[]" value="<?php echo esc_attr( $key ); ?>" <?php checked( in_array( $key, $days, true ) ); ?>> <?php echo esc_html( $label ); ?></label>
			<?php
		}
		self::help( 'A script is written on these days. Clear them all to pause scripts for a break.' );

		$script_zone = $is_new ? '' : Net_Gain_Timezones::stored_script_zone( $show_id );
		self::row( 'Script time', 'ng_target_time' );
		?>
		<input type="time" id="ng_target_time" name="ng_target_time" value="<?php echo esc_attr( self::get( 'ng_target_time' ) ); ?>">
		<select id="ng_script_timezone" name="ng_script_timezone" data-site-zone="<?php echo esc_attr( Net_Gain_Timezones::site() ); ?>">
			<?php echo Net_Gain_Timezones::select_options( $script_zone ); ?>
		</select>
		<span id="ng_script_tz_now" class="description">Now <?php echo esc_html( Net_Gain_Timezones::now_label( '' !== $script_zone ? $script_zone : Net_Gain_Timezones::site() ) ); ?>.</span>
		<?php
		self::help(
			'The earliest the day’s script is written. It can take up to 10 minutes more.',
			'Pick the time zone the time is tied to, not where the anchor is: for a show that waits for the US markets, choose New York and enter Eastern time. Daylight saving is followed automatically. Recording days and episode dates are read in this zone too.'
		);

		self::row( 'Index sheet', 'ng_index_sheet_url' );
		?>
		<input type="text" id="ng_index_sheet_url" name="ng_index_sheet_url" class="large-text" value="<?php echo esc_attr( self::get( 'ng_index_sheet_url' ) ); ?>">
		<?php
		self::help(
			'The link to the Google Sheet that lists this show’s index companies. Leave empty for a show with no index.',
			'The sheet must be viewable by anyone with the link, and laid out like an existing index sheet: column headings in row 5 and one company per row below. The index’s daily and year-to-date moves are averaged from those rows.'
		);
		if ( $show ) {
			printf( '<p><a href="%s">Write this index’s history notes</a></p>', esc_url( Net_Gain_Index_History::screen_url( $show->ID ) ) );
		}

		$snapshot_time = Net_Gain_Index_Schedule::sanitize_time( $is_new ? '' : self::get( 'ng_index_snapshot_time' ) );
		$snapshot_zone = Net_Gain_Index_Schedule::sanitize_zone( $is_new ? '' : self::get( 'ng_index_snapshot_timezone' ) );
		self::row( 'Market snapshot time', 'ng_index_snapshot_time' );
		?>
		<input type="time" id="ng_index_snapshot_time" name="ng_index_snapshot_time" value="<?php echo esc_attr( $snapshot_time ); ?>" required>
		<select id="ng_index_snapshot_timezone" name="ng_index_snapshot_timezone">
			<?php echo Net_Gain_Timezones::select_options( $snapshot_zone ); ?>
		</select>
		<?php
		self::help(
			'When the day’s index figures are recorded. Set it a few minutes before the script time.',
			'For a show with an index sheet. A script includes the index only if that day’s snapshot has been taken. Scripts and the index page say the figures are "as of" this time. Sheet prices from Google Finance can lag by up to 20 minutes.'
		);
		$script_time = $is_new ? '' : (string) self::get( 'ng_target_time' );
		if ( self::get( 'ng_index_sheet_url' ) && '' !== $script_time ) {
			$taken   = new DateTime( 'today ' . $snapshot_time, new DateTimeZone( $snapshot_zone ) );
			$written = new DateTime( 'today ' . $script_time, new DateTimeZone( Net_Gain_Timezones::script_zone( $show_id ) ) );
			if ( $taken >= $written ) {
				echo '<p class="description" style="color:#b32d2e"><strong>The snapshot is not taken before the script is written, so scripts will leave the index out.</strong></p>';
			}
		}

		self::row( 'Index menu label', 'ng_site_nav_index' );
		self::site_input( 'nav_index' );
		self::help( 'The name of the index in the website’s menu.' );

		if ( $show ) {
			$page = get_page_by_path( $show->post_name );
			if ( $page ) {
				self::row( 'Home page wording' );
				printf( '<a href="%s">Edit the words on the show’s home page</a>', esc_url( get_edit_post_link( $page->ID, 'raw' ) . '#ng-page-wording' ) );
			}
		}

		self::table_close();

		self::advanced_open();

		self::row( 'Web address', 'ng_slug' );
		?>
		<code><?php echo esc_html( trailingslashit( home_url() ) ); ?></code><input type="text" id="ng_slug" name="ng_slug" value="<?php echo esc_attr( $show ? $show->post_name : '' ); ?>">
		<?php
		self::help( $is_new ? 'Lowercase letters, numbers and hyphens.' : 'Leave this alone: changing it breaks links people already have.' );

		$mode = self::get( 'ng_publish_mode', 'immediate' );
		self::row( 'When to publish' );
		?>
		<label style="display:block"><input type="radio" name="ng_publish_mode" value="immediate" class="ng-publish-mode" <?php checked( 'immediate', $mode ); ?>> As soon as the recording is in</label>
		<label style="display:block"><input type="radio" name="ng_publish_mode" value="scheduled" class="ng-publish-mode" <?php checked( 'scheduled', $mode ); ?>> At a set time</label>
		<div class="ng-publish-schedule-row" <?php echo 'scheduled' === $mode ? '' : 'style="display:none"'; ?>>
			<input type="time" id="ng_publish_time" name="ng_publish_time" value="<?php echo esc_attr( self::get( 'ng_publish_time' ) ); ?>">
			<select id="ng_publish_timezone" name="ng_publish_timezone">
				<?php echo Net_Gain_Timezones::select_options( Net_Gain_Timezones::sanitize( self::get( 'ng_publish_timezone' ) ) ); ?>
			</select>
		</div>
		<?php

		self::row( 'Test show', 'ng_is_test' );
		?>
		<label><input type="checkbox" id="ng_is_test" name="ng_is_test" value="1" <?php checked( (bool) self::get( 'ng_is_test', false ) ); ?>> This is a test show</label>
		<?php
		self::help( 'Keeps it folded away on the dashboard and uploads to YouTube as unlisted. Never for a real sponsor’s show.' );

		self::advanced_close();
	}

	private static function panel_editorial( $show_id, $show ) {
		self::table_open();

		self::row( 'Editorial guidelines', 'ng_guidelines_content' );
		if ( ! $show_id ) {
			self::help( 'Created from the vertical template when you first save the show.' );
		} elseif ( self::get( 'ng_guidelines_page_id' ) ) {
			wp_editor(
				get_post_field( 'post_content', self::get( 'ng_guidelines_page_id' ) ),
				'ng_guidelines_content',
				array(
					'textarea_name' => 'ng_guidelines_content',
					'editor_height' => 520,
					'media_buttons' => false,
					'teeny'         => false,
					'quicktags'     => true,
				)
			);
			self::help( 'What every script for this show must follow.' );
		} else {
			self::help( 'No guidelines page was found for this show.' );
		}

		self::row( 'Ticker symbols not to write', 'ng_retired_tickers' );
		?>
		<textarea id="ng_retired_tickers" name="ng_retired_tickers" rows="4" class="regular-text code" placeholder="PWSC PowerSchool"><?php echo esc_textarea( self::get( 'ng_retired_tickers' ) ); ?></textarea>
		<?php
		self::help(
			'One per line: the symbol, a space, the company name.',
			'For symbols that are not trading, for example after a company is taken private. New scripts, show notes and descriptions leave them out. If a company lists again under the same symbol, delete its line; a new symbol is never blocked. Published pages are not changed.'
		);

		self::table_close();

		self::advanced_open();
		self::row( 'Look back for repeats (days)', 'ng_lookback_days' );
		?>
		<input type="number" id="ng_lookback_days" name="ng_lookback_days" min="1" max="365" class="small-text" value="<?php echo esc_attr( self::get( 'ng_lookback_days', 30 ) ); ?>">
		<?php
		self::help( 'How many days of your own final scripts are read so stories are not repeated.' );
		self::advanced_close();
	}

	private static function panel_sponsor( $show_id, $show ) {
		echo '<p class="ng-lead">Used wherever the sponsor appears. Leave a line blank to say nothing there.</p>';
		self::table_open();

		self::row( 'Sponsor name', 'ng_site_sponsor_name' );
		self::site_input( 'sponsor_name' );
		self::help( 'Describes the logo, and is shown in its place if there is no logo.' );

		self::row( 'Website', 'ng_site_sponsor_url' );
		self::site_input( 'sponsor_url', 'url' );
		self::help( 'Where the logo and the button go.' );

		self::row( 'Logo' );
		self::picker( Net_Gain_Show_Site::LOGO, $show_id ? Net_Gain_Show_Site::logo_id( $show_id ) : 0, 'Select the sponsor logo' );
		self::help( 'A picture with a transparent background. The website draws it in a single colour.' );

		self::row( 'Words before the logo', 'ng_site_sponsor_label' );
		self::site_input( 'sponsor_label' );

		self::row( 'Button words', 'ng_site_sponsor_button' );
		self::site_input( 'sponsor_button' );
		self::help( 'An arrow is added after them.' );

		self::row( 'Line on Captivate show notes', 'ng_captivate_notes_footer' );
		?>
		<textarea id="ng_captivate_notes_footer" name="ng_captivate_notes_footer" rows="3" class="large-text code"><?php echo esc_textarea( self::get( 'ng_captivate_notes_footer' ) ); ?></textarea>
		<?php
		self::help( 'Added under every episode’s notes in Captivate and the podcast apps.', 'HTML is allowed: p, a, strong, em, br. The website’s show notes do not use this.' );

		self::row( 'Line on LinkedIn and Facebook posts', 'ng_linkedin_sponsor_line' );
		?>
		<input type="text" id="ng_linkedin_sponsor_line" name="ng_linkedin_sponsor_line" class="large-text" value="<?php echo esc_attr( (string) self::get( 'ng_linkedin_sponsor_line' ) ); ?>">
		<?php
		self::help( 'Put @ before the sponsor’s name to tag their LinkedIn page. Facebook shows the name without the @.', 'The line goes just above the hashtags. Write the name after @ exactly as in the field below. Spell K-12 the usual way; its non-breaking hyphen is added for you.' );

		self::row( 'Sponsor’s LinkedIn page name', 'ng_linkedin_sponsor_name' );
		?>
		<input type="text" id="ng_linkedin_sponsor_name" name="ng_linkedin_sponsor_name" class="regular-text" value="<?php echo esc_attr( (string) self::get( 'ng_linkedin_sponsor_name' ) ); ?>">
		<?php
		self::help( 'Exactly as LinkedIn shows it, or the tag will not work.' );

		$sponsor_page = (int) self::get( 'ng_linkedin_sponsor_page_id', 0 );
		self::row( 'Sponsor’s LinkedIn page number', 'ng_linkedin_sponsor_page_id' );
		?>
		<input type="text" id="ng_linkedin_sponsor_page_id" name="ng_linkedin_sponsor_page_id" class="regular-text" value="<?php echo esc_attr( $sponsor_page ? (string) $sponsor_page : '' ); ?>">
		<?php
		self::help( 'Digits only: the number after /company/ in the page’s LinkedIn admin address.' );

		self::table_close();
	}

	private static function panel_channels( $show_id, $show ) {
		self::channel_listen();
		self::channel_captivate();
		self::channel_youtube( $show_id );
		self::channel_linkedin();
		self::channel_facebook();
		self::channel_email( $show );
	}

	private static function channel_listen() {
		$links = array(
			'follow_url'      => 'Follow button',
			'apple_url'       => 'Apple Podcasts',
			'spotify_url'     => 'Spotify',
			'amazon_url'      => 'Amazon Music',
			'overcast_url'    => 'Overcast',
			'pocketcasts_url' => 'Pocket Casts',
			'rss_url'         => 'RSS feed',
		);
		$set = 0;
		foreach ( array_keys( $links ) as $key ) {
			$set += '' !== (string) self::get( Net_Gain_Show_Site::PREFIX . $key ) ? 1 : 0;
		}
		self::card_open( 'Listening links', sprintf( '%d of %d set', $set, count( $links ) ) );
		self::table_open();
		foreach ( $links as $key => $label ) {
			self::row( $label, 'ng_site_' . $key );
			self::site_input( $key, 'url' );
		}
		self::table_close();
		self::card_close();
	}

	private static function channel_captivate() {
		$id = (string) self::get( 'ng_captivate_show_id' );
		self::card_open( 'Captivate', '' !== $id ? 'Connected' : 'Not set up' );
		self::table_open();
		self::row( 'Captivate show ID', 'ng_captivate_show_id' );
		?>
		<input type="text" id="ng_captivate_show_id" name="ng_captivate_show_id" class="regular-text" value="<?php echo esc_attr( $id ); ?>">
		<?php
		self::help( 'From Captivate’s dashboard. It is first checked when an episode is published.' );
		self::table_close();
		self::card_close();
	}

	private static function channel_youtube( $show_id ) {
		$connected = $show_id && Net_Gain_Secrets::exists( 'show', $show_id, 'youtube_oauth' );
		$title     = (string) self::get( 'ng_youtube_channel_title' );
		self::card_open( 'YouTube', $connected ? 'Connected' . ( '' !== $title ? ': ' . $title : '' ) : 'Not connected' );
		self::table_open();

		self::row( 'Channel' );
		if ( ! $show_id ) {
			self::help( 'Save the show first, then connect its channel.' );
		} else {
			$action = $connected ? 'ng_disconnect_youtube' : 'ng_connect_youtube';
			if ( $connected && '' !== $title ) {
				printf( '<p>%s (channel ID <code>%s</code>)</p>', esc_html( $title ), esc_html( (string) self::get( 'ng_youtube_channel_id' ) ) );
			}
			if ( $connected && 'disallowed' === self::get( 'ng_youtube_phone_verified' ) ) {
				echo '<p class="description" style="color:#b32d2e">This channel does not look phone-verified, so episodes will upload without their thumbnail. Verify it in YouTube (Settings, Channel, Feature eligibility), then connect again.</p>';
			}
			printf(
				'<a class="button" href="%s">%s</a>',
				esc_url( wp_nonce_url( add_query_arg( array( 'action' => $action, 'show_id' => $show_id ), admin_url( 'admin-post.php' ) ), $action ) ),
				$connected ? 'Disconnect the channel' : 'Connect a channel'
			);
			self::help( $connected ? 'Finished episodes upload by themselves. Save any changes before using this button.' : 'Verify the channel’s phone number in YouTube first. Save any changes before using this button.' );
		}

		self::row( 'Description footer', 'ng_youtube_description_boilerplate' );
		?>
		<textarea id="ng_youtube_description_boilerplate" name="ng_youtube_description_boilerplate" rows="5" class="large-text"><?php echo esc_textarea( self::get( 'ng_youtube_description_boilerplate' ) ); ?></textarea>
		<?php
		self::help( 'Added word for word to the end of every description. Plain text only.' );

		self::row( 'Hashtags', 'ng_youtube_hashtags' );
		?>
		<input type="text" id="ng_youtube_hashtags" name="ng_youtube_hashtags" class="large-text" value="<?php echo esc_attr( implode( ' ', Net_Gain_LinkedIn_Settings::sanitize_hashtags( (string) self::get( 'ng_youtube_hashtags', '' ) ) ) ); ?>">
		<?php
		self::help( 'Separated by spaces, without #. The first three show above the title.', 'Letters and numbers only, so write K12. Each episode’s topic hashtags are added after these, six in all at most.' );

		self::table_close();
		self::card_close();
	}

	private static function channel_linkedin() {
		$on = (bool) self::get( 'ng_linkedin_enabled', false );
		self::card_open( 'LinkedIn', $on ? 'On' : 'Off' );
		self::table_open();

		self::row( 'Post episodes', 'ng_linkedin_enabled' );
		?>
		<label><input type="checkbox" id="ng_linkedin_enabled" name="ng_linkedin_enabled" value="1" <?php checked( $on ); ?>> Post each episode to the show’s LinkedIn page</label>
		<?php
		$since = (string) self::get( 'ng_linkedin_since' );
		self::help(
			'' !== $since ? 'Switched on ' . $since . ' (site time).' : 'Only episodes published after you switch it on are posted.',
			'Each post carries the episode’s show notes without the story links, opens with "Today in edtech:" and links to the episode’s page, as soon as that page is live. The sponsor line is on the Sponsor tab. The LinkedIn sign-in is held on the server, not here.'
		);

		$page = (int) self::get( 'ng_linkedin_page_id', 0 );
		self::row( 'Page number', 'ng_linkedin_page_id' );
		?>
		<input type="text" id="ng_linkedin_page_id" name="ng_linkedin_page_id" class="regular-text" value="<?php echo esc_attr( $page ? (string) $page : '' ); ?>">
		<?php
		self::help( 'Digits only: the number after /showcase/ or /company/ in the page’s address.', 'Whoever signs the server in to LinkedIn must be an administrator of this page.' );

		self::row( 'Hashtags', 'ng_linkedin_hashtags' );
		?>
		<input type="text" id="ng_linkedin_hashtags" name="ng_linkedin_hashtags" class="regular-text" value="<?php echo esc_attr( implode( ' ', Net_Gain_LinkedIn_Settings::sanitize_hashtags( (string) self::get( 'ng_linkedin_hashtags', '' ) ) ) ); ?>">
		<?php
		self::help( 'Separated by spaces, without #. Write K12.', 'Up to two hashtags for the day’s topics are added after these, five in all; yours are never dropped for them.' );

		self::table_close();
		self::card_close();
	}

	private static function channel_facebook() {
		$on = (bool) self::get( 'ng_facebook_enabled', false );
		self::card_open( 'Facebook', $on ? 'On' : 'Off' );
		self::table_open();

		self::row( 'Post episodes', 'ng_facebook_enabled' );
		?>
		<label><input type="checkbox" id="ng_facebook_enabled" name="ng_facebook_enabled" value="1" <?php checked( $on ); ?>> Post each episode to the show’s Facebook Page</label>
		<?php
		$since = (string) self::get( 'ng_facebook_since' );
		self::help(
			'' !== $since ? 'Switched on ' . $since . ' (site time).' : 'Only episodes published after you switch it on are posted.',
			'The post reads like the LinkedIn one, with the same hashtags and sponsor line, and links to the episode’s page. The Page’s posting key is held on the server, not here.'
		);

		self::row( 'Page ID', 'ng_facebook_page_id' );
		?>
		<input type="text" id="ng_facebook_page_id" name="ng_facebook_page_id" class="regular-text" value="<?php echo esc_attr( (string) self::get( 'ng_facebook_page_id' ) ); ?>">
		<?php
		self::help( 'Digits only, as the server’s Facebook connection lists it.', 'This is not the number in the Page’s web address.' );

		self::row( 'Sponsor’s Facebook address', 'ng_facebook_sponsor_url' );
		?>
		<input type="text" id="ng_facebook_sponsor_url" name="ng_facebook_sponsor_url" class="regular-text" value="<?php echo esc_attr( (string) self::get( 'ng_facebook_sponsor_url' ) ); ?>">
		<?php
		self::help( 'Shown as a link under the sponsor line. Leave empty for none.', 'A facebook.com address. Change it when the sponsor changes.' );

		self::table_close();
		self::card_close();
	}

	private static function channel_email( $show ) {
		$on = (bool) self::get( 'ng_kit_enabled', false );
		self::card_open( 'Email', $on ? 'On' : 'Off' );
		self::table_open();

		self::row( 'Send through Kit', 'ng_kit_enabled' );
		?>
		<label><input type="checkbox" id="ng_kit_enabled" name="ng_kit_enabled" value="1" <?php checked( $on ); ?>> Send the daily episode email and the weekly roundup</label>
		<?php
		$since = (string) self::get( 'ng_kit_since' );
		self::help(
			'' !== $since ? 'Switched on ' . $since . ' (site time).' : 'Only episodes published after you switch it on are emailed.',
			'Turn off Kit’s own RSS automation for this show first, or subscribers get two emails. Each episode’s email goes as soon as its web page is live. The Kit key is held on the server, not here.'
		);

		self::row( 'Sender address', 'ng_kit_from_email' );
		?>
		<input type="email" id="ng_kit_from_email" name="ng_kit_from_email" class="regular-text" value="<?php echo esc_attr( self::get( 'ng_kit_from_email' ) ); ?>">
		<?php
		self::help( 'Must be a verified sending address in Kit. Blank uses Kit’s default.' );

		$day = Net_Gain_Kit_Settings::sanitize_day( self::get( 'ng_kit_weekly_day', '' ) );
		self::row( 'Weekly roundup', 'ng_kit_weekly_day' );
		?>
		<select id="ng_kit_weekly_day" name="ng_kit_weekly_day">
			<option value="">No weekly email</option>
			<?php foreach ( Net_Gain_Kit_Settings::DAYS as $day_key => $day_label ) : ?>
				<option value="<?php echo esc_attr( $day_key ); ?>" <?php selected( $day_key, $day ); ?>><?php echo esc_html( $day_label ); ?></option>
			<?php endforeach; ?>
		</select>
		at <input type="time" id="ng_kit_weekly_time" name="ng_kit_weekly_time" value="<?php echo esc_attr( Net_Gain_Kit_Settings::sanitize_time( self::get( 'ng_kit_weekly_time', '08:00' ) ) ); ?>">
		<select id="ng_kit_weekly_timezone" name="ng_kit_weekly_timezone">
			<?php echo Net_Gain_Timezones::select_options( Net_Gain_Timezones::sanitize( self::get( 'ng_kit_weekly_timezone' ) ) ); ?>
		</select>
		<?php
		self::help( 'Lists the episodes since the last one. A week with none sends nothing.' );

		self::row( 'Weekly subject line', 'ng_kit_weekly_subject' );
		?>
		<input type="text" id="ng_kit_weekly_subject" name="ng_kit_weekly_subject" class="regular-text" value="<?php echo esc_attr( self::get( 'ng_kit_weekly_subject' ) ); ?>" placeholder="<?php echo esc_attr( $show ? $show->post_title : '' ); ?>">
		<?php
		self::help( 'Blank uses the show’s name.' );

		self::table_close();

		self::advanced_open();
		foreach ( array( 'daily' => 'Daily email', 'weekly' => 'Weekly email' ) as $which => $label ) {
			self::row( $label, 'ng_kit_' . $which . '_tag_id' );
			?>
			Kit tag ID <input type="number" min="1" id="ng_kit_<?php echo esc_attr( $which ); ?>_tag_id" name="ng_kit_<?php echo esc_attr( $which ); ?>_tag_id" class="small-text ng-num" value="<?php echo esc_attr( self::get( 'ng_kit_' . $which . '_tag_id', '' ) ?: '' ); ?>">
			&nbsp; Layout template ID <input type="number" min="1" id="ng_kit_<?php echo esc_attr( $which ); ?>_template_id" name="ng_kit_<?php echo esc_attr( $which ); ?>_template_id" class="small-text ng-num" value="<?php echo esc_attr( self::get( 'ng_kit_' . $which . '_template_id', '' ) ?: '' ); ?>">
			<?php
			self::help( 'daily' === $which ? 'Who gets it and how it looks. Both numbers are needed for the email to send.' : 'The same two numbers for the weekly list.' );
		}
		$forms = array(
			'signup'  => 'Signup form: home and episode pages',
			'news'    => 'Signup form: show home and subscribe pages',
			'profile' => 'Form on the welcome page',
		);
		foreach ( $forms as $which => $label ) {
			self::row( $label, 'ng_site_form_' . $which . '_id' );
			?>
			Number <?php self::site_input( 'form_' . $which . '_id', 'text', 'ng-num' ); ?>
			&nbsp; Code <?php self::site_input( 'form_' . $which . '_uid', 'text', 'ng-num' ); ?>
			<?php
			self::help( 'signup' === $which ? 'Kit’s form number and its data-uid code, both from the form’s embed code.' : '' );
		}
		self::advanced_close();

		self::card_close();
	}

	private static function panel_graphics( $show_id, $show ) {
		self::table_open();

		$mode = self::get( 'ng_image_mode', 'ai' );
		self::row( 'Picture source', 'ng_image_mode' );
		?>
		<select id="ng_image_mode" name="ng_image_mode">
			<option value="photos" <?php selected( 'photos', $mode ); ?>>Real photos from the Photos library</option>
			<option value="ai" <?php selected( 'ai', $mode ); ?>>AI-generated artwork</option>
			<option value="cards" <?php selected( 'cards', $mode ); ?>>Designed cards with no imagery</option>
		</select>
		<?php
		self::help( 'If a picture cannot be made, a plain one in the show’s frame is used and you are emailed.' );

		self::row( 'Photo rest period (days)', 'ng_photo_cooldown_days', 'photos' );
		?>
		<input type="number" min="1" max="730" id="ng_photo_cooldown_days" name="ng_photo_cooldown_days" class="small-text" value="<?php echo esc_attr( (int) self::get( 'ng_photo_cooldown_days', 90 ) ?: 90 ); ?>">
		<?php
		self::help( 'How long a photo waits before it can be used again.' );

		$caption = self::get( 'ng_photo_caption', 'none' );
		self::row( 'Caption on the picture', 'ng_photo_caption', 'photos' );
		?>
		<select id="ng_photo_caption" name="ng_photo_caption">
			<option value="none" <?php selected( 'none', $caption ); ?>>No caption</option>
			<option value="topic" <?php selected( 'topic', $caption ); ?>>The lead story’s topic and the date</option>
			<option value="date" <?php selected( 'date', $caption ); ?>>The date only</option>
		</select>
		<?php

		$style = self::get( 'ng_image_style', 'none' );
		self::row( 'Colour treatment', 'ng_image_style', 'photos ai' );
		?>
		<select id="ng_image_style" name="ng_image_style">
			<option value="none" <?php selected( 'none', $style ); ?>>None</option>
			<option value="duotone" <?php selected( 'duotone', $style ); ?>>Duotone</option>
		</select>
		<?php

		self::row( 'Show colours' );
		foreach ( array( 'ng_duotone_shadow_color' => array( 'Dark', '#000000' ), 'ng_duotone_highlight_color' => array( 'Light', '#ffffff' ) ) as $key => $field ) {
			list( $label, $default ) = $field;
			?>
			<label for="<?php echo esc_attr( $key ); ?>"><?php echo esc_html( $label ); ?></label>
			<input type="color" class="ng-duotone-picker" value="<?php echo esc_attr( self::get( $key, $default ) ); ?>">
			<input type="text" id="<?php echo esc_attr( $key ); ?>" name="<?php echo esc_attr( $key ); ?>" class="ng-duotone-hex" style="width:90px" value="<?php echo esc_attr( self::get( $key, $default ) ); ?>" placeholder="<?php echo esc_attr( $default ); ?>">
			&nbsp;&nbsp;
			<?php
		}
		self::help( 'Used by the duotone, and for the plain picture.' );

		self::row( 'Frames' );
		echo '<div class="ng-frames">';
		foreach ( array( 'ng_frame_square_id' => 'Podcast art (square, 3000×3000)', 'ng_frame_16x9_id' => 'YouTube (16:9)', 'ng_frame_1200x630_id' => 'Website (1200×630)' ) as $key => $label ) {
			echo '<div><p><strong>' . esc_html( $label ) . '</strong></p>';
			self::picker( $key, (int) self::get( $key, 0 ), 'Select a frame' );
			echo '</div>';
		}
		echo '</div>';
		self::help( 'PNG files with a transparent window where the picture shows.' );

		self::table_close();
	}

	/* ------------------------------------------------------------------------------------------- building blocks */

	private static function get( $key, $default = '' ) {
		return isset( self::$meta[ $key ] ) && '' !== self::$meta[ $key ] ? self::$meta[ $key ] : $default;
	}

	private static function table_open() {
		echo '<table class="form-table" role="presentation">';
	}

	/** Closes the last row too. */
	private static function table_close() {
		echo '</td></tr></table>';
		self::$row_open = false;
	}

	/** @var bool Whether a row is waiting to be closed. */
	private static $row_open = false;

	/** Starts a row; what follows goes in its right-hand cell. $modes limits it to those picture sources. */
	private static function row( $label, $for = '', $modes = '' ) {
		if ( self::$row_open ) {
			echo '</td></tr>';
		}
		self::$row_open = true;
		echo '' !== $modes ? '<tr data-ng-mode="' . esc_attr( $modes ) . '">' : '<tr>';
		echo '<th scope="row">' . ( '' !== $for ? '<label for="' . esc_attr( $for ) . '">' . esc_html( $label ) . '</label>' : esc_html( $label ) ) . '</th><td>';
	}

	/** One line under a field, with any longer explanation folded away. */
	private static function help( $short, $more = '' ) {
		if ( '' === $short ) {
			return;
		}
		echo '<p class="description">' . esc_html( $short ) . '</p>';
		if ( '' !== $more ) {
			echo '<details class="ng-more"><summary>More</summary><p class="description">' . esc_html( $more ) . '</p></details>';
		}
	}

	private static function advanced_open() {
		echo '<details class="ng-advanced"><summary>Advanced</summary>';
		self::table_open();
	}

	private static function advanced_close() {
		self::table_close();
		echo '</details>';
	}

	private static function card_open( $title, $status ) {
		echo '<details class="ng-channel"><summary><span class="ng-channel-name">' . esc_html( $title ) . '</span><span class="ng-channel-status">' . esc_html( $status ) . '</span></summary><div class="ng-channel-body">';
	}

	private static function card_close() {
		echo '</div></details>';
	}

	/** A field held by Net_Gain_Show_Site. */
	private static function site_input( $key, $type = 'text', $class = 'regular-text' ) {
		printf(
			'<input type="%s" id="ng_site_%s" name="ng_site[%s]" class="%s" value="%s">',
			'url' === $type ? 'url' : 'text',
			esc_attr( $key ),
			esc_attr( $key ),
			esc_attr( 'url' === $type ? 'large-text' : $class ),
			esc_attr( (string) self::get( Net_Gain_Show_Site::PREFIX . $key ) )
		);
	}

	private static function picker( $name, $attachment_id, $title ) {
		?>
		<div class="ng-frame-picker">
			<div class="ng-frame-preview"><?php echo $attachment_id ? wp_get_attachment_image( $attachment_id, array( 100, 100 ) ) : ''; ?></div>
			<input type="hidden" class="ng-frame-input" name="<?php echo esc_attr( $name ); ?>" value="<?php echo esc_attr( (int) $attachment_id ); ?>">
			<button type="button" class="button ng-frame-select" data-title="<?php echo esc_attr( $title ); ?>">Select image</button>
		</div>
		<?php
	}

	private static function render_notices() {
		if ( isset( $_GET['ng_notice'] ) ) {
			$messages = array(
				'saved'                  => 'Show saved.',
				'youtube_connected'      => 'YouTube channel connected.',
				'youtube_disconnected'   => 'YouTube channel disconnected.',
				'youtube_wrong_channel'  => 'That Google sign-in is a different YouTube channel from the one this show publishes to, so nothing was changed. Connect again and pick the show’s own channel in Google’s account picker (a brand channel appears as its own entry, not under your personal name). To move the show to another channel on purpose, ask the developer to unlock it.',
				'youtube_connect_failed' => 'Could not connect the YouTube channel — Google rejected or did not complete the connection. Try again; if it keeps failing, this needs a human operator to check the GCP OAuth client configuration.',
			);
			$notice = sanitize_key( wp_unslash( $_GET['ng_notice'] ) );
			if ( isset( $messages[ $notice ] ) ) {
				$css_class = false !== strpos( $notice, 'failed' ) || 'youtube_wrong_channel' === $notice ? 'notice-error' : 'notice-success';
				printf( '<div class="notice %s is-dismissible"><p>%s</p></div>', esc_attr( $css_class ), esc_html( $messages[ $notice ] ) );
			}
		}
	}

	private static function get_verticals() {
		return get_posts(
			array(
				'post_type'      => Net_Gain_CPT_Vertical::POST_TYPE,
				'posts_per_page' => -1,
				'orderby'        => 'title',
				'order'          => 'ASC',
			)
		);
	}

}
