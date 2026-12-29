<?php
/**
 * Episode: the pipeline's own internal record (Spec Section 4) - draft/final
 * script, step statuses, generated metadata, file references. Deliberately
 * NOT the public podcast page: that's a separate Seriously Simple Podcasting
 * post created later at "website published" time (Phase 6), referenced here
 * via ng_website_post_id once it exists. Keeping them separate means a draft
 * script or in-progress step status can never be reachable by a site visitor.
 *
 * hierarchical=true is set purely so WP_REST_Posts_Controller exposes native
 * ?parent={show_id} filtering - no custom "list this show's episodes" route
 * needed. post_date is set to the episode's real date so the dashboard
 * (Phase 7) can use native after/before/orderby=date REST params too.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_CPT_Episode {

	const POST_TYPE = 'ng_episode';

	public static function register() {
		register_post_type(
			self::POST_TYPE,
			array(
				'label'           => 'Episodes',
				'public'          => false,
				'show_ui'         => false,
				'show_in_menu'    => false,
				'show_in_rest'    => true,
				'rest_base'       => self::POST_TYPE,
				// 'custom-fields' is required for WP_REST_Posts_Controller to expose
				// or accept the 'meta' field at all - without it, register_post_meta's
				// show_in_rest schema is registered but never wired into the actual
				// REST request/response handling, so every meta read/write via the
				// generic wp/v2/ng_episode route silently no-ops. No UI side effect
				// here: show_ui is false, so there's no post-edit screen for a Custom
				// Fields metabox to appear on.
				'supports'        => array( 'title', 'author', 'custom-fields' ),
				'capability_type' => array( 'ng_episode', 'ng_episodes' ),
				'map_meta_cap'    => true,
				'hierarchical'    => true,
			)
		);

		self::register_meta();
	}

	private static function register_meta() {
		$auth_callback = function ( $allowed, $meta_key, $post_id ) {
			return current_user_can( 'edit_post', $post_id );
		};

		$fields = array(
			'ng_episode_date'          => array( 'type' => 'string', 'default' => '' ),
			'ng_script_draft'          => array( 'type' => 'string', 'default' => '' ),
			'ng_script_final'          => array( 'type' => 'string', 'default' => '' ),
			'ng_audio_attachment_id'   => array( 'type' => 'integer', 'default' => 0 ),
			// Length of the episode as Captivate serves it (media_duration, rounded to seconds); the pipeline writes it after
			// the Captivate publish. The daily email shows it on the Listen button and the thumbnail. 0 = unknown.
			'ng_audio_seconds'         => array( 'type' => 'integer', 'default' => 0 ),
			// Which card template drew this episode's graphics (cards image mode); a re-render keeps it.
			'ng_card_template'         => array( 'type' => 'string', 'default' => '' ),
			// Real-photo mode: which library photo and which crop variant drew this episode's graphics (a re-render keeps both).
			'ng_photo_id'              => array( 'type' => 'integer', 'default' => 0 ),
			'ng_photo_variant'         => array( 'type' => 'string', 'default' => '' ),
			'ng_image_square_id'       => array( 'type' => 'integer', 'default' => 0 ),
			'ng_image_16x9_id'         => array( 'type' => 'integer', 'default' => 0 ),
			'ng_image_1200x630_id'     => array( 'type' => 'integer', 'default' => 0 ),
			'ng_meta_captivate_title'  => array( 'type' => 'string', 'default' => '' ),
			'ng_meta_captivate_notes'  => array( 'type' => 'string', 'default' => '' ),
			'ng_meta_aioseo_title'       => array( 'type' => 'string', 'default' => '' ),
			'ng_meta_aioseo_description' => array( 'type' => 'string', 'default' => '' ),
			// When an editor wrote the SEO title/description by hand (class-aioseo-integration.php): website publish keeps the
			// public post's title and excerpt, and metadata regeneration keeps the SEO text.
			'ng_seo_hand_edited'         => array( 'type' => 'string', 'default' => '' ),
			'ng_meta_website_excerpt'     => array( 'type' => 'string', 'default' => '' ),
			'ng_meta_youtube_title'       => array( 'type' => 'string', 'default' => '' ),
			'ng_meta_youtube_description' => array( 'type' => 'string', 'default' => '' ),
			'ng_meta_youtube_tags'        => array(
				'type'    => 'array',
				'default' => array(),
				'show_in_rest' => array( 'schema' => array( 'type' => 'array', 'items' => array( 'type' => 'string' ) ) ),
			),
			// Written only after re-fetching and confirming the live result (Spec Section 9) -
			// never populated from a create-call's success response alone.
			'ng_url_captivate' => array( 'type' => 'string', 'default' => '' ),
			'ng_url_website'   => array( 'type' => 'string', 'default' => '' ),
			'ng_url_youtube'   => array( 'type' => 'string', 'default' => '' ),
			'ng_website_post_id' => array( 'type' => 'integer', 'default' => 0 ),
			// Parsed out of ng_script_final's own trailing "Show notes - story names
			// and links" section at website-publish time (website-theming project,
			// 2026-09-20) - the design calls for these as their own labeled section,
			// not bare URLs sitting inline in the body text. Kept on the internal
			// episode record (not the public post) so the theme reaches it the same
			// way it already reaches images/host name: the public-post-to-episode
			// cross-reference in class-rest-website-publish.php / functions.php's
			// ng_get_linked_episode().
			'ng_story_links' => array(
				'type'         => 'array',
				'default'      => array(),
				'show_in_rest' => array(
					'schema' => array(
						'type'  => 'array',
						'items' => array(
							'type'       => 'object',
							'properties' => array(
								'title' => array( 'type' => 'string' ),
								'url'   => array( 'type' => 'string' ),
							),
						),
					),
				),
			),
			// Topic tags (pipeline/entities.py, 2026-11-19): the companies, organizations, places and recurring topics this
			// episode covers, each with one sentence on what the newscast said about it. Read by class-entities.php to build
			// related-newscast links and the /{show}/topics/ pages.
			'ng_entities' => array(
				'type'         => 'array',
				'default'      => array(),
				'show_in_rest' => array(
					'schema' => array(
						'type'  => 'array',
						'items' => array(
							'type'       => 'object',
							'properties' => array(
								'name' => array( 'type' => 'string' ),
								'slug' => array( 'type' => 'string' ),
								'kind' => array( 'type' => 'string' ),
								'note' => array( 'type' => 'string' ),
								'parent'   => array( 'type' => 'string' ),
								'level'    => array( 'type' => 'string' ),
								'evidence' => array( 'type' => 'string' ),
							),
						),
					),
				),
			),
			// Website "Show notes" (episode-page-UX handoff, 2026-09-23) - a
			// subset of ng_meta_captivate_notes with its own trailing "Stories
			// & links" paragraph already stripped at publish time
			// (class-rest-website-publish.php's website_show_notes()), since
			// ng_story_links above already renders that as its own structured
			// section. Empty string for episodes published before this field
			// existed - the theme degrades gracefully, same as ng_story_links.
			'ng_website_show_notes' => array( 'type' => 'string', 'default' => '' ),
			// The page's words as fields (class-episode-content.php), a JSON string; the headline once an editor has set one;
			// the wording as it stands on the services it was published to; and which fields an editor has taken over.
			'ng_page_content'             => array( 'type' => 'string', 'default' => '' ),
			'ng_headline'                 => array( 'type' => 'string', 'default' => '' ),
			'ng_youtube_description_live' => array( 'type' => 'string', 'default' => '' ),
			'ng_linkedin_text'            => array( 'type' => 'string', 'default' => '' ),
			'ng_kit_subject'              => array( 'type' => 'string', 'default' => '' ),
			'ng_kit_preview'              => array( 'type' => 'string', 'default' => '' ),
			'ng_edited_fields'            => array(
				'type'         => 'array',
				'default'      => array(),
				'show_in_rest' => array( 'schema' => array( 'type' => 'array', 'items' => array( 'type' => 'string' ) ) ),
			),
			// Internal/machine references to the in-flight YouTube upload (Spec Section
			// 6.3's two-phase upload-then-verify) - distinct from ng_url_youtube above,
			// which is written only once the video is confirmed live.
			'ng_youtube_video_id'          => array( 'type' => 'string', 'default' => '' ),
			// The Kit broadcast made for this episode's daily email (written by the pipeline's last step).
			'ng_kit_broadcast_id'          => array( 'type' => 'string', 'default' => '' ),
			// The LinkedIn post made for this episode (its urn), and - while a post is being made - the moment the attempt began. The
			// attempt marker tells the pipeline an earlier try may have posted, so it checks the page before posting again.
			// Where each story starts in the audio (a JSON list of [seconds, title], worked out once from the script and the audio) and, when it
			// could not be worked out, why. The per-story YouTube clips made from the episode (a JSON list of {story, video_id}).
			'ng_chapters'                  => array( 'type' => 'string', 'default' => '' ),
			'ng_chapters_note'             => array( 'type' => 'string', 'default' => '' ),
			'ng_youtube_clips'             => array( 'type' => 'string', 'default' => '' ),
			'ng_linkedin_post_urn'         => array( 'type' => 'string', 'default' => '' ),
			'ng_linkedin_attempt'          => array( 'type' => 'string', 'default' => '' ),
			// The Facebook post made for this episode (its id), and the moment an attempt still in progress began.
			'ng_facebook_post_id'          => array( 'type' => 'string', 'default' => '' ),
			'ng_facebook_attempt'          => array( 'type' => 'string', 'default' => '' ),
			// UTC ISO8601, written by the pipeline itself before upload begins - not
			// derived from ng_step_status's site-local timestamp (same timezone-
			// ambiguity class as the Captivate `date` field incident).
			'ng_youtube_upload_started_at' => array( 'type' => 'string', 'default' => '' ),
			'ng_youtube_thumbnail_error'   => array( 'type' => 'string', 'default' => '' ),
			// Snapshotted at finalization - never re-derived from the Show's *current*
			// primary talent, per Spec Section 4.1's prospective-only-changes rule.
			'ng_talent_user_id' => array( 'type' => 'integer', 'default' => 0 ),
			'ng_step_status'    => array(
				'type'         => 'object',
				'default'      => Net_Gain_Step_Status::default_status(),
				'show_in_rest' => array( 'schema' => Net_Gain_Step_Status::rest_schema() ),
			),
			'ng_finalization' => array(
				'type'    => 'object',
				'default' => array(
					'state' => 'pending', // pending|finalized (counting_down, awaiting_replacement and aborted remain only on episodes recorded before 2026-11)
				),
				'show_in_rest' => array(
					'schema' => array(
						'type'       => 'object',
						'properties' => array(
							'state'                => array( 'type' => 'string' ),
							// Only on episodes recorded while the upload countdown existed.
							'countdown_started_at' => array( 'type' => array( 'string', 'null' ) ),
							'countdown_seconds'    => array( 'type' => 'integer' ),
							'finalized_at'         => array( 'type' => array( 'string', 'null' ) ),
						),
					),
				),
			),
		);

		foreach ( $fields as $key => $args ) {
			register_post_meta(
				self::POST_TYPE,
				$key,
				array_merge(
					array(
						'single'        => true,
						'show_in_rest'  => true,
						'auth_callback' => $auth_callback,
					),
					$args
				)
			);
		}
	}
}
