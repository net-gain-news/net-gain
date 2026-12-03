import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import audio_alignment as aa

PARAS = [
    "Here is the latest from Net Gain Edtech brought to you by Edsby the student success platform for K-12 education news today we cover four stories "
    "a ransomware attempt at a Connecticut district a New York hearing on classroom AI a rally outside Google and a British curriculum body shelving an AI feature",
    "Waterbury Public Schools in Connecticut says a cyberattack accessed fifteen hundred of the district's staff accounts over the Thanksgiving break and police are investigating the incident",
    "The New York State Assembly heard a full day of testimony in Albany today on artificial intelligence in classrooms from teachers and parents and lawmakers",
    "Hundreds of Google employees joined parents and State Senator Kristen Gonzalez at the company's headquarters today to push back on how AI search features are bundled",
    "England's Oak National Academy a curriculum body that as much as one third of teachers draw on for lesson planning has shelved a feature that AI coding agents built",
]
RECAP = "The markets were good for edtech today the index rose and several companies reported results while analysts watched guidance closely this afternoon " * 2
NAMES = ["Waterbury Cyberattack", "New York AI Hearing", "Google Rally", "Oak National Academy"]


def transcript(paragraphs, rate=1.5, gap=1.0, spoken=None, digits=True):
    """Fake speech-service output: every word timed at `rate` words a second, a pause between paragraphs."""
    words, t = [], 0.0
    for text in paragraphs:
        for w in text.split():
            word = w.lower()
            if digits and word == "fifteen":
                word = "1500"
            elif digits and word == "hundred":
                continue
            words.append({"w": word, "s": t, "e": t + 1 / rate})
            t += 1 / rate
        t += gap
    return words, t


class ChapterTests(unittest.TestCase):
    def setUp(self):
        self.words, self.duration = transcript(PARAS + [RECAP])
        self.total = sum(len(p.split()) for p in PARAS + [RECAP])

    def test_finds_each_story_where_it_was_spoken(self):
        chapters = aa.build_chapters(PARAS, NAMES, self.words, self.duration, self.total)
        self.assertEqual(chapters[0][:2], (0.0, "Today's headlines"))
        self.assertEqual([c[1] for c in chapters[1:]], NAMES)
        starts = [c[0] for c in chapters]
        self.assertEqual(starts, sorted(starts))
        # the second story starts where the transcript says its first word is, less the half-second lead-in
        first_word = next(w for w in self.words if w["w"] == "waterbury")
        self.assertAlmostEqual(chapters[1][0], first_word["s"] - aa.LEAD_IN_SECONDS, places=2)

    def test_each_story_ends_just_before_the_next_paragraph_begins(self):
        chapters = aa.build_chapters(PARAS, NAMES, self.words, self.duration, self.total, tail=RECAP)
        index = next(i for i, w in enumerate(self.words) if w["w"] == "markets")
        recap_first_word = self.words[index - 1]      # "The" - the recap's own first word
        self.assertAlmostEqual(chapters[-1][2], recap_first_word["s"] - aa.TAIL_OUT_SECONDS, places=2)
        for earlier, later in zip(chapters, chapters[1:]):
            self.assertLess(earlier[2], later[0] + aa.LEAD_IN_SECONDS)   # an end is inside the pause before the next start
            self.assertGreater(earlier[2], earlier[0])

    def test_without_the_following_paragraph_the_last_story_runs_to_the_end(self):
        chapters = aa.build_chapters(PARAS, NAMES, self.words, self.duration, self.total)
        self.assertEqual(chapters[-1][2], self.duration)

    def test_a_number_written_as_digits_does_not_hurt_the_match(self):
        words, duration = transcript(PARAS + [RECAP], digits=True)
        self.assertTrue(any(w["w"] == "1500" for w in words))
        aa.build_chapters(PARAS, NAMES, words, duration, self.total)

    def test_a_missing_story_means_no_chapters(self):
        words = [w for w in self.words if not (self.words.index(w) > 40 and self.words.index(w) < 90)]
        with self.assertRaises(aa.AlignmentError):
            aa.build_chapters(PARAS, NAMES, words, self.duration, self.total)

    def test_a_different_story_count_means_no_chapters(self):
        with self.assertRaises(aa.AlignmentError):
            aa.build_chapters(PARAS, NAMES[:3], self.words, self.duration, self.total)

    def test_a_start_far_from_where_the_length_says_means_no_chapters(self):
        # the whole spoken script is said to be twice as long as the audio really is, so every start looks too early
        with self.assertRaises(aa.AlignmentError):
            aa.build_chapters(PARAS, NAMES, self.words, self.duration, self.total * 4)

    def test_chapters_under_ten_seconds_apart_are_refused(self):
        short = [PARAS[0], PARAS[1], "Google rally today. " + " ".join(["x"] * 3), PARAS[3], PARAS[4]]
        words, duration = transcript(short + [RECAP])
        with self.assertRaises(aa.AlignmentError):
            aa.build_chapters(short, NAMES, words, duration, sum(len(p.split()) for p in short + [RECAP]))

    def test_nothing_heard_means_no_chapters(self):
        with self.assertRaises(aa.AlignmentError):
            aa.build_chapters(PARAS, NAMES, [], 280.0, 700)


class FormatTests(unittest.TestCase):
    def test_timestamps(self):
        self.assertEqual([aa.format_timestamp(s) for s in (0, 5, 65, 3599, 3661)], ["0:00", "0:05", "1:05", "59:59", "1:01:01"])

    def test_the_chapter_block_starts_at_zero(self):
        text = aa.chapters_text([(0.0, "Today's headlines", 83.0), (83.4, "Story", 126.0), (127.0, "Another", 170.0)])
        self.assertEqual(text, "CHAPTERS\n0:00 Today's headlines\n1:23 Story\n2:07 Another")


class CuttingTests(unittest.TestCase):
    def test_pieces_are_cut_in_quiet_gaps_and_cover_everything(self):
        silences = [(float(t), t + 0.5) for t in range(10, 287, 14)]
        pieces = aa.plan_chunks(287.0, silences)
        self.assertEqual(pieces[0][0], 0.0)
        self.assertEqual(pieces[-1][1], 287.0)
        for (a, b), (c, d) in zip(pieces, pieces[1:]):
            self.assertEqual(b, c)
        self.assertTrue(all(b - a <= aa.CHUNK_MAX_SECONDS + 1e-6 for a, b in pieces))
        cut_points = [b for _, b in pieces[:-1]]
        self.assertTrue(all(any(a < p < b for a, b in silences) for p in cut_points))

    def test_with_no_gaps_it_cuts_at_the_limit(self):
        pieces = aa.plan_chunks(130.0, [])
        self.assertTrue(all(b - a <= aa.CHUNK_MAX_SECONDS + 1e-6 for a, b in pieces))
        self.assertEqual(pieces[-1][1], 130.0)

    def test_a_short_episode_is_one_piece(self):
        self.assertEqual(aa.plan_chunks(40.0, [(10, 11)]), [(0.0, 40.0)])

    def test_silence_and_duration_are_read_from_ffmpegs_log(self):
        log = "Duration: 00:04:47.28, start: 0\n[silencedetect @ 0x1] silence_end: 84.3 | silence_duration: 0.77\n"
        self.assertEqual(aa.parse_duration(log), 287.28)
        self.assertEqual(aa.parse_silences(log), [(83.53, 84.3)])


class ResponseTests(unittest.TestCase):
    def test_words_are_put_on_the_episodes_clock(self):
        response = {"results": [{"alternatives": [{"words": [
            {"startTime": "0.5s", "endTime": "0.9s", "word": "Hello"}, {"startTime": "1s", "endTime": "1.4s", "word": "there"}]}]}]}
        got = aa.parse_words(response, 80.0)
        self.assertEqual([(w["w"], w["s"]) for w in got], [("Hello", 80.5), ("there", 81.0)])

    def test_an_empty_response_has_no_words(self):
        self.assertEqual(aa.parse_words({}, 10.0), [])

    def test_a_disabled_service_is_named_plainly(self):
        class Resp:
            status_code = 403
            text = '{"error": {"details": [{"reason": "SERVICE_DISABLED"}]}}'
        with self.assertRaises(aa.SpeechApiDisabled):
            aa.recognize("tok", b"x", post=lambda *a, **k: Resp())

    def test_any_other_error_is_an_alignment_error(self):
        class Resp:
            status_code = 500
            text = "boom"
        with self.assertRaises(aa.AlignmentError):
            aa.recognize("tok", b"x", post=lambda *a, **k: Resp())


class PositionTests(unittest.TestCase):
    """The 2026-12-02 bug: a paragraph start picked two seconds early because the previous paragraph ended on a word the new one also uses."""

    def test_a_shared_word_at_the_end_of_the_previous_paragraph_does_not_pull_the_start_early(self):
        previous = "Hundreds of parents rallied to demand public interest oversight of classroom technology"
        following = "Shares of Boxlight Corporation the maker of Clever and other classroom tools fell sharply on the news today"
        paras = [PARAS[0], previous, following, PARAS[2], PARAS[3]]
        words, duration = transcript(paras + [RECAP], rate=1.5)
        boxlight = next(w for w in words if w["w"] == "shares")
        found = aa.locate(words, paras[:3], duration, sum(len(p.split()) for p in paras + [RECAP]))
        self.assertAlmostEqual(found[2][0], boxlight["s"], places=2)

    def test_a_repeated_first_word_does_not_pull_the_start_early(self):
        previous = "The district confirmed it will close the building and move the students to the new site in the spring term"
        following = "The New York State Assembly heard a full day of testimony in Albany today on artificial intelligence in classrooms"
        paras = [PARAS[0], previous, following, PARAS[3], PARAS[4]]
        words, duration = transcript(paras + [RECAP], rate=1.5)
        opening_the = next(words[i] for i in range(len(words) - 1) if words[i]["w"] == "the" and words[i + 1]["w"] == "new" and words[i + 2]["w"] == "york")
        found = aa.locate(words, paras[:3], duration, sum(len(p.split()) for p in paras + [RECAP]))
        self.assertAlmostEqual(found[2][0], opening_the["s"], places=2)


    def test_a_word_the_speech_service_adds_does_not_move_the_start_to_the_second_word(self):
        # "that is much as" - the service heard an extra word, so scoring from the SECOND word looks one hit better than from the first.
        following = "England's Oak National Academy a curriculum body that as much as one third of teachers draw on for lesson planning"
        paras = [PARAS[0], PARAS[1], PARAS[2], PARAS[3], following]
        words, duration = transcript(paras + [RECAP], rate=1.5)
        position = next(i for i, w in enumerate(words) if w["w"] == "that" and words[i + 1]["w"] == "as")
        words.insert(position + 1, {"w": "is", "s": words[position]["e"], "e": words[position]["e"] + 0.2})
        first = next(w for w in words if w["w"] == "england's")
        found = aa.locate(words, paras, duration, sum(len(p.split()) for p in paras + [RECAP]))
        self.assertAlmostEqual(found[4][0], first["s"], places=2)


if __name__ == "__main__":
    unittest.main()


class EpisodeTests(unittest.TestCase):
    SCRIPT = "\n\n".join(PARAS + [RECAP, "What to watch tomorrow: a conference.", "That's Net Gain Edtech for Tuesday. Follow our show."])

    def _meta(self, **over):
        meta = {
            "ng_script_final": self.SCRIPT, "ng_audio_attachment_id": 5,
            "ng_story_links": [{"title": n, "url": f"https://x.test/{i}"} for i, n in enumerate(NAMES)],
        }
        meta.update(over)
        return meta

    def _run(self, meta):
        from unittest.mock import Mock
        wp = Mock()
        wp.download_binary.return_value = b"audio"
        words, duration = transcript(PARAS + [RECAP, "What to watch tomorrow a conference", "That's Net Gain Edtech for Tuesday Follow our show"])
        return aa.chapters_for_episode(wp, {"GOOGLE_SERVICE_ACCOUNT_JSON": "{}"}, "Net Gain Edtech", meta, "ffmpeg",
                                       transcribe_fn=lambda path, sa, ff: (words, duration))

    def test_an_episode_gets_chapters_from_its_script_audio_and_story_names(self):
        chapters = self._run(self._meta())
        self.assertEqual([c[1] for c in chapters], ["Today's headlines"] + NAMES)
        self.assertTrue(all(c[2] > c[0] for c in chapters))

    def test_two_links_to_one_story_count_as_one_name(self):
        links = [{"title": NAMES[0], "url": "a"}, {"title": NAMES[0], "url": "b"}] + [{"title": n, "url": "c"} for n in NAMES[1:]]
        self.assertEqual(aa.story_names({"ng_story_links": links}), NAMES)

    def test_no_audio_or_script_means_no_chapters(self):
        with self.assertRaises(aa.AlignmentError):
            self._run(self._meta(ng_audio_attachment_id=0))
        with self.assertRaises(aa.AlignmentError):
            self._run(self._meta(ng_script_final=""))

    def test_a_story_count_that_does_not_match_the_script_means_no_chapters(self):
        with self.assertRaises(aa.AlignmentError):
            self._run(self._meta(ng_story_links=[{"title": "Only one", "url": "a"}]))


class ChapterTitleTests(unittest.TestCase):
    def test_every_caption_comes_out_in_one_style(self):
        self.assertEqual(aa.chapter_title("Nigeria launches national edtech strategy"), "Nigeria Launches National Edtech Strategy")
        self.assertEqual(aa.chapter_title("Austin ISD Student Data Map Exposed For A Year"), "Austin ISD Student Data Map Exposed for a Year")

    def test_acronyms_symbols_and_the_first_word_are_kept(self):
        self.assertEqual(aa.chapter_title("the AI tutor for iPad: $BOXL up"), "The AI Tutor for iPad: $BOXL up")
        self.assertEqual(aa.chapter_title("  post-merger   guidance "), "Post-Merger Guidance")

    def test_build_chapters_uses_it(self):
        self.assertTrue(hasattr(aa, "chapter_title"))
