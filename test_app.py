"""Run with: python -m unittest"""
import os
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import storage
from core_engine import (
    MIN_SECONDS,
    SUBSCALE_TIPS,
    analyze_hesitation,
    analyze_reflection,
    analyze_response_quality,
    calculate_scores,
    check_live_rushing,
    check_reliable_change,
)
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
        self.assertIn("very hard", result["crisis_resources"]["message"])

    def test_change_needs_eight_points(self):
        before = {"Depression": 10, "Anxiety": 10, "Stress": 10}

        def notes(depression):
            return check_reliable_change({**before, "Depression": depression}, before)["notes"][0]

        self.assertIn("No meaningful change", notes(16))
        self.assertIn("went up", notes(18))
        self.assertIn("went down", notes(2))


class NoteTests(unittest.TestCase):
    def test_worrying_note_offers_support_whatever_the_scores(self):
        for note in ("I want to die", "I don\u2019t want to be here anymore", "main marna chahti hun"):
            result = calculate_scores([0] * 21, note)
            self.assertTrue(result["crisis_alert"], note)
            self.assertIn("1122", result["crisis_resources"]["helplines"][0])
        for note in ("", "Two exams, work is killing me", "I was dead tired"):
            self.assertFalse(calculate_scores([0] * 21, note)["crisis_alert"], note)

    def test_negated_words_are_not_read_as_positive(self):
        for note in ("unhappy and not good", "I wasn't very calm"):
            self.assertNotIn("Positive & Grounded", analyze_reflection(note)["themes"])
        self.assertIn("Positive & Grounded", analyze_reflection("feeling calmer and good")["themes"])


class AnswerCheckTests(unittest.TestCase):
    def flags(self, answers, seconds=6.0):
        return " ".join(analyze_response_quality(answers, [seconds] * 21)["flags"])

    def test_careless_answers_are_flagged(self):
        self.assertIn("faster than", self.flags([1, 0, 2] * 7, seconds=1.0))
        self.assertIn("same answer", self.flags([2] * 21))
        self.assertIn("repeating pattern", self.flags([1, 2] * 10 + [1]))
        self.assertIn("repeating pattern", self.flags([0, 1, 2, 3] * 5 + [0]))

    def test_one_pause_does_not_hide_clicking_through(self):
        timings = [1.9] * 21  # quick clicks plus the network delay
        timings[9] = 10.0
        result = analyze_response_quality([0] * 21, timings)
        self.assertFalse(result["is_valid"])
        self.assertIn("faster than", result["flags"][0])
        self.assertTrue(check_live_rushing([1.9] * 21, 5))

    def test_unhurried_zeros_are_allowed(self):
        result = analyze_response_quality([0] * 21, [6.0] * 21)
        self.assertTrue(result["is_valid"])
        self.assertTrue(result["all_same"])

    def test_pauses_are_judged_against_the_persons_own_pace(self):
        slow_reader = [s * 3 for s in MIN_SECONDS]
        self.assertEqual(analyze_hesitation(slow_reader), [])
        slow_reader[9] = 30.0
        self.assertEqual([h["id"] for h in analyze_hesitation(slow_reader)], [10])
        slow_reader[9] = 600.0  # stepped away
        self.assertEqual(analyze_hesitation(slow_reader), [])

    def test_careful_answers_are_not(self):
        # Includes 0-1-0-1-0-1, a short run that turns up by chance.
        self.assertEqual(self.flags([0, 1, 0, 1, 0, 1, 1, 2, 0, 0, 1, 2, 2, 0, 1, 1, 0, 2, 1, 0, 0]), "")


class ChangeDateTests(unittest.TestCase):
    def test_days_are_counted_by_the_calendar(self):
        low = {"Depression": 0, "Anxiety": 0, "Stress": 0}
        high = {**low, "Stress": 20}
        now = datetime(2027, 1, 10, 9, 0)
        for before, expected in [
            ("2027-01-10 08:00", "earlier check-in today"),
            ("2027-01-09 23:00", "since yesterday"),
            ("2027-01-03 09:00", "over the past 7 days"),
        ]:
            self.assertIn(expected, check_reliable_change(high, low, before, now)["notes"][0])


class TipTests(unittest.TestCase):
    def test_every_result_has_an_activity(self):
        self.assertEqual(set(TIPS), set(SUBSCALE_TIPS))


def page_text(at):
    return " ".join([m.value for m in at.markdown] + [h.proto.body for h in at.get("html")])


def create_account(at, email, password="correct horse"):
    button(at, "Sign in").click().run()
    at.text_input(key="create_account_email").set_value(email)
    at.text_input(key="create_account_password").set_value(password)
    button(at, "Create account").click().run()


def sign_in(at, email, password="correct horse"):
    button(at, "Sign in").click().run()
    at.text_input(key="sign_in_email").set_value(email)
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
    def test_wrong_password_and_unknown_email_get_the_same_message(self):
        storage.create_account("Ana@example.com", "correct horse")
        self.assertEqual(storage.sign_in(" ana@example.com ", "correct horse")["name"], "ana@example.com")
        messages = set()
        for name in ("ana@example.com", "nobody@example.com"):
            with self.assertRaises(storage.AccountError) as caught:
                storage.sign_in(name, "wrong password")
            messages.add(str(caught.exception))
        self.assertEqual(len(messages), 1)

    def test_email_cannot_be_used_twice(self):
        storage.create_account("ana@example.com", "correct horse")
        with self.assertRaisesRegex(storage.AccountError, "already an account"):
            storage.create_account("ANA@example.com", "another password")

    def test_short_password_is_refused(self):
        with self.assertRaisesRegex(storage.AccountError, "password"):
            storage.create_account("ana@example.com", "short")

    def test_password_is_not_stored(self):
        storage.create_account("ana@example.com", "correct horse")
        with storage.get_engine().connect() as conn:
            self.assertNotIn("correct horse", str(conn.execute(storage.accounts.select()).all()))

    def test_repeated_wrong_passwords_lock_the_account_for_a_while(self):
        storage.create_account("ana@example.com", "correct horse")
        for _ in range(storage.MAX_FAILED_SIGN_INS):
            with self.assertRaisesRegex(storage.AccountError, "match"):
                storage.sign_in("ana@example.com", "wrong password")
        with self.assertRaisesRegex(storage.AccountError, "15 minutes"):
            storage.sign_in("ana@example.com", "correct horse")
        later = storage.time.time() + storage.LOCKOUT_SECONDS + 1
        with mock.patch("storage.time.time", return_value=later):
            with self.assertRaisesRegex(storage.AccountError, "match"):
                storage.sign_in("ana@example.com", "wrong password")
            storage.sign_in("ana@example.com", "correct horse")

    def test_hosted_database_urls_get_a_driver(self):
        for url in ("postgres://u:p@h/d", "postgresql://u:p@h/d"):
            with mock.patch.dict(os.environ, {"DATABASE_URL": url}):
                self.assertEqual(storage.database_url(), "postgresql+psycopg2://u:p@h/d")


class OldNicknameAccountTests(DatabaseTestCase):
    """Accounts made before email sign-in, in a table without the newer columns."""

    def setUp(self):
        super().setUp()
        engine = storage.get_engine()
        storage.metadata.drop_all(engine)
        with engine.begin() as conn:
            conn.execute(storage.sa.text(
                "CREATE TABLE accounts (id VARCHAR(32) PRIMARY KEY, username VARCHAR(40) NOT NULL UNIQUE, "
                "password_hash TEXT NOT NULL, failed_sign_ins INTEGER NOT NULL, locked_until FLOAT NOT NULL)"
            ))
            conn.execute(
                storage.sa.text("INSERT INTO accounts VALUES ('old1', 'ana', :hash, 0, 0)"),
                {"hash": storage._hash_password("correct horse")},
            )
        storage._engine_for.cache_clear()

    def test_can_sign_in_and_add_an_email(self):
        at = self.open_app()
        sign_in(at, "ana")
        self.assertFalse(at.exception)
        at.text_input(key="add_email_address").set_value("ana@example.com")
        button(at, "Save email").click().run()
        self.assertIn("ana@example.com", page_text(at))
        self.assertEqual(storage.sign_in("ana@example.com", "correct horse")["id"], "old1")
        self.assertEqual(storage.sign_in("ana", "correct horse")["id"], "old1")


class PasswordResetTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        gmail = {"GMAIL_ADDRESS": "app@example.com", "GMAIL_APP_PASSWORD": "abcd efgh"}
        for patch in (mock.patch.dict(os.environ, gmail), mock.patch("mailer.smtplib.SMTP")):
            self.smtp = patch.start()
            self.addCleanup(patch.stop)
        self.server = self.smtp.return_value.__enter__.return_value
        storage.create_account("ana@example.com", "correct horse")

    def emailed_code(self):
        message = self.server.send_message.call_args.args[0]
        self.assertEqual(message["To"], "ana@example.com")
        return re.search(r"\b\d{8}\b", message.get_content())[0]

    def test_reset_from_the_app(self):
        at = self.open_app()
        button(at, "Sign in").click().run()
        button(at, "Forgot").click().run()
        at.text_input(key="reset_address").set_value("Ana@example.com")
        button(at, "Send code").click().run()
        self.server.login.assert_called_once_with("app@example.com", "abcdefgh")
        at.text_input(key="reset_code").set_value(self.emailed_code())
        at.text_input(key="reset_password").set_value("a new password")
        button(at, "Save and sign in").click().run()
        self.assertFalse(at.exception)
        self.assertIn("Signed in as <strong>ana@example.com<", page_text(at))
        storage.sign_in("ana@example.com", "a new password")
        with self.assertRaises(storage.AccountError):
            storage.sign_in("ana@example.com", "correct horse")

    def test_code_works_once(self):
        storage.request_password_reset("ana@example.com")
        storage.reset_password("ana@example.com", self.emailed_code(), "a new password")
        with self.assertRaises(storage.AccountError):
            storage.reset_password("ana@example.com", self.emailed_code(), "another password")

    def test_code_expires(self):
        storage.request_password_reset("ana@example.com")
        later = storage.time.time() + storage.RESET_CODE_SECONDS + 1
        with mock.patch("storage.time.time", return_value=later):
            with self.assertRaises(storage.AccountError):
                storage.reset_password("ana@example.com", self.emailed_code(), "a new password")

    def test_guesses_are_limited(self):
        storage.request_password_reset("ana@example.com")
        code = self.emailed_code()
        wrong = "0" * 8 if code != "0" * 8 else "1" * 8
        for guess in [wrong] * storage.MAX_RESET_GUESSES + [code]:
            with self.assertRaises(storage.AccountError):
                storage.reset_password("ana@example.com", guess, "a new password")

    def test_emails_are_limited_and_unknown_addresses_get_none(self):
        storage.request_password_reset("nobody@example.com")
        self.server.send_message.assert_not_called()
        storage.request_password_reset("ana@example.com")
        storage.request_password_reset("ana@example.com")
        self.server.send_message.assert_called_once()

    def test_failed_email_can_be_retried_at_once(self):
        self.server.login.side_effect = storage.mailer.smtplib.SMTPAuthenticationError(535, b"no")
        with self.assertLogs("mailer"), self.assertRaises(storage.mailer.MailError):
            storage.request_password_reset("ana@example.com")
        self.server.login.side_effect = None
        storage.request_password_reset("ana@example.com")
        self.server.send_message.assert_called_once()


class HistoryTests(DatabaseTestCase):
    def test_history_needs_the_right_password(self):
        ana = self.open_app()
        create_account(ana, "ana@example.com")
        button(ana, "Start").click().run()
        complete_check_in(ana)
        button(ana, "Sign out").click().run()
        sign_in(ana, "ana@example.com")
        button(ana, "my history").click().run()
        self.assertIn("one check-in so far", page_text(ana))

        other = self.open_app()
        sign_in(other, "ana@example.com", "guessing it")
        self.assertIn("don't match", other.error[0].value)
        self.assertFalse([b for b in other.button if "my history" in b.label])

        button(other, "Home").click().run()

        # Another account sees none of it, and Ana sees it again in a new session.
        create_account(other, "ben@example.com")
        button(other, "my history").click().run()
        self.assertIn("no check-ins yet", page_text(other))
        again = self.open_app()
        sign_in(again, "ana@example.com")
        button(again, "my history").click().run()
        self.assertIn("one check-in so far", page_text(again))

    def test_deleting_an_account_removes_only_its_own_data(self):
        kept = storage.create_account("ben@example.com", "correct horse")
        storage.save_check_in(kept["id"], storage.make_check_in({"Depression": 2, "Anxiety": 2, "Stress": 2}))
        at = self.open_app()
        create_account(at, "ana@example.com")
        button(at, "Start").click().run()
        complete_check_in(at)
        button(at, "Home").click().run()
        button(at, "Delete everything").click().run()
        self.assertFalse(at.exception)
        self.assertIn("deleted", at.success[0].value)
        self.assertEqual(len(storage.get_history(kept["id"])), 1)
        with storage.get_engine().connect() as conn:
            self.assertEqual(len(conn.execute(storage.accounts.select()).all()), 1)
            self.assertEqual(len(conn.execute(storage.check_ins.select()).all()), 1)

    def test_a_retake_replaces_the_check_in(self):
        for guest in (False, True):
            at = self.open_app()
            if guest:
                button(at, "guest").click().run()
            else:
                create_account(at, "ana@example.com")
                button(at, "Start").click().run()
            complete_check_in(at)
            self.assertIn("Every answer was 0", page_text(at))
            self.assertNotIn("Something to try", [h.value for h in at.header])
            button(at, "Retake").click().run()
            complete_check_in(at, last_answer=3)
            self.assertFalse(at.exception)
            self.assertIsNone(at.session_state["latest_result"]["previous_scores"])
            button(at, "Home").click().run()
            button(at, "my history").click().run()
            self.assertIn("one check-in so far", page_text(at))

    def test_sign_out_clears_results(self):
        at = self.open_app()
        create_account(at, "ana@example.com")
        button(at, "Start").click().run()
        complete_check_in(at)
        button(at, "Sign out").click().run()
        self.assertIsNone(at.session_state["account"])
        self.assertIsNone(at.session_state["latest_result"])

    def test_guest_check_ins_are_not_stored(self):
        at = self.open_app()
        button(at, "guest").click().run()
        complete_check_in(at)
        button(at, "New check-in").click().run()
        complete_check_in(at, last_answer=3)
        self.assertFalse(at.exception)
        self.assert_support_shown(at)
        self.assertEqual(len(at.session_state["guest_check_ins"]), 2)
        with storage.get_engine().connect() as conn:
            self.assertEqual(conn.execute(storage.check_ins.select()).all(), [])
        button(at, "Leave guest mode").click().run()
        self.assertEqual(at.session_state["guest_check_ins"], [])

    def test_example_history_is_not_stored(self):
        at = self.open_app()
        button(at, "example").click().run()
        self.assertFalse(at.exception)
        self.assertIn("Example history", [t.value for t in at.title])
        with storage.get_engine().connect() as conn:
            self.assertEqual(conn.execute(storage.check_ins.select()).all(), [])

    def test_support_still_shows_when_the_database_is_down(self):
        at = self.open_app()
        create_account(at, "ana@example.com")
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
        create_account(self.at, "ana@example.com")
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

    def test_back_from_the_note_keeps_answers_and_note(self):
        for i in range(21):
            self.at.radio[0].set_value(1).run()
            button(self.at, "Continue" if i == 20 else "Next").click().run()
        self.at.text_area[0].set_value("busy week")
        button(self.at, "Back").click().run()
        self.assertEqual(self.at.radio[0].value, 1)
        button(self.at, "Continue").click().run()
        self.assertEqual(self.at.text_area[0].value, "busy week")

    def test_every_screen_has_a_way_home(self):
        def assert_home(at):
            self.assertIn("How has your past week been?", [t.value for t in at.title])

        button(self.at, "Back").click().run()
        assert_home(self.at)
        button(self.at, "Start").click().run()
        button(self.at, "Leave check-in").click().run()
        assert_home(self.at)
        button(self.at, "my history").click().run()
        button(self.at, "Home").click().run()
        assert_home(self.at)
        button(self.at, "Sign out").click().run()
        button(self.at, "Sign in").click().run()
        button(self.at, "Forgot").click().run()
        self.assertIn("in progress", self.at.info[0].value)
        button(self.at, "Back").click().run()
        self.assertIn("Your account", [t.value for t in self.at.title])
        button(self.at, "Home").click().run()
        assert_home(self.at)

    def test_full_check_in_shows_support_and_retake_starts_blank(self):
        complete_check_in(self.at, last_answer=3)
        self.assertFalse(self.at.exception)
        self.assertEqual(self.at.session_state.latest_result["score_data"]["scores"]["Depression"], 6)
        self.assert_support_shown(self.at)
        button(self.at, "New check-in").click().run()
        self.assertIsNone(self.at.radio[0].value)


if __name__ == "__main__":
    unittest.main()
