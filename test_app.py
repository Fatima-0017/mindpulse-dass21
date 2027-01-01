"""Run with: python -m unittest"""
import os
import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from core_engine import calculate_scores, check_reliable_change

APP = str(Path(__file__).with_name("app.py"))


def button(at, label):
    return next(b for b in at.button if label in b.label)


class ScoringTests(unittest.TestCase):
    def test_item_21_alone_offers_support(self):
        for answer, expected in [(0, False), (1, False), (2, True), (3, True)]:
            result = calculate_scores([0] * 20 + [answer])
            self.assertEqual(result["crisis_alert"], expected)
            self.assertEqual(result["crisis_resources"] is not None, expected)

    def test_severe_score_still_offers_support(self):
        result = calculate_scores([3] * 20 + [0])
        self.assertIn("severe distress", result["crisis_resources"]["message"])

    def test_change_needs_eight_points(self):
        before = {"Depression": 10, "Anxiety": 10, "Stress": 10}

        def notes(depression):
            return check_reliable_change({**before, "Depression": depression}, before)["notes"][0]

        self.assertIn("No meaningful change", notes(16))
        self.assertIn("went up", notes(18))
        self.assertIn("went down", notes(2))


class WelcomeTests(unittest.TestCase):
    def test_nickname_is_required(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        button(at, "Start").click().run()
        self.assertEqual(at.session_state.page, "welcome")
        self.assertEqual(at.error[0].value, "Enter a nickname first.")


class QuizTests(unittest.TestCase):
    def setUp(self):
        # The app writes its database to the working directory, so use a throwaway one.
        self.addCleanup(os.chdir, os.getcwd())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.chdir(tmp.name)
        self.at = AppTest.from_file(APP, default_timeout=60).run()
        self.at.text_input[0].set_value("tester")
        button(self.at, "Start").click().run()

    def test_question_must_be_answered(self):
        self.assertIsNone(self.at.radio[0].value)
        self.assertTrue(button(self.at, "Next").disabled)
        self.at.radio[0].set_value(0).run()
        self.assertFalse(button(self.at, "Next").disabled)

    def test_previous_keeps_the_answer(self):
        self.at.radio[0].set_value(1).run()
        button(self.at, "Next").click().run()
        self.at.radio[0].set_value(3).run()
        button(self.at, "Previous").click().run()
        self.assertEqual(self.at.radio[0].value, 1)
        button(self.at, "Next").click().run()
        self.assertEqual(self.at.radio[0].value, 3)

    def test_full_check_in_shows_support_and_retake_starts_blank(self):
        for i in range(21):
            self.at.radio[0].set_value(3 if i == 20 else 0).run()
            button(self.at, "Continue" if i == 20 else "Next").click().run()
        button(self.at, "See my results").click().run()
        self.assertFalse(self.at.exception)
        self.assertEqual(self.at.session_state.latest_result["score_data"]["scores"]["Depression"], 6)
        self.assertTrue(any("0311-7786264" in h.proto.body for h in self.at.get("html")))
        self.assertIn("You don't have to handle this alone", [h.value for h in self.at.header])
        button(self.at, "New check-in").click().run()
        self.assertIsNone(self.at.radio[0].value)


if __name__ == "__main__":
    unittest.main()
