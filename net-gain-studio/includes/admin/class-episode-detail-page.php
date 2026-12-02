<?php
/**
 * Queued-episode detail view (Spec Section 8.2): every deliverable surfaced
 * with a direct, visible action to replace or regenerate it in place,
 * without needing to restart the whole episode. Admin-only -
 * talent's own interaction is scoped to the My Show / Script Review screens.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Episode_Detail_Page {

	const SLUG = 'net-gain-episode-detail';

	public static function render() {
		$episode_id = isset( $_GET['episode_id'] ) ? (int) $_GET['episode_id'] : 0;
		$episode    = $episode_id ? get_post( $episode_id ) : null;

		if ( ! $episode || Net_Gain_CPT_Episode::POST_TYPE !== $episode->post_type ) {
			wp_die( 'Episode not found.' );
		}
		if ( ! Net_Gain_REST_Permissions::can_manage_episode( $episode_id ) ) {
			wp_die( 'You do not have permission to view this episode.' );
		}

		$show_id     = (int) $episode->post_parent;
		$episode_date = get_post_meta( $episode_id, 'ng_episode_date', true );
		$step_status = get_post_meta( $episode_id, 'ng_step_status', true ) ?: Net_Gain_Step_Status::default_status();
		$audio_id    = (int) get_post_meta( $episode_id, 'ng_audio_attachment_id', true );
		$image_ids   = array(
			'Podcast art'  => (int) get_post_meta( $episode_id, 'ng_image_square_id', true ),
			'YouTube art'  => (int) get_post_meta( $episode_id, 'ng_image_16x9_id', true ),
			'Website art'  => (int) get_post_meta( $episode_id, 'ng_image_1200x630_id', true ),
		);
		$url_website          = get_post_meta( $episode_id, 'ng_url_website', true );
		$url_youtube          = get_post_meta( $episode_id, 'ng_url_youtube', true );
		$youtube_video_id     = get_post_meta( $episode_id, 'ng_youtube_video_id', true );
		$youtube_thumb_error  = get_post_meta( $episode_id, 'ng_youtube_thumbnail_error', true );
		$youtube_title        = get_post_meta( $episode_id, 'ng_meta_youtube_title', true );
		$youtube_description  = get_post_meta( $episode_id, 'ng_meta_youtube_description', true );
		$youtube_tags         = get_post_meta( $episode_id, 'ng_meta_youtube_tags', true );

		self::render_notices();
		?>
		<div class="wrap">
			<h1>Episode — <?php echo esc_html( $episode->post_title ); ?></h1>

			<h2>Script</h2>
			<p>Status: <strong><?php echo esc_html( $step_status['script_reviewed']['status'] ?? 'pending' ); ?></strong></p>
			<p>
				<?php if ( 'ready' === Net_Gain_Step_Status::script_phase( $step_status ) ) : ?>
					<a class="button" href="<?php echo esc_url( add_query_arg( array( 'page' => Net_Gain_Script_Review_Page::SLUG, 'episode_id' => $episode_id ), admin_url( 'admin.php' ) ) ); ?>">Open Script Review</a>
				<?php else : ?>
					<em><?php echo 'writing' === Net_Gain_Step_Status::script_phase( $step_status ) ? 'The script is being written - Script Review opens once it is ready.' : 'No script yet - Script Review opens once one has been written.'; ?></em>
				<?php endif; ?>
				<?php self::render_trigger_button( $show_id, $episode_date, 'generate_script', 'script_generated', $step_status, 'Generate Script', 'Regenerate Script' ); ?>
			</p>

			<h2>Audio</h2>
			<?php if ( $audio_id ) : ?>
				<p>
					<a href="<?php echo esc_url( wp_get_attachment_url( $audio_id ) ); ?>" target="_blank" rel="noopener">Listen to master audio file</a>
					&nbsp;
					<?php Net_Gain_Audio_Replacement::render_control( $episode_id ); ?>
				</p>
			<?php else : ?>
				<p>No audio uploaded yet — talent uploads from the My Show screen.</p>
			<?php endif; ?>

			<h2>Metadata</h2>
			<p>Status: <strong><?php echo esc_html( $step_status['metadata_generated']['status'] ?? 'pending' ); ?></strong> — deliberately generated close to publish time, not at finalization (see Spec Section 8.1).</p>

			<h2>Images</h2>
			<p>Status: <strong><?php echo esc_html( $step_status['images_rendered']['status'] ?? 'pending' ); ?></strong></p>
			<?php if ( array_filter( $image_ids ) ) : ?>
				<div style="display:flex; gap:16px; flex-wrap:wrap; margin-bottom:12px;">
					<?php foreach ( $image_ids as $label => $attachment_id ) : ?>
						<?php if ( $attachment_id ) : ?>
							<div>
								<?php echo wp_get_attachment_image( $attachment_id, array( 150, 150 ), false, array( 'style' => 'display:block;object-fit:cover;' ) ); ?>
								<p class="description" style="margin:4px 0 0;"><?php echo esc_html( $label ); ?></p>
							</div>
						<?php endif; ?>
					<?php endforeach; ?>
				</div>
			<?php endif; ?>
			<p><?php self::render_trigger_button( $show_id, $episode_date, 'generate_images', 'images_rendered', $step_status, 'Generate Images', 'Regenerate Images' ); ?></p>

			<h2>Publishing</h2>
			<p>Captivate: <strong><?php echo esc_html( $step_status['captivate_published']['status'] ?? 'pending' ); ?></strong></p>
			<p><?php self::render_trigger_button( $show_id, $episode_date, 'publish_captivate', 'captivate_published', $step_status, 'Publish to Captivate', 'Re-publish to Captivate' ); ?></p>

			<p>
				Website: <strong><?php echo esc_html( $step_status['website_published']['status'] ?? 'pending' ); ?></strong>
				<?php if ( $url_website ) : ?>
					— <a href="<?php echo esc_url( $url_website ); ?>" target="_blank" rel="noopener">View page</a>
				<?php endif; ?>
			</p>

			<p>
				YouTube: <strong><?php echo esc_html( $step_status['youtube_published']['status'] ?? 'pending' ); ?></strong>
				<?php if ( $url_youtube ) : ?>
					— <a href="<?php echo esc_url( $url_youtube ); ?>" target="_blank" rel="noopener">Watch on YouTube</a>
				<?php elseif ( $youtube_video_id ) : ?>
					— video ID <code><?php echo esc_html( $youtube_video_id ); ?></code> (still processing — YouTube's own processing delay can run several minutes; this resolves automatically once it finishes)
				<?php endif; ?>
			</p>
			<?php if ( $youtube_thumb_error ) : ?>
				<p class="description" style="color:#a00;">Thumbnail could not be set: <?php echo esc_html( $youtube_thumb_error ); ?></p>
			<?php endif; ?>
			<p><?php self::render_trigger_button( $show_id, $episode_date, 'publish_youtube', 'youtube_published', $step_status, 'Publish to YouTube', 'Re-check YouTube publish' ); ?></p>

			<?php if ( get_post_meta( $show_id, 'ng_kit_enabled', true ) ) : ?>
				<p>
					Email (Kit): <strong><?php echo esc_html( $step_status['kit_emailed']['status'] ?? 'pending' ); ?></strong>
					<?php if ( ! empty( $step_status['kit_emailed']['note'] ) ) : ?>
						— <?php echo esc_html( $step_status['kit_emailed']['note'] ); ?>
					<?php endif; ?>
				</p>
				<p><?php self::render_trigger_button( $show_id, $episode_date, 'send_kit_email', 'kit_emailed', $step_status, 'Send email', 'Check email in Kit' ); ?></p>
			<?php endif; ?>

			<?php if ( get_post_meta( $show_id, 'ng_linkedin_enabled', true ) ) : ?>
				<?php $linkedin_urn = (string) get_post_meta( $episode_id, 'ng_linkedin_post_urn', true ); ?>
				<p>
					LinkedIn: <strong><?php echo esc_html( $step_status['linkedin_posted']['status'] ?? 'pending' ); ?></strong>
					<?php if ( ! empty( $step_status['linkedin_posted']['note'] ) ) : ?>
						— <?php echo esc_html( $step_status['linkedin_posted']['note'] ); ?>
					<?php endif; ?>
					<?php if ( $linkedin_urn ) : ?>
						— <a href="<?php echo esc_url( 'https://www.linkedin.com/feed/update/' . rawurlencode( $linkedin_urn ) . '/' ); ?>" target="_blank" rel="noopener">View the post</a>
					<?php endif; ?>
				</p>
				<p><?php self::render_trigger_button( $show_id, $episode_date, 'post_linkedin', 'linkedin_posted', $step_status, 'Post to LinkedIn', 'Check LinkedIn post' ); ?></p>
			<?php endif; ?>

			<?php if ( $youtube_title || $youtube_description || $youtube_tags ) : ?>
				<h3>Generated YouTube metadata</h3>
				<p>
					<strong>Title</strong> (<?php echo esc_html( strlen( (string) $youtube_title ) ); ?> characters):
					<?php echo esc_html( $youtube_title ); ?>
				</p>
				<p><strong>Description:</strong><br><?php echo nl2br( esc_html( $youtube_description ) ); ?></p>
				<p><strong>Tags:</strong> <?php echo esc_html( implode( ', ', (array) $youtube_tags ) ); ?></p>
				<p class="description">
					If the YouTube step fails with a named pre-publish-checklist criterion, this is
					where to check what was actually generated. Known gap: there is currently no
					admin control to regenerate just this metadata in place — metadata_generated only
					(re)runs when it isn't already done/degraded, and nothing here clears that status.
				</p>
			<?php endif; ?>
		</div>
		<?php
	}

	private static function render_trigger_button( $show_id, $episode_date, $action_key, $step_key, $step_status, $label_generate, $label_regenerate ) {
		$blocker = Net_Gain_Step_Status::unmet_prerequisite( $step_key, $step_status );
		if ( $blocker ) {
			printf(
				'<button type="button" class="button" disabled title="Requires %1$s to be done first">%2$s</button>',
				esc_attr( $blocker ),
				esc_html( $label_generate )
			);
			return;
		}

		$current = $step_status[ $step_key ]['status'] ?? 'pending';
		$is_done = in_array( $current, array( 'done', 'degraded' ), true );
		?>
		<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>" style="display:inline;">
			<?php wp_nonce_field( 'ng_enqueue_action', 'ng_enqueue_action_nonce' ); ?>
			<input type="hidden" name="action" value="ng_enqueue_action">
			<input type="hidden" name="show_id" value="<?php echo esc_attr( $show_id ); ?>">
			<input type="hidden" name="episode_action" value="<?php echo esc_attr( $action_key ); ?>">
			<input type="hidden" name="episode_date" value="<?php echo esc_attr( $episode_date ); ?>">
			<input type="hidden" name="force" value="<?php echo esc_attr( $is_done ? '1' : '0' ); ?>">
			<button type="submit" class="button"><?php echo esc_html( $is_done ? $label_regenerate : $label_generate ); ?></button>
		</form>
		<?php
	}

	private static function render_notices() {
		$notice = isset( $_GET['ng_notice'] ) ? sanitize_key( wp_unslash( $_GET['ng_notice'] ) ) : '';
		if ( 'action_queued' === $notice ) {
			echo '<div class="notice notice-success is-dismissible"><p>Queued — the tick loop will pick this up on its next pass.</p></div>';
		} elseif ( 'audio_replacement_queued' === $notice ) {
			echo '<div class="notice notice-success is-dismissible"><p>Audio replaced. Captivate and YouTube (where this episode is already published) are being brought up to date by the background job over the next few minutes.</p></div>';
		} elseif ( 'audio_replacement_retried' === $notice ) {
			echo '<div class="notice notice-success is-dismissible"><p>Retrying the audio replacement on the next pass of the background job.</p></div>';
		}
	}
}
