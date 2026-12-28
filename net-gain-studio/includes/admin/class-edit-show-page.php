<?php
/**
 * Add/Edit Show — implements every field in Spec Section 11. Renders three
 * independent connection surfaces below the main show-details form: a
 * standalone Captivate "Connect" form (Section 6.1's own explicit connection
 * action), and a YouTube Connect/Disconnect control (Section 6.3) that's a
 * pair of plain nonce-protected links to admin-post.php rather than a form -
 * each just starts or tears down an OAuth flow, with no extra fields to
 * submit.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Edit_Show_Page {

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

		$meta = array();
		if ( ! $is_new ) {
			foreach ( Net_Gain_CPT_Show::meta_keys() as $key ) {
				$meta[ $key ] = get_post_meta( $show_id, $key, true );
			}
		}
		$get = function ( $key, $default = '' ) use ( $meta ) {
			return isset( $meta[ $key ] ) && '' !== $meta[ $key ] ? $meta[ $key ] : $default;
		};

		$primary_talent_id = $is_new ? 0 : Net_Gain_Talent_Assignments::get_effective_talent( $show_id, current_time( 'Y-m-d' ) );

		self::render_notices();
		?>
		<div class="wrap ng-edit-show">
			<h1><?php echo $is_new ? 'Add New Show' : 'Edit Show: ' . esc_html( $show->post_title ); ?></h1>

			<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>">
				<?php wp_nonce_field( 'ng_save_show', 'ng_save_show_nonce' ); ?>
				<input type="hidden" name="action" value="ng_save_show">
				<input type="hidden" name="show_id" value="<?php echo esc_attr( $show_id ); ?>">

				<table class="form-table" role="presentation">

					<tr>
						<th><label for="ng_title">Show name</label></th>
						<td>
							<input type="text" id="ng_title" name="ng_title" class="regular-text" required
								value="<?php echo esc_attr( $show ? $show->post_title : '' ); ?>">
							<p class="description">The show's public name, e.g. "Net Gain Edtech". Displayed on the website, in Captivate, and on YouTube.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_vertical_id">Vertical template</label></th>
						<td>
							<?php if ( $is_new ) : ?>
								<select id="ng_vertical_id" name="ng_vertical_id">
									<option value="0">— None (start with blank guidelines) —</option>
									<?php foreach ( self::get_verticals() as $vertical ) : ?>
										<option value="<?php echo esc_attr( $vertical->ID ); ?>"><?php echo esc_html( $vertical->post_title ); ?></option>
									<?php endforeach; ?>
								</select>
								<p class="description">
									Seeds this show's starting editorial guidelines from the chosen template. This choice is <strong>permanent</strong> once saved — guidelines become a normal, independently-editable page from then on.
									<a href="<?php echo esc_url( admin_url( 'post-new.php?post_type=' . Net_Gain_CPT_Vertical::POST_TYPE ) ); ?>" target="_blank" rel="noopener">+ Add New Vertical</a>
								</p>
							<?php else : ?>
								<select disabled>
									<option><?php echo esc_html( $get( 'ng_vertical_id' ) ? get_the_title( $get( 'ng_vertical_id' ) ) : '— None —' ); ?></option>
								</select>
								<input type="hidden" name="ng_vertical_id" value="<?php echo esc_attr( $get( 'ng_vertical_id', 0 ) ); ?>">
								<p class="description">Set at creation; edit the guidelines directly below.</p>
							<?php endif; ?>
						</td>
					</tr>

					<tr>
						<th><label for="ng_slug">Website subdirectory slug</label></th>
						<td>
							<input type="text" id="ng_slug" name="ng_slug" class="regular-text"
								value="<?php echo esc_attr( $show ? $show->post_name : '' ); ?>">
							<p class="description">Appears in the show's URL as <code>netgain.news/shows/<strong>your-slug</strong>/</code>. Lowercase letters, numbers, and hyphens only.</p>
						</td>
					</tr>

					<tr>
						<th>Recording days</th>
						<td>
							<?php
							$days       = array( 'mon' => 'Mon', 'tue' => 'Tue', 'wed' => 'Wed', 'thu' => 'Thu', 'fri' => 'Fri', 'sat' => 'Sat', 'sun' => 'Sun' );
							$rec_days   = $is_new ? array() : (array) $get( 'ng_recording_days', array() );
							foreach ( $days as $key => $label ) :
								?>
								<label style="margin-right:12px;">
									<input type="checkbox" name="ng_recording_days[]" value="<?php echo esc_attr( $key ); ?>" <?php checked( in_array( $key, $rec_days, true ) ); ?>>
									<?php echo esc_html( $label ); ?>
								</label>
							<?php endforeach; ?>
							<p class="description">Days this show's talent records a new episode.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_target_time">Script generation time</label></th>
						<td>
							<?php $script_zone = $is_new ? '' : Net_Gain_Timezones::stored_script_zone( $show_id ); ?>
							<input type="time" id="ng_target_time" name="ng_target_time" value="<?php echo esc_attr( $get( 'ng_target_time' ) ); ?>">
							<select id="ng_script_timezone" name="ng_script_timezone" data-site-zone="<?php echo esc_attr( Net_Gain_Timezones::site() ); ?>">
								<?php echo Net_Gain_Timezones::select_options( $script_zone ); ?>
							</select>
							<span id="ng_script_tz_now" class="description">Now <?php echo esc_html( Net_Gain_Timezones::now_label( '' !== $script_zone ? $script_zone : Net_Gain_Timezones::site() ) ); ?>.</span>
							<p class="description">The earliest time the tick loop will request today's script, read in the time zone chosen here — not a deadline it must be ready by. Actual script availability could be as much as 10 minutes after this time, once the next tick loop pass picks it up.</p>
							<p class="description">Choose the zone the time is anchored to, not where the talent is: a US-markets show generates after the Eastern close, so pick America/New_York and enter the Eastern time. The zone itself is stored, so the shift between daylight and standard time is followed automatically and the time stays fixed in that zone (its equivalent elsewhere moves by an hour twice a year). Recording days and each episode's date are read in this zone too.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_index_snapshot_time">Market snapshot time</label></th>
						<td>
							<?php
							$snapshot_time = Net_Gain_Index_Schedule::sanitize_time( $is_new ? '' : $get( 'ng_index_snapshot_time' ) );
							$snapshot_zone = Net_Gain_Index_Schedule::sanitize_zone( $is_new ? '' : $get( 'ng_index_snapshot_timezone' ) );
							?>
							<input type="time" id="ng_index_snapshot_time" name="ng_index_snapshot_time" value="<?php echo esc_attr( $snapshot_time ); ?>" required>
							<select id="ng_index_snapshot_timezone" name="ng_index_snapshot_timezone">
								<?php echo Net_Gain_Timezones::select_options( $snapshot_zone ); ?>
							</select>
							<p class="description">When the market snapshot is taken, each weekday, for a show with an index sheet connected. Markets trade almost around the clock, so this is simply the moment you choose to record the figures. Scripts and the index page say the figures are "as of" this time.</p>
							<p class="description">Set it a few minutes before the script generation time: a script only includes the index if that day's snapshot has already been taken. Sheet prices from Google Finance can lag by up to 20 minutes.</p>
							<?php
							$script_time = $is_new ? '' : (string) $get( 'ng_target_time' );
							if ( $get( 'ng_index_sheet_url' ) && '' !== $script_time ) :
								$taken   = new DateTime( 'today ' . $snapshot_time, new DateTimeZone( $snapshot_zone ) );
								$written = new DateTime( 'today ' . $script_time, new DateTimeZone( Net_Gain_Timezones::script_zone( $show_id ) ) );
								if ( $taken >= $written ) :
									?>
									<p class="description" style="color:#b32d2e"><strong>The snapshot is not taken before the script is generated, so scripts will leave the index out.</strong></p>
								<?php endif; ?>
							<?php endif; ?>
						</td>
					</tr>

					<tr>
						<th>Publish mode</th>
						<td>
							<?php $publish_mode = $get( 'ng_publish_mode', 'immediate' ); ?>
							<label style="display:block;">
								<input type="radio" name="ng_publish_mode" value="immediate" class="ng-publish-mode" <?php checked( 'immediate', $publish_mode ); ?>>
								Immediately once finalized
							</label>
							<label style="display:block;">
								<input type="radio" name="ng_publish_mode" value="scheduled" class="ng-publish-mode" <?php checked( 'scheduled', $publish_mode ); ?>>
								At a scheduled time
							</label>
							<p class="description">Independent of the script generation time zone above — a show can generate its script in one timezone and publish in another.</p>
						</td>
					</tr>

					<tr class="ng-publish-schedule-row" <?php echo 'scheduled' === $publish_mode ? '' : 'style="display:none;"'; ?>>
						<th><label for="ng_publish_time">Publish time</label></th>
						<td>
							<input type="time" id="ng_publish_time" name="ng_publish_time" value="<?php echo esc_attr( $get( 'ng_publish_time' ) ); ?>">
							<select id="ng_publish_timezone" name="ng_publish_timezone">
								<?php echo Net_Gain_Timezones::select_options( Net_Gain_Timezones::sanitize( $get( 'ng_publish_timezone' ) ) ); ?>
							</select>
							<p class="description">Used only when publish mode is "At a scheduled time". Leave the zone on the WordPress site timezone to follow Settings &rsaquo; General.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_lookback_days">Recent-script lookback window (days)</label></th>
						<td>
							<input type="number" id="ng_lookback_days" name="ng_lookback_days" min="1" max="365"
								value="<?php echo esc_attr( $get( 'ng_lookback_days', 30 ) ); ?>">
							<p class="description">How many days of this show's own past <em>reviewed, final</em> scripts are included as context to avoid repeating stories.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_primary_talent">Primary talent</label></th>
						<td>
							<?php
							// Administrators are included alongside the ng_talent role - a studio's
							// own proprietor is often also its host, and WordPress's built-in user
							// screen only lets an account hold one role at a time, so requiring a
							// second "Net Gain Talent" role just to appear here would be a needless
							// hurdle for that common case.
							$talent_users = get_users( array( 'role__in' => array( Net_Gain_Roles::TALENT_ROLE, 'administrator' ) ) );
							?>
							<?php if ( empty( $talent_users ) ) : ?>
								<p class="description">No eligible users yet. Create one first: <a href="<?php echo esc_url( admin_url( 'user-new.php' ) ); ?>" target="_blank" rel="noopener">Users → Add New</a>, then set their role to "Net Gain Talent" (or "Administrator").</p>
							<?php else : ?>
								<select id="ng_primary_talent" name="ng_primary_talent">
									<option value="0">— None —</option>
									<?php foreach ( $talent_users as $user ) : ?>
										<option value="<?php echo esc_attr( $user->ID ); ?>" <?php selected( (int) $primary_talent_id, $user->ID ); ?>>
											<?php echo esc_html( $user->display_name ); ?>
										</option>
									<?php endforeach; ?>
								</select>
								<p class="description">The recording talent / website post author / EEAT profile for new episodes. Reassigning this only affects future episodes, never past ones.</p>
							<?php endif; ?>
						</td>
					</tr>

					<tr>
						<th><label for="ng_guidelines_content">Editorial guidelines</label></th>
						<td>
							<?php if ( $is_new ) : ?>
								<p class="description">Created automatically from the selected Vertical template as soon as you save this show.</p>
							<?php elseif ( $get( 'ng_guidelines_page_id' ) ) : ?>
								<?php
								wp_editor(
									get_post_field( 'post_content', $get( 'ng_guidelines_page_id' ) ),
									'ng_guidelines_content',
									array(
										'textarea_name' => 'ng_guidelines_content',
										'textarea_rows' => 25,
										'media_buttons' => false,
										'teeny'         => false,
										'quicktags'     => true,
									)
								);
								?>
								<p class="description">Edit directly here — headings, bold, and lists work via the toolbar above. Saved when you save the show below.</p>
							<?php else : ?>
								<p class="description">No guidelines page found. This shouldn't normally happen — check <code>ng_guidelines_page_id</code> for this show.</p>
							<?php endif; ?>
						</td>
					</tr>

					<tr>
						<th>Branding frames</th>
						<td>
							<?php
							$frames = array(
								'ng_frame_square_id'   => 'Podcast art frame (square, 3000×3000)',
								'ng_frame_16x9_id'     => 'YouTube art frame (16:9)',
								'ng_frame_1200x630_id' => 'Website art frame (1200×630)',
							);
							foreach ( $frames as $meta_key => $label ) :
								$attachment_id = (int) $get( $meta_key, 0 );
								?>
								<div class="ng-frame-picker" style="margin-bottom:16px;">
									<p><strong><?php echo esc_html( $label ); ?></strong></p>
									<div class="ng-frame-preview" style="margin-bottom:6px;">
										<?php if ( $attachment_id ) : ?>
											<?php echo wp_get_attachment_image( $attachment_id, array( 100, 100 ) ); ?>
										<?php endif; ?>
									</div>
									<input type="hidden" class="ng-frame-input" name="<?php echo esc_attr( $meta_key ); ?>" value="<?php echo esc_attr( $attachment_id ); ?>">
									<button type="button" class="button ng-frame-select">Select Image</button>
									<p class="description">PNG with transparency required — this is the compositing cutout each episode's AI-generated art is placed into.</p>
								</div>
							<?php endforeach; ?>
						</td>
					</tr>

					<tr>
						<th>Default fallback images</th>
						<td>
							<?php
							$fallbacks = array(
								'ng_fallback_square_id'   => 'Podcast art fallback (square, 3000×3000, JPEG)',
								'ng_fallback_16x9_id'     => 'YouTube art fallback (1280×720, JPEG)',
								'ng_fallback_1200x630_id' => 'Website art fallback (1200×630, WebP)',
							);
							foreach ( $fallbacks as $meta_key => $label ) :
								$attachment_id = (int) $get( $meta_key, 0 );
								?>
								<div class="ng-frame-picker" style="margin-bottom:16px;">
									<p><strong><?php echo esc_html( $label ); ?></strong></p>
									<div class="ng-frame-preview" style="margin-bottom:6px;">
										<?php if ( $attachment_id ) : ?>
											<?php echo wp_get_attachment_image( $attachment_id, array( 100, 100 ) ); ?>
										<?php endif; ?>
									</div>
									<input type="hidden" class="ng-frame-input" name="<?php echo esc_attr( $meta_key ); ?>" value="<?php echo esc_attr( $attachment_id ); ?>">
									<button type="button" class="button ng-frame-select">Select Image</button>
									<p class="description">A pre-rendered, finished image at this exact spec — used automatically if AI image generation fails for this show. Upload the actual finished JPEG/WebP here, not a frame template.</p>
								</div>
							<?php endforeach; ?>
						</td>
					</tr>

					<tr>
						<th>Publisher logo (Net Gain News)</th>
						<td>
							<?php $logo_id = (int) $get( 'ng_publisher_logo_id', 0 ); ?>
							<div class="ng-frame-picker" style="margin-bottom:16px;">
								<div class="ng-frame-preview" style="margin-bottom:6px;">
									<?php if ( $logo_id ) : ?>
										<?php echo wp_get_attachment_image( $logo_id, array( 200, 60 ) ); ?>
									<?php endif; ?>
								</div>
								<input type="hidden" class="ng-frame-input" name="ng_publisher_logo_id" value="<?php echo esc_attr( $logo_id ); ?>">
								<button type="button" class="button ng-frame-select">Select Image</button>
								<p class="description">The logo of the publisher named in the news structured data search engines read from each episode page. The publisher is the site (Net Gain News), not this show, so use the Net Gain News logo: a rectangle no taller than 60 px and no wider than 600 px, on a solid background (it appears on white pages). It is only used when the organization has no logo set in AIOSEO's Search Appearance settings.</p>
							</div>
						</td>
					</tr>

					<tr>
						<th>Graphics source</th>
						<td>
							<?php $image_mode = $get( 'ng_image_mode', 'ai' ); ?>
							<select id="ng_image_mode" name="ng_image_mode">
								<option value="ai" <?php selected( 'ai', $image_mode ); ?>>AI-generated artwork (default)</option>
								<option value="cards" <?php selected( 'cards', $image_mode ); ?>>Code-built cards (no AI imagery)</option>
								<option value="photos" <?php selected( 'photos', $image_mode ); ?>>Real photos (from the Photos library)</option>
							</select>
							<p class="description">Code-built cards are drawn from the episode's own facts (headline, topic words, date, the index) in nine templates served round-robin. "Real photos" uses your uploaded photographs (see Net Gain Studio &gt; Photos): each is cropped differently over time, given the duotone below, and framed by the frames above. The image style below applies to real photos and AI-generated artwork.</p>
							<p>
								<label for="ng_photo_cooldown_days"><strong>Photo rest period (days)</strong></label>
								<input type="number" min="1" max="730" id="ng_photo_cooldown_days" name="ng_photo_cooldown_days" style="width:80px"
									value="<?php echo esc_attr( (int) $get( 'ng_photo_cooldown_days', 90 ) ?: 90 ); ?>">
								&nbsp;&nbsp;
								<label for="ng_photo_caption"><strong>Caption on photo graphics</strong></label>
								<?php $photo_caption = $get( 'ng_photo_caption', 'none' ); ?>
								<select id="ng_photo_caption" name="ng_photo_caption">
									<option value="topic" <?php selected( 'topic', $photo_caption ); ?>>Story 1's topic word and the date</option>
									<option value="date" <?php selected( 'date', $photo_caption ); ?>>The date only</option>
									<option value="none" <?php selected( 'none', $photo_caption ); ?>>No caption</option>
								</select>
							</p>
						</td>
					</tr>

					<tr>
						<th>Image style</th>
						<td>
							<details<?php echo 'duotone' === $get( 'ng_image_style', 'none' ) ? ' open' : ''; ?>>
								<summary style="cursor:pointer;">Image style (optional — default: none)</summary>
								<div style="margin-top:12px;">
									<p>
										<label for="ng_image_style"><strong>Style treatment</strong></label><br>
										<?php $image_style = $get( 'ng_image_style', 'none' ); ?>
										<select id="ng_image_style" name="ng_image_style">
											<option value="none" <?php selected( 'none', $image_style ); ?>>None</option>
											<option value="duotone" <?php selected( 'duotone', $image_style ); ?>>Duotone</option>
										</select>
									</p>
									<?php
									$duotone_colors = array(
										'ng_duotone_shadow_color'    => array( 'Shadow colour', '#000000' ),
										'ng_duotone_highlight_color' => array( 'Highlight colour', '#ffffff' ),
									);
									?>
									<p>
										<?php foreach ( $duotone_colors as $meta_key => $field ) : ?>
											<?php list( $label, $default ) = $field; ?>
											<label for="<?php echo esc_attr( $meta_key ); ?>"><strong><?php echo esc_html( $label ); ?></strong></label>
											<input type="color" class="ng-duotone-picker" value="<?php echo esc_attr( $get( $meta_key, $default ) ); ?>">
											<input type="text" id="<?php echo esc_attr( $meta_key ); ?>" name="<?php echo esc_attr( $meta_key ); ?>" class="ng-duotone-hex" style="width:90px;"
												value="<?php echo esc_attr( $get( $meta_key, $default ) ); ?>" placeholder="<?php echo esc_attr( $default ); ?>">
											&nbsp;&nbsp;
										<?php endforeach; ?>
									</p>
									<p class="description">Type a hex value directly, or use the swatch next to it as a visual picker — not every browser's built-in colour picker shows a hex field on its own.</p>
									<p class="description">Applied to the AI-generated base image before frame compositing: greyscale, then a shadow-colour multiply blend and a highlight-colour screen blend (fixed contrast/brightness/opacity values — only the two colours vary per show). Only used when "Duotone" is selected above.</p>
								</div>
							</details>
						</td>
					</tr>

					<tr>
						<th><label for="ng_status">Show status</label></th>
						<td>
							<?php $status = $get( 'ng_status', 'active' ); ?>
							<select id="ng_status" name="ng_status">
								<option value="active" <?php selected( 'active', $status ); ?>>Active</option>
								<option value="paused" <?php selected( 'paused', $status ); ?>>Paused</option>
								<option value="concluded" <?php selected( 'concluded', $status ); ?>>Concluded</option>
							</select>
							<p class="description">
								<strong>Paused</strong>: automation stops entirely, resumable instantly. <strong>Concluded</strong>: stops new episode production only — published content is never removed or hidden.
							</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_is_test">Test show</label></th>
						<td>
							<label>
								<input type="checkbox" id="ng_is_test" name="ng_is_test" value="1" <?php checked( (bool) $get( 'ng_is_test', false ) ); ?>>
								This is a test show
							</label>
							<p class="description">Keeps this show collapsed out of the way on the operations dashboard by default (Spec Section 13) — use this for a dedicated test show, never for a real underwriter's show, however small.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_youtube_description_boilerplate">YouTube description footer</label></th>
						<td>
							<textarea id="ng_youtube_description_boilerplate" name="ng_youtube_description_boilerplate" rows="4" class="large-text"><?php echo esc_textarea( $get( 'ng_youtube_description_boilerplate' ) ); ?></textarea>
							<p class="description">Appended verbatim to the end of every generated YouTube description — a follow/subscribe or visit-the-website footer. Plain text only (YouTube descriptions don't render HTML). Edited here, never written by the AI, so it stays exactly as typed across every episode. Leave blank to append nothing.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_youtube_hashtags">YouTube hashtags</label></th>
						<td>
							<input type="text" id="ng_youtube_hashtags" name="ng_youtube_hashtags" class="regular-text" value="<?php echo esc_attr( implode( ' ', Net_Gain_LinkedIn_Settings::sanitize_hashtags( (string) $get( 'ng_youtube_hashtags', '' ) ) ) ); ?>" placeholder="EdTechNews K12 NetGainEdtech">
							<p class="description">Placed at the very end of every YouTube description, in this order. YouTube shows only the first three above the video title, so put the ones you most want seen first. Letters and numbers only, separated by spaces, no # (it is added for you), and K12 not K-12. Topic hashtags for each episode are added after these, six in all at most. Leave blank for none.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_retired_tickers">Ticker symbols not to write</label></th>
						<td>
							<textarea id="ng_retired_tickers" name="ng_retired_tickers" rows="4" class="regular-text code" placeholder="PWSC PowerSchool"><?php echo esc_textarea( $get( 'ng_retired_tickers' ) ); ?></textarea>
							<p class="description">Symbols that are not trading at present, for example after a company is taken private. One per line: the symbol, a space, the company name. New scripts, show notes and descriptions leave these symbols out. If a company lists again under the same symbol, delete its line; a new symbol is never blocked. Published pages and posts are not changed.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_captivate_notes_footer">Captivate show notes footer</label></th>
						<td>
							<textarea id="ng_captivate_notes_footer" name="ng_captivate_notes_footer" rows="3" class="large-text code"><?php echo esc_textarea( $get( 'ng_captivate_notes_footer' ) ); ?></textarea>
							<p class="description">HTML appended on its own line to the bottom of every Captivate episode's show notes when the episode is published (for example the sponsor line, with a link). Allowed: p, a, strong, em, br. Not shown on the website, whose show notes come from the generated notes. Leave blank to append nothing.</p>
						</td>
					</tr>

					<tr>
						<th>Email through Kit</th>
						<td>
							<label>
								<input type="checkbox" id="ng_kit_enabled" name="ng_kit_enabled" value="1" <?php checked( (bool) $get( 'ng_kit_enabled', false ) ); ?>>
								Send this show's daily episode email and weekly roundup through Kit
							</label>
							<p class="description">
								When on, the background job creates and sends each episode's email through Kit's API as soon as its website page is live (it never waits for YouTube, whatever YouTube is doing), and sends the weekly roundup on the day and time below. <strong>Turn off Kit's own RSS automation for this show first</strong> (Kit &rarr; Automations &rarr; RSS), or subscribers get two emails. Switching this on only affects episodes published from that moment: nothing already published is emailed. The Kit API key is a secret kept on the server, not here.
								<?php $kit_since = (string) $get( 'ng_kit_since', '' ); ?>
								<?php if ( $kit_since ) : ?>
									<br>Switched on at <?php echo esc_html( $kit_since ); ?> (site time).
								<?php endif; ?>
							</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_kit_from_email">Email sender address</label></th>
						<td>
							<input type="email" id="ng_kit_from_email" name="ng_kit_from_email" class="regular-text" value="<?php echo esc_attr( $get( 'ng_kit_from_email' ) ); ?>">
							<p class="description">The "from" address on both emails, for example news@netgain.news. It must already be a verified sending address in Kit. Leave blank to use the Kit account's default sender.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_kit_daily_tag_id">Daily email: audience and layout</label></th>
						<td>
							Kit tag ID <input type="number" min="1" id="ng_kit_daily_tag_id" name="ng_kit_daily_tag_id" class="small-text" value="<?php echo esc_attr( $get( 'ng_kit_daily_tag_id', '' ) ?: '' ); ?>">
							&nbsp;&nbsp;Kit layout template ID <input type="number" min="1" id="ng_kit_daily_template_id" name="ng_kit_daily_template_id" class="small-text" value="<?php echo esc_attr( $get( 'ng_kit_daily_template_id', '' ) ?: '' ); ?>">
							<p class="description">The daily email goes to subscribers carrying this tag (the tag that this show's daily signup form applies in Kit), using this HTML layout template. Both are the numbers Kit uses internally; the template ID is the number in the template's address in Kit's Email templates screen. Both are required for the daily email to send.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_kit_weekly_day">Weekly roundup</label></th>
						<td>
							<?php $weekly_day = Net_Gain_Kit_Settings::sanitize_day( $get( 'ng_kit_weekly_day', '' ) ); ?>
							<select id="ng_kit_weekly_day" name="ng_kit_weekly_day">
								<option value="">No weekly email</option>
								<?php foreach ( Net_Gain_Kit_Settings::DAYS as $day_key => $day_label ) : ?>
									<option value="<?php echo esc_attr( $day_key ); ?>" <?php selected( $day_key, $weekly_day ); ?>><?php echo esc_html( $day_label ); ?></option>
								<?php endforeach; ?>
							</select>
							at <input type="time" id="ng_kit_weekly_time" name="ng_kit_weekly_time" value="<?php echo esc_attr( Net_Gain_Kit_Settings::sanitize_time( $get( 'ng_kit_weekly_time', '08:00' ) ) ); ?>">
							in
							<select id="ng_kit_weekly_timezone" name="ng_kit_weekly_timezone">
								<?php echo Net_Gain_Timezones::select_options( Net_Gain_Timezones::sanitize( $get( 'ng_kit_weekly_timezone' ) ) ); ?>
							</select>
							<br><br>
							Subject line <input type="text" id="ng_kit_weekly_subject" name="ng_kit_weekly_subject" class="regular-text" value="<?php echo esc_attr( $get( 'ng_kit_weekly_subject' ) ); ?>" placeholder="<?php echo esc_attr( $show ? $show->post_title : '' ); ?>">
							<br><br>
							Kit tag ID <input type="number" min="1" id="ng_kit_weekly_tag_id" name="ng_kit_weekly_tag_id" class="small-text" value="<?php echo esc_attr( $get( 'ng_kit_weekly_tag_id', '' ) ?: '' ); ?>">
							&nbsp;&nbsp;Kit layout template ID <input type="number" min="1" id="ng_kit_weekly_template_id" name="ng_kit_weekly_template_id" class="small-text" value="<?php echo esc_attr( $get( 'ng_kit_weekly_template_id', '' ) ?: '' ); ?>">
							<p class="description">One email on this day, at this time (in this zone, so it follows daylight saving by itself), listing every episode published since the previous one, newest first, with the same cards as the old weekly digest. A week with no new episode sends nothing. The subject line is what subscribers see in their inbox; leave it blank to use the show's name. The weekly email goes to subscribers carrying the weekly tag, using the weekly layout. Choose "No weekly email" to turn it off.</p>
						</td>
					</tr>

					<tr>
						<th>Post to LinkedIn</th>
						<td>
							<label>
								<input type="checkbox" id="ng_linkedin_enabled" name="ng_linkedin_enabled" value="1" <?php checked( (bool) $get( 'ng_linkedin_enabled', false ) ); ?>>
								Post each episode to this show's LinkedIn page
							</label>
							<p class="description">
								When on, the background job posts each episode's show notes (without the story links) to the LinkedIn page below, opened with "Today in edtech:" and closed with a link to the episode's page on the website, as soon as that page is live. It never waits for YouTube or the email. Switching this on only affects episodes published from that moment: nothing already published is posted. The LinkedIn sign-in is a secret kept on the server, not here.
								<?php $li_since = (string) $get( 'ng_linkedin_since', '' ); ?>
								<?php if ( $li_since ) : ?>
									<br>Switched on at <?php echo esc_html( $li_since ); ?> (site time).
								<?php endif; ?>
							</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_linkedin_page_id">LinkedIn page</label></th>
						<td>
							<?php $li_page = (int) $get( 'ng_linkedin_page_id', 0 ); ?>
							<input type="text" id="ng_linkedin_page_id" name="ng_linkedin_page_id" class="regular-text" value="<?php echo esc_attr( $li_page ? (string) $li_page : '' ); ?>" placeholder="Type the page number only">
							<p class="description">Enter only the page's number (digits only), not the full web address. It is the number in the page's LinkedIn address, right after <code>/showcase/</code> or <code>/company/</code>. The person who signs the server in to LinkedIn must be an administrator of this page. <strong><?php echo $li_page ? 'Saved as page number ' . esc_html( (string) $li_page ) . '.' : 'No page number is saved yet.'; ?></strong></p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_linkedin_hashtags">LinkedIn hashtags</label></th>
						<td>
							<input type="text" id="ng_linkedin_hashtags" name="ng_linkedin_hashtags" class="regular-text" value="<?php echo esc_attr( implode( ' ', Net_Gain_LinkedIn_Settings::sanitize_hashtags( (string) $get( 'ng_linkedin_hashtags', '' ) ) ) ); ?>" placeholder="education edtech K12">
							<p class="description">The show's own hashtags, separated by spaces, put at the end of every post (the # is added for you). Letters and digits only, so write K12, not K-12. After these the job adds a hashtag or two for the episode's own topics (for example cybersecurity when the day covers a school cyberattack), up to five in all; your own tags are never dropped for them.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_linkedin_sponsor_line">LinkedIn sponsor line</label></th>
						<td>
							<input type="text" id="ng_linkedin_sponsor_line" name="ng_linkedin_sponsor_line" class="large-text" value="<?php echo esc_attr( (string) $get( 'ng_linkedin_sponsor_line', '' ) ); ?>" placeholder="Brought to you by @Edsby, the student success platform for K-12.">
							<p class="description">One line at the end of every LinkedIn post, just above the hashtags. Leave it blank for no sponsor line. Write the sponsor's name with an @ in front, exactly as in the next field, and the job turns it into a real tag of the sponsor's LinkedIn page (the page's administrators are notified). Spell K-12 in the usual way; the job gives it its non-breaking hyphen.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_linkedin_sponsor_name">Sponsor's LinkedIn page name</label></th>
						<td>
							<input type="text" id="ng_linkedin_sponsor_name" name="ng_linkedin_sponsor_name" class="regular-text" value="<?php echo esc_attr( (string) $get( 'ng_linkedin_sponsor_name', '' ) ); ?>" placeholder="Edsby">
							<p class="description">The page's name exactly as LinkedIn shows it (LinkedIn only makes the tag work when the name matches). If this or the page number below is missing, the line is posted as plain words with no tag.</p>
						</td>
					</tr>

					<tr>
						<th><label for="ng_linkedin_sponsor_page_id">Sponsor's LinkedIn page number</label></th>
						<td>
							<?php $li_sponsor_page = (int) $get( 'ng_linkedin_sponsor_page_id', 0 ); ?>
							<input type="text" id="ng_linkedin_sponsor_page_id" name="ng_linkedin_sponsor_page_id" class="regular-text" value="<?php echo esc_attr( $li_sponsor_page ? (string) $li_sponsor_page : '' ); ?>" placeholder="Type the page number only">
							<p class="description">Digits only: the number in the page's LinkedIn admin address, right after <code>/company/</code>. <strong><?php echo $li_sponsor_page ? 'Saved as page number ' . esc_html( (string) $li_sponsor_page ) . '.' : 'No page number is saved yet.'; ?></strong></p>
						</td>
					</tr>

				</table>

				<?php submit_button( 'Save changes' ); ?>
			</form>

			<?php if ( ! $is_new ) : ?>
				<hr>
				<h2>Connect Captivate show</h2>
				<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>">
					<?php wp_nonce_field( 'ng_connect_captivate', 'ng_connect_captivate_nonce' ); ?>
					<input type="hidden" name="action" value="ng_connect_captivate">
					<input type="hidden" name="show_id" value="<?php echo esc_attr( $show_id ); ?>">
					<table class="form-table" role="presentation">
						<tr>
							<th><label for="ng_captivate_show_id">Captivate show ID</label></th>
							<td>
								<input type="text" id="ng_captivate_show_id" name="ng_captivate_show_id" class="regular-text"
									value="<?php echo esc_attr( $get( 'ng_captivate_show_id' ) ); ?>">
								<p class="description">The show ID from Captivate's dashboard (shared account login across all shows — only the ID differs per show). Not validated against Captivate live yet; that happens automatically the first time an episode is published to this show.</p>
							</td>
						</tr>
					</table>
					<?php submit_button( 'Connect', 'secondary' ); ?>
				</form>

				<hr>
				<h2>Connect YouTube channel</h2>
				<?php
				$youtube_connected = Net_Gain_Secrets::exists( 'show', $show_id, 'youtube_oauth' );
				$youtube_channel_title = $get( 'ng_youtube_channel_title' );
				$youtube_channel_id    = $get( 'ng_youtube_channel_id' );
				$phone_verified        = $get( 'ng_youtube_phone_verified' );
				?>
				<?php if ( $youtube_connected ) : ?>
					<p>
						Status: <strong>Connected</strong>
						<?php if ( $youtube_channel_title ) : ?>
							— <?php echo esc_html( $youtube_channel_title ); ?> (channel ID <code><?php echo esc_html( $youtube_channel_id ); ?></code>)
						<?php endif; ?>
					</p>
					<?php if ( 'disallowed' === $phone_verified ) : ?>
						<p class="description" style="color:#a00;">
							This channel does not appear to be phone-verified. YouTube requires phone
							verification before a custom thumbnail can be set programmatically, with no
							exception — episodes will still upload, but setting the thumbnail will fail
							until this is resolved in YouTube's own channel settings (Settings → Channel →
							Feature eligibility), then reconnected here.
						</p>
					<?php elseif ( $phone_verified && 'unknown' !== $phone_verified ) : ?>
						<p class="description">Phone verification looks OK (based on YouTube's own "long uploads" eligibility flag — the closest available proxy, not an officially documented verification field).</p>
					<?php endif; ?>
					<a class="button" href="<?php echo esc_url( wp_nonce_url( add_query_arg( array( 'action' => 'ng_disconnect_youtube', 'show_id' => $show_id ), admin_url( 'admin-post.php' ) ), 'ng_disconnect_youtube' ) ); ?>">Disconnect YouTube Channel</a>
				<?php else : ?>
					<p>Status: <strong>Not connected</strong></p>
					<a class="button button-primary" href="<?php echo esc_url( wp_nonce_url( add_query_arg( array( 'action' => 'ng_connect_youtube', 'show_id' => $show_id ), admin_url( 'admin-post.php' ) ), 'ng_connect_youtube' ) ); ?>">Connect YouTube Channel</a>
				<?php endif; ?>
				<p class="description">
					Connecting opts this show into automated YouTube publishing — once connected,
					finalized episodes upload automatically at publish time, the same as Captivate and
					the website above. <strong>Before connecting, make sure this channel is already
					phone-verified</strong> in YouTube's own settings (Settings → Channel → Feature
					eligibility) — YouTube requires this before any custom thumbnail can be set
					programmatically, confirmed with no exception, and there is no way to fix it from
					here after the fact short of reconnecting.
				</p>
			<?php endif; ?>

		</div>
		<?php
	}

	private static function render_notices() {
		if ( isset( $_GET['ng_notice'] ) ) {
			$messages = array(
				'saved'                 => 'Show saved.',
				'captivate_connected'   => 'Captivate show ID saved.',
				'youtube_connected'     => 'YouTube channel connected.',
				'youtube_disconnected'  => 'YouTube channel disconnected.',
				'youtube_wrong_channel' => 'That Google sign-in is a different YouTube channel from the one this show publishes to, so nothing was changed. Connect again and pick the show’s own channel in Google’s account picker (a brand channel appears as its own entry, not under your personal name). To move the show to another channel on purpose, ask the developer to unlock it.',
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
