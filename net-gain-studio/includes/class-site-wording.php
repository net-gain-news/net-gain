<?php
/**
 * The hand-written wording of the public site, made editable in WordPress admin.
 *
 * Every text has a standard wording listed here. The theme asks for a text by its key; what it gets back is the saved
 * wording, or the standard one when nothing has been saved. Only wording that differs from the standard is stored, and an
 * emptied box goes back to the standard.
 *
 *   Wording that belongs to one page is edited in a box on that page's own edit screen (post meta ng_page_wording).
 *   Wording shared between pages is edited under Net Gain Studio > Site wording (option ng_site_wording).
 *
 * The theme passes the same standard wording with each call, so its pages still read correctly with this plugin off.
 * tests/site-wording-test.php compares the two when it is given the theme's folder.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Site_Wording {

	const OPTION     = 'ng_site_wording';
	const META_KEY   = 'ng_page_wording';
	const MENU_SLUG  = 'net-gain-site-wording';
	const PARENT     = 'net-gain-studio';
	const CAPABILITY = 'manage_options';
	const ACTION     = 'ng_site_wording_save';
	const NONCE      = 'ng_page_wording_nonce';

	/**
	 * Wording shared between pages. Each field: array( label, type, standard wording, help ).
	 * Types: text (plain), rich (links, emphasis, line breaks), url.
	 */
	public static function shared_sections() {
		return array(
			'header'  => array(
				'title'  => 'Header and menu',
				'intro'  => 'The top of every page, including the menu that opens on phones. The footer reuses the Newscasts, Topics, About and Contact labels.',
				'fields' => array(
					'brand_prefix'     => array( 'First words of the show name beside the logo', 'text', 'Net Gain', 'On a show’s pages the header reads these words followed by the rest of the show’s name in colour. The show’s name itself is set on the show.' ),
					'nav_newscasts'    => array( 'Menu: newscasts', 'text', 'Newscasts', '' ),
					'nav_topics'       => array( 'Menu: topics', 'text', 'Topics', '' ),
					'nav_index'        => array( 'Menu: the index', 'text', 'Net Gain Edtech Index', '' ),
					'nav_advertise'    => array( 'Menu: advertise', 'text', 'Advertise', '' ),
					'nav_about'        => array( 'Menu: about', 'text', 'About', '' ),
					'nav_contact'      => array( 'Menu: contact', 'text', 'Contact', '' ),
					'nav_network'      => array( 'Link back to the company home page', 'text', 'Net Gain News', 'A small triangle is added before it.' ),
					'follow_button'    => array( 'Follow button', 'text', 'Follow', '' ),
					'follow_extra'     => array( 'Second word of the Follow button', 'text', 'Show', 'Left off on narrow screens.' ),
					'follow_url'       => array( 'Follow button address', 'url', 'https://net-gain-edtech.captivate.fm/listen', '' ),
					'search_show'      => array( 'Search box hint, on a show’s pages', 'text', 'Search {show}', '{show} is replaced by the show’s name.' ),
					'search_all'       => array( 'Search box hint, everywhere else', 'text', 'Search all shows', '' ),
					'search_key'       => array( 'Close-search button, on computers', 'text', 'Esc', '' ),
					'search_cancel'    => array( 'Close-search button, on phones', 'text', 'Cancel', '' ),
					'search_in_show'   => array( 'Line under the search box: one show', 'text', 'Searching {show}.', '{show} is replaced by the show’s name.' ),
					'search_in_all'    => array( 'Line under the search box: all shows', 'text', 'Searching all shows.', '' ),
					'search_widen'     => array( 'Link to search every show', 'text', 'Search all shows instead', 'Also used on the search results page.' ),
					'search_narrow'    => array( 'Link to search one show again', 'text', 'Search {show} only', '{show} is replaced by the show’s name. Also used on the search results page.' ),
				),
			),
			'footer'  => array(
				'title'  => 'Footer',
				'intro'  => 'The bottom of every page. The year and site name are filled in automatically.',
				'fields' => array(
					'footer_network' => array( 'Line above the footer on a show’s pages', 'text', 'Part of the Net Gain News network', 'An arrow is added after it.' ),
					'footer_privacy' => array( 'Privacy link', 'text', 'Privacy', '' ),
				),
			),
			'sponsor' => array(
				'title'  => 'Sponsor strip',
				'intro'  => 'Shown on the show home page, the newscast list and each episode page. The logo picture is not changed here.',
				'fields' => array(
					'sponsor_label'  => array( 'Words before the logo', 'text', 'Brought to you by', '' ),
					'sponsor_name'   => array( 'Sponsor name', 'text', 'Edsby', 'Describes the logo, and is shown in its place if there is no logo picture.' ),
					'sponsor_button' => array( 'Sponsor button', 'text', 'Visit Edsby', 'An arrow is added after it.' ),
					'sponsor_url'    => array( 'Sponsor address', 'url', 'https://www.edsby.com/', 'Where the logo and the button go.' ),
				),
			),
			'apps'    => array(
				'title'  => 'Podcast app links',
				'intro'  => 'Used on the home page, the subscribe page and each episode page. The invitation landing page has its own names for these links.',
				'fields' => array(
					'apple_name'        => array( 'Apple Podcasts: name', 'text', 'Apple Podcasts', '' ),
					'apple_url'         => array( 'Apple Podcasts: address', 'url', 'https://podcasts.apple.com/us/podcast/net-gain-edtech/id6821241606', '' ),
					'spotify_name'      => array( 'Spotify: name', 'text', 'Spotify', '' ),
					'spotify_url'       => array( 'Spotify: address', 'url', 'https://open.spotify.com/show/4gtuU4Ox1mwAKuVINfXDjT', '' ),
					'amazon_name'       => array( 'Amazon Music: name', 'text', 'Amazon Music', '' ),
					'amazon_url'        => array( 'Amazon Music: address', 'url', 'https://net-gain-edtech.captivate.fm/listen', '' ),
					'overcast_name'     => array( 'Overcast: name', 'text', 'Overcast', '' ),
					'overcast_url'      => array( 'Overcast: address', 'url', 'https://net-gain-edtech.captivate.fm/listen', '' ),
					'pocketcasts_name'  => array( 'Pocket Casts: name', 'text', 'Pocket Casts', '' ),
					'pocketcasts_url'   => array( 'Pocket Casts: address', 'url', 'https://net-gain-edtech.captivate.fm/listen', '' ),
					'rss_name'          => array( 'RSS feed: name', 'text', 'RSS', '' ),
					'rss_url'           => array( 'RSS feed: address', 'url', 'https://feeds.captivate.fm/netgain-edtech/', '' ),
				),
			),
			'labels'  => array(
				'title'  => 'Buttons and labels used on several pages',
				'intro'  => 'Play triangles, dots and arrows are added automatically.',
				'fields' => array(
					'label_latest'          => array( '“Latest” tag', 'text', 'Latest', '' ),
					'label_listen_now'      => array( 'Listen button, large', 'text', 'Listen now', '' ),
					'label_listen'          => array( 'Listen button, small', 'text', 'Listen', '' ),
					'label_read_transcript' => array( 'Transcript button, large', 'text', 'Read Transcript', '' ),
					'label_transcript'      => array( 'Transcript button, small', 'text', 'Transcript', '' ),
					'label_subscribe'       => array( 'Subscribe button', 'text', 'Subscribe', 'An arrow is added after it.' ),
					'label_browse_topics'   => array( 'Browse by topic link on the newscast list', 'text', 'Browse by topic', 'An arrow is added after it.' ),
				),
			),
			'signup'  => array(
				'title'  => 'Email signup box on episode pages',
				'intro'  => '',
				'fields' => array(
					'signup_label'      => array( 'Small label', 'text', 'Email notification', '' ),
					'signup_title'      => array( 'Heading', 'text', 'Get each day’s briefing in your inbox', '' ),
					'signup_copy'       => array( 'Sentence under the heading', 'text', 'One email every weekday with the day’s episode and the stories behind it. Unsubscribe any time.', '' ),
					'signup_done_title' => array( 'After signing up: heading', 'text', 'You\'re on the list', '' ),
					'signup_done_text'  => array( 'After signing up: sentence', 'text', 'Check your inbox for a confirmation email from Net Gain Edtech. Tomorrow\'s briefing arrives on its own.', '' ),
					'signup_fine'       => array( 'Small print', 'text', 'Your email is kept by our mailing-list provider and never sold.', 'Only state what is true of the mailing list.' ),
					'signup_privacy'    => array( 'Privacy policy link', 'text', 'Privacy policy', '' ),
				),
			),
			'episode' => array(
				'title'  => 'Episode pages',
				'intro'  => '',
				'fields' => array(
					'ep_byline'     => array( 'Anchor credit', 'text', 'Anchored by {names}', 'Keep {names}: it is replaced by the anchor’s name.' ),
					'ep_byline_and' => array( 'Word between the last two names', 'text', 'and', '' ),
					'ep_show_notes' => array( 'Show notes heading', 'text', 'Show notes', '' ),
					'ep_sources'    => array( 'Source stories heading', 'text', 'Source stories ({count})', '{count} is replaced by the number of stories.' ),
					'ep_transcript' => array( 'Transcript heading', 'text', 'Full transcript', '' ),
					'ep_add_player' => array( 'Heading above the podcast app links', 'text', 'Add to your podcast player', '' ),
				),
			),
			'search'  => array(
				'title'  => 'Search results page',
				'intro'  => '{count}, {term}, {show}, {page} and {pages} are filled in automatically; keep them where you want those to appear.',
				'fields' => array(
					'sr_eyebrow'        => array( 'Small label above the heading', 'text', 'Search', '' ),
					'sr_heading'        => array( 'Heading before anything is searched', 'text', 'Find a newscast.', '' ),
					'sr_found_one'      => array( 'Heading: one result', 'text', '{count} newscast matches “{term}”', '' ),
					'sr_found_many'     => array( 'Heading: several results', 'text', '{count} newscasts match “{term}”', '' ),
					'sr_found_none'     => array( 'Heading: no results', 'text', 'No newscasts match “{term}”', '' ),
					'sr_in_show'        => array( 'Line: searching one show', 'text', 'In {show}.', '' ),
					'sr_across'         => array( 'Line: searching all shows', 'text', 'Across all shows.', '' ),
					'sr_button'         => array( 'Search button', 'text', 'Search', '' ),
					'sr_label_notes'    => array( 'Tag on a match in the show notes', 'text', 'In show notes', '' ),
					'sr_label_script'   => array( 'Tag on a match in the transcript', 'text', 'In transcript', '' ),
					'sr_more_script'    => array( 'Count of transcript matches, after a show notes match', 'text', 'in transcript', 'Follows “+3”.' ),
					'sr_more_in_script' => array( 'Count of further transcript matches', 'text', 'more in transcript', 'Follows “+3”.' ),
					'sr_page'           => array( 'Page counter', 'text', 'Page {page} of {pages}', '' ),
					'sr_prev'           => array( 'Previous page button', 'text', 'Prev', 'An arrow is added before it.' ),
					'sr_next'           => array( 'Next page button', 'text', 'Next', 'An arrow is added after it.' ),
					'sr_tips'           => array( 'Advice when nothing is found', 'text', 'Try fewer or different words, or check the spelling. Searches look through episode titles, show notes, story links, and full transcripts.', '' ),
					'sr_browse_show'    => array( 'Link: all of one show’s newscasts', 'text', 'Browse all {show} newscasts', 'An arrow is added after it.' ),
					'sr_browse_all'     => array( 'Link: all newscasts', 'text', 'Browse all newscasts', 'An arrow is added after it.' ),
					'sr_home'           => array( 'Link: home page', 'text', 'Back to the home page', 'An arrow is added after it.' ),
				),
			),
			'anchor'  => array(
				'title'  => 'Anchor pages',
				'intro'  => 'The headings and labels around an anchor’s biography. The biography itself is edited on the anchor’s profile.',
				'fields' => array(
					'au_anchor'     => array( 'Label above the name', 'text', 'Anchor', '' ),
					'au_guest'      => array( 'Label above a guest’s name', 'text', 'Guest anchor', '' ),
					'au_linkedin'   => array( 'LinkedIn link', 'text', 'LinkedIn', '' ),
					'au_website'    => array( 'Website link', 'text', 'Website', '' ),
					'au_covers_for' => array( 'Note on a guest’s page', 'text', 'Covers {show} when {name} is away.', '{show} and {name} are filled in automatically.' ),
					'au_about'      => array( 'Biography heading', 'text', 'About', '' ),
					'au_recent'     => array( 'Recent newscasts heading', 'text', 'Recent newscasts', '' ),
					'au_all'        => array( 'Link to all newscasts', 'text', 'All {show} newscasts', 'An arrow is added after it.' ),
					'au_glance'     => array( 'Side panel heading', 'text', 'At a glance', '' ),
					'au_anchors'    => array( 'Side panel: shows anchored', 'text', 'Anchors', '' ),
					'au_guest_for'  => array( 'Side panel: shows guest anchored', 'text', 'Guest anchor for', '' ),
					'au_since'      => array( 'Side panel: since', 'text', 'Since', '' ),
					'au_covers'     => array( 'Side panel: subjects covered', 'text', 'Covers', '' ),
				),
			),
			'missing' => array(
				'title'  => 'Page not found',
				'intro'  => 'Shown when an address does not exist.',
				'fields' => array(
					'nf_eyebrow' => array( 'Small label', 'text', '404', '' ),
					'nf_heading' => array( 'Heading', 'text', 'This page doesn’t exist.', '' ),
					'nf_text'    => array( 'Paragraph', 'text', 'The page you’re looking for may have been moved or never existed. Try heading back to the homepage, or get in touch if you think this is a mistake.', '' ),
					'nf_home'    => array( 'Home button', 'text', 'Back to homepage', '' ),
					'nf_contact' => array( 'Contact button', 'text', 'Contact us', '' ),
				),
			),
		);
	}

	/** Wording that belongs to one page, edited on that page's edit screen. */
	public static function page_sections() {
		return array(
			'home'      => array(
				'title'  => 'Home page wording',
				'intro'  => 'Every piece of wording on the company home page. The editor on this screen is not used by this page.',
				'fields' => array(
					'home_eyebrow'          => array( 'Small label above the headline', 'text', 'Bespoke newscast production for vertical markets', '' ),
					'home_heading'          => array( 'Headline', 'rich', 'News that moves<br>your market.', '<br> starts a new line.' ),
					'home_intro'            => array( 'Sentence under the headline', 'text', 'Net Gain News produces daily intelligence newscasts for specialist industries — each led by a real human anchor — for professionals who can’t afford to miss what’s happening.', '' ),
					'home_button_show'      => array( 'First button (goes to the Edtech show)', 'text', 'Net Gain Edtech', '' ),
					'home_button_about'     => array( 'Second button (goes to About)', 'text', 'About Net Gain News', '' ),
					'home_shows_heading'    => array( 'Shows: heading', 'text', 'Our Shows', '' ),
					'home_shows_intro'      => array( 'Shows: sentence under the heading', 'text', 'Each show is produced every North American business day.', '' ),
					'home_show1_name'       => array( 'First show: name read aloud for the logo picture', 'text', 'Net Gain Edtech', 'The card shows the logo artwork; this is its text description.' ),
					'home_show1_text'       => array( 'First show: description', 'text', 'Daily coverage of the technology, policy and security changes remaking K‑12 education.', '' ),
					'home_show1_tag'        => array( 'First show: small line at the bottom', 'text', 'New newscasts weekdays', '' ),
					'home_show2_name'       => array( 'Next show: name', 'rich', 'Net Gain <span style="font-weight:500">___</span>', '' ),
					'home_show2_text'       => array( 'Next show: description', 'text', 'A new vertical market. Coming in 2027.', '' ),
					'home_show2_tag'        => array( 'Next show: small line at the bottom', 'text', 'In development', '' ),
					'home_approach_label'   => array( 'Approach: small label', 'text', 'Our approach', '' ),
					'home_approach_heading' => array( 'Approach: heading', 'rich', 'Built for specialists,<br>not generalists.', '<br> starts a new line.' ),
					'home_approach_first'   => array( 'Approach: first paragraph', 'text', 'Every Net Gain News production is anchored by a real world broadcast professional. We follow innovation, the markets and the money — funding rounds, policy decisions, product launches, and financial results that move the needle.', '' ),
					'home_approach_second'  => array( 'Approach: second paragraph', 'text', 'Shows air weekdays and are available on every major podcast platform within minutes of recording. We don’t do opinion. We do intelligence.', '' ),
					'home_approach_link'    => array( 'Approach: link to About', 'text', 'Read more about us', 'An arrow is added after it.' ),
					'home_signup_label'     => array( 'Signup: small label', 'text', 'Stay informed', '' ),
					'home_signup_heading'   => array( 'Signup: heading', 'text', 'Subscribe to Net Gain Edtech.', '' ),
					'home_signup_text'      => array( 'Signup: sentence under the heading', 'text', 'Get the daily edtech newscast in your podcast player. And email notifications of new episodes Monday through Friday.', '' ),
					'home_signup_apps'      => array( 'Signup: line with the podcast app links', 'rich', 'Or find us on {apple}, {spotify}, or {rss}.', '{apple}, {spotify} and {rss} become links; their names and addresses are set under Net Gain Studio > Site wording.' ),
				),
			),
			'edtech'    => array(
				'title'  => 'Show home page wording',
				'intro'  => 'Wording on the show’s home page. The latest and recent newscasts are filled in automatically. The editor on this screen is not used by this page.',
				'fields' => array(
					'edtech_eyebrow'      => array( 'Small label above the headline', 'text', 'Edtech · A Net Gain News Production', '' ),
					'edtech_heading'      => array( 'Headline', 'text', 'The daily audio news briefing for K‑12 district leaders.', '' ),
					'edtech_intro'        => array( 'Sentence under the headline', 'text', 'A 5-minute audio newscast covering education technology, security and policy developments every business day.', '' ),
					'edtech_browse'       => array( 'First button (newscast list)', 'text', 'Browse Newscasts', '' ),
					'edtech_index_button' => array( 'Second button (the index)', 'text', 'The Net Gain Edtech Index', 'An arrow is added after it.' ),
					'edtech_recent'       => array( 'Recent newscasts heading', 'text', 'Recent Newscasts', '' ),
					'edtech_view_all'     => array( 'Link to all newscasts', 'text', 'View All', 'An arrow is added after it.' ),
					'edtech_news_label'   => array( 'Newsletter: small label', 'text', 'Newsletter', '' ),
					'edtech_news_heading' => array( 'Newsletter: heading', 'text', 'K‑12 edtech intelligence, weekly.', '' ),
					'edtech_news_text'    => array( 'Newsletter: sentence', 'text', 'Security incidents, policy shifts, and vendor news — the week\'s episodes rounded up every Monday morning.', '' ),
					'edtech_bar_now'      => array( 'Player bar: label', 'text', 'Now playing', 'The bar that appears at the bottom after Listen is pressed on an iPhone or in Safari.' ),
					'edtech_bar_page'     => array( 'Player bar: link to the episode', 'text', 'Episode page', 'An arrow is added after it.' ),
					'edtech_resume'       => array( 'Listen button once paused', 'text', 'Resume', '' ),
					'edtech_tap'          => array( 'Listen button if the browser held playback back', 'text', 'Tap to play', '' ),
					'edtech_pause'        => array( 'Listen button while playing', 'text', 'Pause', '' ),
				),
			),
			'about'     => array(
				'title'  => 'About page wording',
				'intro'  => 'The top of the page and the anchor cards heading. The main text is written in the editor on this screen; while the editor is empty the page shows its standard text. In the editor, {snapshot_time} is replaced by the market snapshot time set on the show.',
				'fields' => array(
					'about_eyebrow' => array( 'Small label above the headline', 'text', 'About Net Gain News', '' ),
					'about_heading' => array( 'Headline', 'text', 'Intelligence newscasts for markets that move fast.', '' ),
					'about_anchors' => array( 'Heading above the anchor cards', 'text', 'Our anchors', '' ),
				),
			),
			'contact'   => array(
				'title'  => 'Contact page wording',
				'intro'  => 'The email addresses on the cards, and where messages are sent, are not changed here. The editor on this screen is not used by this page.',
				'fields' => array(
					'contact_eyebrow'            => array( 'Small label above the headline', 'text', 'Get in touch', '' ),
					'contact_heading'            => array( 'Headline', 'text', 'Contact Net Gain News.', '' ),
					'contact_reasons_heading'    => array( 'Heading above the four cards', 'text', 'What brings you here?', '' ),
					'contact_advertising_title'  => array( 'Card 1: title', 'text', 'Advertising & Sponsorship', 'Also the choice in the Subject list.' ),
					'contact_advertising_text'   => array( 'Card 1: text', 'text', 'Sponsor a Net Gain News production to raise your presence among our listeners.', '' ),
					'contact_shows_title'        => array( 'Card 2: title', 'text', 'New Show Inquiry', 'Also the choice in the Subject list.' ),
					'contact_shows_text'         => array( 'Card 2: text', 'text', 'Interested in a bespoke Net Gain newscast for your industry or organization.', '' ),
					'contact_editorial_title'    => array( 'Card 3: title', 'text', 'Editorial Tip or Correction', 'Also the choice in the Subject list.' ),
					'contact_editorial_text'     => array( 'Card 3: text', 'text', 'Send a news tip, suggest a story, or flag an error in a recent episode.', '' ),
					'contact_general_title'      => array( 'Card 4: title', 'text', 'General', 'Also the choice in the Subject list.' ),
					'contact_general_text'       => array( 'Card 4: text', 'text', 'Everything else.', '' ),
					'contact_form_heading'       => array( 'Form: heading', 'text', 'Send a message', '' ),
					'contact_label_name'         => array( 'Form: name label', 'text', 'Name', '' ),
					'contact_hint_name'          => array( 'Form: hint in the name box', 'text', 'Your name', '' ),
					'contact_label_email'        => array( 'Form: email label', 'text', 'Email', '' ),
					'contact_label_subject'      => array( 'Form: subject label', 'text', 'Subject', '' ),
					'contact_label_message'      => array( 'Form: message label', 'text', 'Message', '' ),
					'contact_hint_message'       => array( 'Form: hint in the message box', 'text', 'How can we help?', '' ),
					'contact_send'               => array( 'Form: button', 'text', 'Send Message', '' ),
					'contact_sent_heading'       => array( 'After sending: heading', 'text', 'Message sent', '' ),
					'contact_sent_thanks'        => array( 'After sending: thank you', 'text', 'Thanks for getting in touch. Your message is on its way to the Net Gain News team.', '' ),
					'contact_sent_reply'         => array( 'After sending: second sentence', 'text', 'We’ll reply to the email address you gave us.', '' ),
					'contact_again'              => array( 'After sending: button', 'text', 'Send another message', '' ),
					'contact_error_invalid'      => array( 'Problem: something is missing', 'text', 'Check that every field is filled in and that your email address is valid.', '' ),
					'contact_error_busy'         => array( 'Problem: too many messages', 'text', 'We’re receiving a lot of messages right now. Try again in a little while.', '' ),
					'contact_error_send'         => array( 'Problem: the message did not go', 'text', 'We couldn’t send your message. Try again in a moment.', '' ),
					'contact_error_reload'       => array( 'Problem: reload needed', 'text', 'We couldn’t send your message. Reload the page and try again.', '' ),
				),
			),
			'episodes'  => array(
				'title'  => 'Newscast list wording',
				'intro'  => '{count} and {date} are filled in automatically. The editor on this screen is not used by this page.',
				'fields' => array(
					'episodes_heading'      => array( 'Headline', 'text', 'All Newscasts', '' ),
					'episodes_count_one'    => array( 'Count: one newscast', 'text', '{count} newscast', '' ),
					'episodes_count_many'   => array( 'Count: several newscasts', 'text', '{count} newscasts', '' ),
					'episodes_order'        => array( 'Order note', 'text', 'Newest first', '' ),
					'episodes_updated'      => array( 'Date note', 'text', 'Updated {date}', '' ),
					'episodes_archive_one'  => array( 'Bottom line: one newscast', 'text', '{count} newscast in the archive', '' ),
					'episodes_archive_many' => array( 'Bottom line: several newscasts', 'text', '{count} newscasts in the archive', '' ),
				),
			),
			'index'     => array(
				'title'  => 'Index page wording',
				'intro'  => 'The figures and the company table are filled in automatically. {snapshot_time} is replaced by the market snapshot time set on the show. The editor on this screen is not used by this page.',
				'fields' => array(
					'index_eyebrow'       => array( 'Small label above the headline', 'text', 'Net Gain Edtech · Market Intelligence', '' ),
					'index_heading'       => array( 'Headline', 'text', 'The Net Gain Edtech Index', '' ),
					'index_intro'         => array( 'Paragraph under the headline', 'text', 'A portfolio of publicly traded education technology companies. This list of handpicked securities is our proxy for the financial health of the edtech sector. We report each business day on the movement of the index and watch for significant developments at the companies that make it up.', '' ),
					'index_pending'       => array( 'Shown while there are no figures', 'text', 'Index data is being compiled and will appear here shortly. Check back after {snapshot_time} on the next business day.', '' ),
					'index_stat_value'    => array( 'Box label: value', 'text', 'Index Value', '' ),
					'index_stat_today'    => array( 'Box label: today', 'text', 'Today', '' ),
					'index_stat_year'     => array( 'Box label: year to date', 'text', 'YTD', '' ),
					'index_stat_count'    => array( 'Box label: number of companies', 'text', 'Constituents', '' ),
					'index_stat_asof'     => array( 'Box label: date', 'text', 'As of', '' ),
					'index_snapshot'      => array( 'Note under the date', 'text', 'Market snapshot taken each business day at {snapshot_time}', '' ),
					'index_table_heading' => array( 'Table heading', 'text', 'Index Constituents', '' ),
					'index_table_count'   => array( 'Note beside the table heading', 'text', 'Showing all {count}', '' ),
					'index_col_ticker'    => array( 'Column: ticker', 'text', 'Ticker', '' ),
					'index_col_company'   => array( 'Column: company', 'text', 'Company', '' ),
					'index_col_country'   => array( 'Column: country', 'text', 'Country', '' ),
					'index_col_segment'   => array( 'Column: segment', 'text', 'Segment', '' ),
					'index_col_price'     => array( 'Column: price', 'text', 'Price', '' ),
					'index_col_day'       => array( 'Column: day', 'text', 'Day', '' ),
					'index_col_year'      => array( 'Column: year to date', 'text', 'YTD', '' ),
					'index_about_heading' => array( 'About the index: heading', 'text', 'About the Index', '' ),
					'index_about_first'   => array( 'About the index: first paragraph', 'text', 'The Net Gain Edtech Index is a proprietary, unmanaged equal-weighted portfolio of publicly traded companies with significant exposure to the education technology sector. It is intended as an editorial reference tool to illustrate sector-wide trends, not as a financial product or investment vehicle.', '' ),
					'index_about_second'  => array( 'About the index: second paragraph', 'text', 'Constituents are reviewed quarterly based on revenue exposure to the edtech sector, market capitalization, and liquidity, and may change over time. Companies may be acquired, delisted or otherwise exit the market between quarterly rebalances.', '' ),
					'index_about_third'   => array( 'About the index: last line', 'rich', 'Index performance is reviewed daily on <a href="/edtech/">Net Gain Edtech</a>.', '' ),
				),
			),
			'subscribe' => array(
				'title'  => 'Subscribe page wording',
				'intro'  => 'The podcast app links are set under Net Gain Studio > Site wording. The editor on this screen is not used by this page.',
				'fields' => array(
					'subscribe_eyebrow' => array( 'Small label above the headline', 'text', 'Net Gain Edtech Newsletter', '' ),
					'subscribe_heading' => array( 'Headline', 'text', 'Stay ahead of the edtech market.', '' ),
					'subscribe_intro'   => array( 'Paragraph under the headline', 'text', 'A weekly digest of the week’s episodes — funding rounds, policy shifts, market data, and technology decisions — delivered every Monday morning.', '' ),
					'subscribe_hint'    => array( 'Hint in the email box', 'text', 'Your work email', '' ),
					'subscribe_button'  => array( 'Button', 'text', 'Subscribe Free', 'An arrow is added after it.' ),
					'subscribe_fine'    => array( 'Small print', 'rich', 'We send once a week. No spam. Unsubscribe anytime.<br>Your email is stored by our mailing list provider and never sold.', 'Only state what is true of the mailing list.' ),
					'subscribe_apps'    => array( 'Heading above the podcast app links', 'text', 'Or listen on your podcast player', '' ),
				),
			),
			'welcome'   => array(
				'title'  => 'Welcome page wording',
				'intro'  => 'The page new subscribers land on. The editor on this screen is not used by this page.',
				'fields' => array(
					'welcome_heading'       => array( 'Headline', 'text', 'You’re subscribed.', '' ),
					'welcome_ask_heading'   => array( 'Questions: heading', 'text', 'Help us know our audience.', '' ),
					'welcome_ask_text'      => array( 'Questions: sentence', 'text', 'Optional — takes 30 seconds. Helps us cover the stories that matter most to readers like you.', '' ),
					'welcome_email_label'   => array( 'Email label', 'text', 'Your email address', 'Only shown if the address was not carried over from signup.' ),
					'welcome_email_hint'    => array( 'Hint in the email box', 'text', 'The address you just subscribed with', '' ),
					'welcome_first_label'   => array( 'First name label', 'text', 'First name', '' ),
					'welcome_last_label'    => array( 'Last name label', 'text', 'Last name', '' ),
					'welcome_org_label'     => array( 'Organization label', 'text', 'Organization', '' ),
					'welcome_org_hint'      => array( 'Hint in the organization box', 'text', 'School, district, company or institution', '' ),
					'welcome_job_label'     => array( 'Job title label', 'text', 'Job title', '' ),
					'welcome_job_hint'      => array( 'Hint in the job title box', 'text', 'e.g. Director of Technology', '' ),
					'welcome_save'          => array( 'Save button', 'text', 'Save', 'An arrow is added after it.' ),
					'welcome_privacy'       => array( 'Privacy note under the form', 'text', 'Your answers are saved to your subscriber profile with our mailing list provider. They are never sold or shared with third parties.', 'Only state what is true of the mailing list.' ),
					'welcome_saved'         => array( 'Message from the mailing list once saved', 'text', 'Thank you. Your answers are saved.', '' ),
					'welcome_need_email'    => array( 'Problem: no email address', 'text', 'Please enter the email address you subscribed with.', '' ),
					'welcome_need_answer'   => array( 'Problem: nothing filled in', 'text', 'Add at least one answer, or skip this step.', '' ),
					'welcome_done_heading'  => array( 'After saving: heading', 'text', 'Thanks, info saved.', '' ),
					'welcome_done_button'   => array( 'After saving: button', 'text', 'Go to Net Gain Edtech', 'An arrow is added after it.' ),
				),
			),
			'topics'    => array(
				'title'  => 'Topics pages wording',
				'intro'  => 'The introductions on the topics list and on each topic. {show}, {topic}, {count} and {date} are filled in automatically. The editor on this screen is not used.',
				'fields' => array(
					'topics_heading' => array( 'Topics list: headline', 'text', 'Topics', '' ),
					'topics_intro'   => array( 'Topics list: paragraph', 'text', 'The companies, organizations, places and issues {show} covers in K‑12 education technology, security and policy. Pick one to see every newscast that covered it, newest first, with what we reported each time.', '' ),
					'topics_summary' => array( 'One topic: opening sentence', 'text', '{topic} has come up in {count} of {show} since {date}.', 'Used when the topic has no description of its own.' ),
					'topics_links'   => array( 'One topic: second sentence', 'text', 'Each entry below links to the full newscast, with its transcript and source stories.', '' ),
				),
			),
		);
	}

	/** Flat key => definition; 'page' is the page the field belongs to, or '' for shared wording. */
	public static function fields() {
		static $out = null;
		if ( null === $out ) {
			$out = array();
			foreach ( self::shared_sections() as $section ) {
				$out += self::define_fields( $section['fields'], '' );
			}
			foreach ( self::page_sections() as $page => $section ) {
				$out += self::define_fields( $section['fields'], $page );
			}
		}
		return $out;
	}

	private static function define_fields( array $fields, $page ) {
		$out = array();
		foreach ( $fields as $key => $def ) {
			$out[ $key ] = array(
				'label'   => $def[0],
				'type'    => $def[1],
				'default' => $def[2],
				'help'    => $def[3],
				'page'    => $page,
			);
		}
		return $out;
	}

	/** The definitions for one page, or for the shared screen when $page is ''. */
	public static function fields_for( $page ) {
		return array_filter(
			self::fields(),
			static function ( $def ) use ( $page ) {
				return $def['page'] === $page;
			}
		);
	}

	/** Pure: which page's wording a page carries, or ''. The templates are chosen by page slug, so this is too. */
	public static function page_group( $slug, $is_front ) {
		if ( $is_front ) {
			return 'home';
		}
		$slugs = array(
			'edtech'    => 'edtech',
			'about'     => 'about',
			'contact'   => 'contact',
			'episodes'  => 'episodes',
			'index'     => 'index',
			'subscribe' => 'subscribe',
			'welcome'   => 'welcome',
			'topics'    => 'topics',
		);
		return isset( $slugs[ $slug ] ) ? $slugs[ $slug ] : '';
	}

	/** Pure: the saved wording for a key, or the standard one when nothing usable is saved. */
	public static function pick( $saved, $key, $standard ) {
		if ( is_array( $saved ) && isset( $saved[ $key ] ) && is_string( $saved[ $key ] ) && '' !== trim( $saved[ $key ] ) ) {
			return $saved[ $key ];
		}
		return $standard;
	}

	/**
	 * Pure: what to store from a submitted form: only known keys, and only wording that differs from the standard.
	 * $clean( value, type ) sanitizes; it is not run on wording that is already the standard, so that stays unstored.
	 */
	public static function to_store( array $submitted, array $fields, $clean = null ) {
		$store = array();
		foreach ( $fields as $key => $def ) {
			if ( ! isset( $submitted[ $key ] ) || ! is_string( $submitted[ $key ] ) ) {
				continue;
			}
			$value = trim( $submitted[ $key ] );
			if ( '' === $value || $value === $def['default'] ) {
				continue;
			}
			if ( $clean ) {
				$value = trim( (string) call_user_func( $clean, $value, $def['type'] ) );
				if ( '' === $value || $value === $def['default'] ) {
					continue;
				}
			}
			$store[ $key ] = $value;
		}
		return $store;
	}

	/** The wording for one key, unescaped. $fallback is returned for a key this class does not know. */
	public static function get( $key, $fallback = '', $post_id = 0 ) {
		$fields = self::fields();
		if ( ! isset( $fields[ $key ] ) ) {
			return $fallback;
		}
		if ( '' === $fields[ $key ]['page'] ) {
			$saved = get_option( self::OPTION, array() );
		} else {
			$post_id = $post_id ? (int) $post_id : (int) get_queried_object_id();
			$saved   = $post_id ? get_post_meta( $post_id, self::META_KEY, true ) : array();
		}
		return self::pick( $saved, $key, $fields[ $key ]['default'] );
	}

	/* ----------------------------------------------------------------- WordPress wiring */

	public static function register() {
		add_action( 'admin_menu', array( __CLASS__, 'add_menu' ), 20 );
		add_action( 'admin_post_' . self::ACTION, array( __CLASS__, 'save_shared' ) );
		add_action( 'add_meta_boxes_page', array( __CLASS__, 'add_meta_box' ) );
		add_action( 'save_post_page', array( __CLASS__, 'save_page' ), 10, 2 );
	}

	public static function clean( $value, $type ) {
		if ( 'url' === $type ) {
			return esc_url_raw( $value );
		}
		return 'rich' === $type ? wp_kses_post( $value ) : sanitize_text_field( $value );
	}

	private static function submitted() {
		return isset( $_POST['ng_wording'] ) && is_array( $_POST['ng_wording'] ) ? wp_unslash( $_POST['ng_wording'] ) : array(); // phpcs:ignore WordPress.Security
	}

	public static function add_menu() {
		add_submenu_page( self::PARENT, 'Site wording', 'Site wording', self::CAPABILITY, self::MENU_SLUG, array( __CLASS__, 'render_screen' ) );
	}

	public static function save_shared() {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			wp_die( 'You are not allowed to do that.' );
		}
		check_admin_referer( self::ACTION );
		update_option( self::OPTION, self::to_store( self::submitted(), self::fields_for( '' ), array( __CLASS__, 'clean' ) ) );
		wp_safe_redirect( add_query_arg( array( 'page' => self::MENU_SLUG, 'updated' => '1' ), admin_url( 'admin.php' ) ) );
		exit;
	}

	public static function render_screen() {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			return;
		}
		$saved = get_option( self::OPTION, array() );
		?>
		<div class="wrap">
			<h1>Site wording</h1>
			<?php if ( isset( $_GET['updated'] ) ) : // phpcs:ignore WordPress.Security.NonceVerification ?>
				<div class="notice notice-success is-dismissible"><p>Saved.</p></div>
			<?php endif; ?>
			<p style="max-width:760px">Wording shared between pages. Wording that belongs to one page is edited on that page (Pages, then the page). Each box shows what the site says now; empty a box and save to go back to the standard wording.</p>
			<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>">
				<input type="hidden" name="action" value="<?php echo esc_attr( self::ACTION ); ?>">
				<?php wp_nonce_field( self::ACTION ); ?>
				<?php self::render_styles(); ?>
				<?php foreach ( self::shared_sections() as $section ) : ?>
					<div class="ng-sw-sec">
						<h2><?php echo esc_html( $section['title'] ); ?></h2>
						<?php if ( '' !== $section['intro'] ) : ?><p><?php echo esc_html( $section['intro'] ); ?></p><?php endif; ?>
						<?php self::render_fields( array_keys( $section['fields'] ), $saved ); ?>
					</div>
				<?php endforeach; ?>
				<?php submit_button( 'Save wording' ); ?>
			</form>
		</div>
		<?php
	}

	private static function render_styles() {
		?>
		<style>
			.ng-sw-sec{margin:20px 0 0;padding-top:12px;border-top:1px solid #dcdcde;max-width:760px}
			.ng-sw-sec>p{margin:0 0 12px;color:#50575e}
			.ng-sw-f{margin:0 0 14px;max-width:760px}
			.ng-sw-f label{display:block;font-weight:600;margin-bottom:4px}
			.ng-sw-f input[type=text],.ng-sw-f textarea{width:100%}
			.ng-sw-h{margin:3px 0 0;color:#50575e;font-size:12.5px;line-height:1.45}
			.ng-sw-std{margin:2px 0 0;color:#787c82;font-size:12px;overflow-wrap:anywhere}
		</style>
		<?php
	}

	private static function render_fields( array $keys, $saved ) {
		$fields = self::fields();
		foreach ( $keys as $key ) {
			$def   = $fields[ $key ];
			$id    = 'ng-sw-' . $key;
			$value = self::pick( $saved, $key, $def['default'] );
			?>
			<div class="ng-sw-f">
				<label for="<?php echo esc_attr( $id ); ?>"><?php echo esc_html( $def['label'] ); ?></label>
				<?php if ( 'rich' === $def['type'] || ( 'text' === $def['type'] && strlen( $def['default'] ) > 80 ) ) : ?>
					<textarea id="<?php echo esc_attr( $id ); ?>" name="ng_wording[<?php echo esc_attr( $key ); ?>]" rows="3"><?php echo esc_textarea( $value ); ?></textarea>
				<?php else : ?>
					<input type="text" id="<?php echo esc_attr( $id ); ?>" name="ng_wording[<?php echo esc_attr( $key ); ?>]" value="<?php echo esc_attr( $value ); ?>">
				<?php endif; ?>
				<?php if ( '' !== $def['help'] ) : ?><p class="ng-sw-h"><?php echo esc_html( $def['help'] ); ?></p><?php endif; ?>
				<?php if ( $value !== $def['default'] ) : ?><p class="ng-sw-std">Standard wording: <?php echo esc_html( $def['default'] ); ?></p><?php endif; ?>
			</div>
			<?php
		}
	}

	/** The page group of a page being edited, or ''. */
	private static function group_of( $post ) {
		$is_front = 'page' === get_option( 'show_on_front' ) && (int) get_option( 'page_on_front' ) === (int) $post->ID;
		return self::page_group( $post->post_name, $is_front );
	}

	public static function add_meta_box( $post ) {
		$group = self::group_of( $post );
		if ( '' === $group ) {
			return;
		}
		$sections = self::page_sections();
		add_meta_box( 'ng-page-wording', $sections[ $group ]['title'], array( __CLASS__, 'render_meta_box' ), 'page', 'normal', 'high' );
	}

	public static function render_meta_box( $post ) {
		$group    = self::group_of( $post );
		$sections = self::page_sections();
		if ( '' === $group ) {
			return;
		}
		wp_nonce_field( 'ng_page_wording_' . $post->ID, self::NONCE );
		self::render_styles();
		?>
		<p style="max-width:760px"><?php echo esc_html( $sections[ $group ]['intro'] ); ?></p>
		<p style="max-width:760px">Each box shows what the page says now. Empty a box and press Update to go back to the standard wording. The header, footer and other shared wording are under Net Gain Studio, then Site wording.</p>
		<?php
		self::render_fields( array_keys( $sections[ $group ]['fields'] ), get_post_meta( $post->ID, self::META_KEY, true ) );
	}

	public static function save_page( $post_id, $post ) {
		if ( defined( 'DOING_AUTOSAVE' ) && DOING_AUTOSAVE ) {
			return;
		}
		if ( ! isset( $_POST[ self::NONCE ] ) || ! wp_verify_nonce( sanitize_text_field( wp_unslash( $_POST[ self::NONCE ] ) ), 'ng_page_wording_' . $post_id ) ) {
			return;
		}
		if ( ! current_user_can( 'edit_post', $post_id ) ) {
			return;
		}
		// A slug changed in this same save must not file the boxes under the wrong page.
		$submitted = self::submitted();
		$fields    = array_intersect_key( self::fields(), $submitted );
		$group     = $fields ? reset( $fields )['page'] : '';
		if ( '' === $group ) {
			return;
		}
		$store = self::to_store( $submitted, self::fields_for( $group ), array( __CLASS__, 'clean' ) );
		if ( $store ) {
			update_post_meta( $post_id, self::META_KEY, wp_slash( $store ) );
		} else {
			delete_post_meta( $post_id, self::META_KEY );
		}
	}
}
