"""Run with: python -m unittest"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import storage
from core_engine import SUBSCALE_TIPS, calculate_scores, check_reliable_change
from tips import TIPS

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


class TipTests(unittest.TestCase):
    def test_every_result_has_an_activity(self):
        self.assertEqual(set(TIPS), set(SUBSCALE_TIPS))


def page_text(at):
    return " ".join(m.value for m in at.markdown)


def create_account(at, name, password="correct horse"):
    at.text_input(key="create_account_name").set_value(name)
    at.text_input(key="create_account_password").set_value(password)
    button(at, "Create account").click().run()


def sign_in(at, name, password="correct horse"):
    at.text_input(key="sign_in_name").set_value(name)
    at.text_input(key="sign_in_password").set_value(password)
    button(at, "Sign in").click().run()


def complete_check_in(at, last_answer=0):
    for i in range(21):
        at.radio[0].set_value(last_answer if i == 20 else 0).run()
        button(at, "Continue" if i == 20 else "Next").click().run()
    button(at, "See my results").click().run()


class DatabaseTestCase(unittest.TestCase):
    """Uses TEST_DATABASE_URL if set (it is wiped), otherwise a throwaway SQLite file."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp.name}/test.db"
        env = mock.patch.dict(os.environ, {"DATABASE_URL": url})
        env.start()
        self.addCleanup(env.stop)
        engine = storage.get_engine()
        self.addCleanup(storage._engine_for.cache_clear)
        self.addCleanup(engine.dispose)
        storage.metadata.drop_all(engine)
        storage.metadata.create_all(engine)

    def assert_support_shown(self, at):
        self.assertTrue(any("0311-7786264" in h.proto.body for h in at.get("html")))
        self.assertIn("You don't have to handle this alone", [h.value for h in at.header])

    def open_app(self):
        return AppTest.from_file(APP, default_timeout=60).run()


class AccountTests(DatabaseTestCase):
    def test_wrong_password_and_unknown_nickname_get_the_same_message(self):
        storage.create_account("Ana", "correct horse")
        self.assertEqual(storage.sign_in(" ana ", "correct horse")["username"], "ana")
        messages = set()
        for name in ("ana", "nobody"):
            with self.assertRaises(storage.AccountError) as caught:
                storage.sign_in(name, "wrong password")
            messages.add(str(caught.exception))
        self.assertEqual(len(messages), 1)

    def test_nickname_cannot_be_claimed_twice(self):
        storage.create_account("ana", "correct horse")
        with self.assertRaisesRegex(storage.AccountError, "taken"):
            storage.create_account("ANA", "another password")

    def test_short_password_is_refused(self):
        with self.assertRaisesRegex(storage.AccountError, "password"):
            storage.create_account("ana", "short")

    def test_password_is_not_stored(self):
        storage.create_account("ana", "correct horse")
        with storage.get_engine().connect() as conn:
            self.assertNotIn("correct horse", str(conn.execute(storage.accounts.select()).all()))

    def test_repeated_wrong_passwords_lock_the_account_for_a_while(self):
        storage.create_account("ana", "correct horse")
        for _ in range(storage.MAX_FAILED_SIGN_INS):
            with self.assertRaisesRegex(storage.AccountError, "match"):
                storage.sign_in("ana", "wrong password")
        with self.assertRaisesRegex(storage.AccountError, "15 minutes"):
            storage.sign_in("ana", "correct horse")
        later = storage.time.time() + storage.LOCKOUT_SECONDS + 1
        with mock.patch("storage.time.time", return_value=later):
            with self.assertRaisesRegex(storage.AccountError, "match"):
                storage.sign_in("ana", "wrong password")
            storage.sign_in("ana", "correct horse")

    def test_hosted_database_urls_get_a_driver(self):
        for url in ("postgres://u:p@h/d", "postgresql://u:p@h/d"):
            with mock.patch.dict(os.environ, {"DATABASE_URL": url}):
                self.assertEqual(storage.database_url(), "postgresql+psycopg2://u:p@h/d")


class HistoryTests(DatabaseTestCase):
    def test_history_needs_the_right_password(self):
        ana = self.open_app()
        create_account(ana, "ana")
        button(ana, "Start").click().run()
        complete_check_in(ana)
        button(ana, "Sign out").click().run()
        sign_in(ana, "ana")
        button(ana, "my history").click().run()
        self.assertIn("one check-in so far", page_text(ana))

        other = self.open_app()
        sign_in(other, "ana", "guessing it")
        self.assertIn("don't match", other.error[0].value)
        self.assertFalse([b for b in other.button if "my history" in b.label])

        # Another account sees none of it, and Ana sees it again in a new session.
        create_account(other, "ben")
        button(other, "my history").click().run()
        self.assertIn("no check-ins yet", page_text(other))
        again = self.open_app()
        sign_in(again, "ana")
        button(again, "my history").click().run()
        self.assertIn("one check-in so far", page_text(again))

    def test_sign_out_clears_results(self):
        at = self.open_app()
        create_account(at, "ana")
        button(at, "Start").click().run()
        complete_check_in(at)
        button(at, "Sign out").click().run()
        self.assertIsNone(at.session_state["account"])
        self.assertIsNone(at.session_state["latest_result"])

    def test_example_history_is_not_stored(self):
        at = self.open_app()
        button(at, "example").click().run()
        self.assertFalse(at.exception)
        self.assertIn("Example history", [t.value for t in at.title])
        with storage.get_engine().connect() as conn:
            self.assertEqual(conn.execute(storage.check_ins.select()).all(), [])

    def test_support_still_shows_when_the_database_is_down(self):
        at = self.open_app()
        create_account(at, "ana")
        button(at, "Start").click().run()
        down = storage.sa.exc.OperationalError("", {}, Exception())
        with mock.patch("storage.get_engine", side_effect=down):
            complete_check_in(at, last_answer=3)
        self.assertFalse(at.exception)
        self.assert_support_shown(at)
        self.assertIn("couldn't be saved", at.warning[0].value)


class QuizTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.at = self.open_app()
        create_account(self.at, "ana")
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
        complete_check_in(self.at, last_answer=3)
        self.assertFalse(self.at.exception)
        self.assertEqual(self.at.session_state.latest_result["score_data"]["scores"]["Depression"], 6)
        self.assert_support_shown(self.at)
        button(self.at, "New check-in").click().run()
        self.assertIsNone(self.at.radio[0].value)


if __name__ == "__main__":
    unittest.main()
