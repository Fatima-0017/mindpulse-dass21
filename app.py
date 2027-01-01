import time
from datetime import datetime, timezone
from html import escape
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

import mailer
import storage
from core_engine import (
    CRISIS_RESOURCES,
    DASS_21_ITEMS,
    analyze_hesitation,
    analyze_reflection,
    analyze_response_quality,
    calculate_scores,
    check_live_rushing,
    check_reliable_change,
)
from tips import show_tip
from ui import SUBSCALES, apply_styles, helpline_list, history_chart, question_boxes, score_scales

ANSWER_LABELS = {
    0: "**0** Did not apply to me at all",
    1: "**1** Applied to me to some degree, or some of the time",
    2: "**2** Applied to me to a considerable degree, or a good part of the time",
    3: "**3** Applied to me very much, or most of the time",
}

GUEST = {"id": None, "name": "Guest", "email": None}

# --- PAGE CONFIG & INITIALIZATION ---
st.set_page_config(
    page_title="MindPulse: DASS-21 check-in",
    page_icon="static/icon.png",
    layout="centered",
)
apply_styles()

# --- SESSION STATE SETUP ---
if "page" not in st.session_state:
    st.session_state.page = "welcome"
if "account" not in st.session_state:
    st.session_state.account = None  # {"id", "name", "email"} once signed in, or GUEST
if "guest_check_ins" not in st.session_state:
    st.session_state.guest_check_ins = []  # kept only until the page is closed
if "note" not in st.session_state:
    st.session_state.note = ""
if "reset_email" not in st.session_state:
    st.session_state.reset_email = None  # where a reset code was sent
if "q_index" not in st.session_state:
    st.session_state.q_index = 0
if "answers" not in st.session_state:
    st.session_state.answers = [None] * 21
if "timings" not in st.session_state:
    st.session_state.timings = [0.0] * 21
if "q_start_time" not in st.session_state:
    st.session_state.q_start_time = time.time()
if "replaces" not in st.session_state:
    st.session_state.replaces = None  # id of the check-in being retaken
if "latest_result" not in st.session_state:
    st.session_state.latest_result = None


def reset_quiz(target_page: str = "quiz"):
    st.session_state.q_index = 0
    st.session_state.answers = [None] * 21
    st.session_state.timings = [0.0] * 21
    st.session_state.q_start_time = time.time()
    st.session_state.note = ""
    st.session_state.replaces = None
    st.session_state.page = target_page


def show_name(before: str, name: str, after: str = ""):
    """Shows an email or nickname as plain text. Markdown would turn it into a mail link."""
    st.html(f'<p class="mp-muted">{before}<strong>{escape(name)}</strong>{after}</p>')


def go_to(page: str):
    st.session_state.page = page
    st.rerun()


def top_bar(home: bool = True, in_check_in: bool = False):
    """App name on the left and a way home on the right."""
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.html('<p class="mp-name">MindPulse</p>', width="content")
        if in_check_in:
            with st.popover("Home", width="content"):
                st.write("Your answers so far won't be saved.")
                if st.button("Leave check-in", width="stretch"):
                    reset_quiz("welcome")
                    st.rerun()
        elif home and st.button("Home"):
            st.session_state.latest_result = None
            st.session_state.reset_email = None
            go_to("welcome")


def helplines_link():
    with st.expander("Talk to someone now"):
        helpline_list(CRISIS_RESOURCES["helplines"])


def local_time(moment: datetime) -> datetime:
    """Converts a UTC time to the time zone of the person's browser."""
    try:
        return moment.astimezone(ZoneInfo(st.context.timezone))
    except (TypeError, ValueError, KeyError, OSError):  # unknown zone
        return moment


def with_local_dates(history):
    def convert(text):
        moment = datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        return local_time(moment).strftime("%Y-%m-%d %H:%M")

    return [{**check_in, "date": convert(check_in["date"])} for check_in in history]


def is_guest() -> bool:
    return st.session_state.account is not None and st.session_state.account["id"] is None


def load_history():
    """This person's check-ins, oldest first, or None if they can't be loaded."""
    if is_guest():
        return with_local_dates(st.session_state.guest_check_ins)
    try:
        return with_local_dates(storage.get_history(st.session_state.account["id"]))
    except SQLAlchemyError:
        return None


def store_check_in(check_in):
    """Saves a check-in, in place of the one being retaken if any. Returns its id, or None if it failed."""
    replaces = st.session_state.replaces
    if is_guest():
        kept = [c for c in st.session_state.guest_check_ins if c["id"] != replaces]
        new_id = time.time()
        st.session_state.guest_check_ins = [*kept, {**check_in, "id": new_id}]
        return new_id
    try:
        return storage.save_check_in(st.session_state.account["id"], check_in, replaces)
    except SQLAlchemyError:
        return None


def retake_button():
    if st.button("Retake it slowly", help="Your new answers replace these."):
        check_in_id = st.session_state.latest_result["check_in_id"]
        reset_quiz("quiz")
        st.session_state.replaces = check_in_id
        st.rerun()


def attempt(action, *args) -> bool:
    """Runs an account action and shows what went wrong, if anything."""
    try:
        result = action(*args)
    except storage.AccountError as problem:
        st.error(str(problem))
    except mailer.MailError:
        st.error("The email couldn't be sent. Please try again later.")
    except SQLAlchemyError:
        st.error("Accounts can't be reached right now. Please try again in a minute.")
    else:
        if result is not None:
            st.session_state.account = result
        return True
    return False


def sign_out_button(label: str = "Sign out"):
    if st.button(label):
        st.session_state.clear()
        st.rerun()


# --- SCREEN 1: WELCOME ---
if st.session_state.page == "welcome":
    top_bar(home=False)
    st.title("How has your past week been?", anchor=False)
    st.write(
        "Answer 21 short statements about the last seven days. You'll see where you stand on "
        "depression, anxiety and stress, and how that changes each time you come back."
    )

    account = st.session_state.account
    if account is None:
        with st.container(horizontal=True):
            if st.button("Sign in or create account", type="primary"):
                go_to("account")
            if st.button("Use as guest"):
                st.session_state.account = GUEST
                reset_quiz("quiz")
                st.rerun()
        st.caption(
            "Sign in to keep your check-ins and see how they change. "
            "As a guest, nothing is saved after you close or refresh the page."
        )
        if st.button("Look at an example history", type="tertiary"):
            go_to("results")
        if st.session_state.pop("account_deleted", False):
            st.success("Your account and all its check-ins are deleted.")
    else:
        if is_guest():
            st.write("You're using MindPulse as a **guest**. Nothing is saved after you close or refresh the page.")
        else:
            show_name("Signed in as ", account["name"])
        with st.container(horizontal=True):
            start = st.button("Start check-in", type="primary")
            view_history = st.button("See my history")
            sign_out_button("Leave guest mode" if is_guest() else "Sign out")
        if start or view_history:
            st.session_state.latest_result = None
            reset_quiz("quiz" if start else "results")
            st.rerun()
        if not is_guest() and not account["email"]:
            with st.form("add_email"):
                st.write("Add your email so you can reset your password if you forget it.")
                email = st.text_input("Email", key="add_email_address")
                submitted = st.form_submit_button("Save email")
            if submitted and attempt(storage.add_email, account["id"], email):
                st.rerun()

    st.divider()
    st.write(
        "MindPulse uses the DASS-21, a standard questionnaire for depression, anxiety and stress. "
        "It suits ages 14 and up. It is for your own reflection and can't give you a diagnosis."
    )
    helplines_link()
    if account and not is_guest():
        with st.popover("Delete my account", type="tertiary"):
            st.write("This deletes your account, scores and notes for good. It can't be undone.")
            if st.button("Delete everything") and attempt(storage.delete_account, account["id"]):
                st.session_state.clear()
                st.session_state.account_deleted = True
                st.rerun()
    st.caption("DASS-21: Lovibond, S.H. & Lovibond, P.F. (1995), [dass.psy.unsw.edu.au](https://dass.psy.unsw.edu.au).")


# --- SIGN IN & CREATE ACCOUNT ---
elif st.session_state.page == "account":
    top_bar()
    st.title("Your account", anchor=False)
    if storage.is_temporary():
        st.warning("No online database is connected, so check-ins may be lost when the app restarts.")

    sign_in_tab, create_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        with st.form("sign_in"):
            login = st.text_input(
                "Email",
                key="sign_in_email",
                help="If you made your account with a nickname, enter that instead.",
            )
            password = st.text_input("Password", type="password", key="sign_in_password")
            submitted = st.form_submit_button("Sign in", type="primary")
        if submitted and attempt(storage.sign_in, login, password):
            go_to("welcome")
        if st.button("Forgot password?", type="tertiary"):
            go_to("reset")
    with create_tab:
        with st.form("create_account"):
            email = st.text_input("Email", key="create_account_email")
            password = st.text_input("Password", type="password", key="create_account_password")
            st.caption(
                f"Use at least {storage.MIN_PASSWORD_LENGTH} characters. Other visitors can't see your "
                "check-ins, but the people who run this app can access its database."
            )
            submitted = st.form_submit_button("Create account", type="primary")
        if submitted and attempt(storage.create_account, email, password):
            go_to("welcome")


# --- FORGOT PASSWORD ---
elif st.session_state.page == "reset":
    top_bar()
    sent_to = st.session_state.reset_email
    ready = mailer.is_set_up()
    st.title("Choose a new password" if ready else "Forgot password", anchor=False)
    if not ready:
        st.info("This feature is in progress. For now, you can create a new account or use MindPulse as a guest.")
    elif sent_to is None:
        with st.form("request_code"):
            email = st.text_input("Email", key="reset_address")
            st.caption("We'll email you a code.")
            submitted = st.form_submit_button("Send code", type="primary")
        if submitted:
            with st.spinner("Sending"):
                sent = attempt(storage.request_password_reset, email)
            if sent:
                st.session_state.reset_email = email
                st.rerun()
    else:
        st.write(
            f"If **{sent_to}** has an account, a code is on its way. Check your spam folder too. "
            f"It works for {storage.RESET_CODE_SECONDS // 60} minutes, and you can ask for another "
            f"after {storage.RESET_RESEND_SECONDS // 60} minutes."
        )
        with st.form("new_password"):
            code = st.text_input("Code", key="reset_code")
            password = st.text_input(
                "New password",
                type="password",
                key="reset_password",
                help=f"Use at least {storage.MIN_PASSWORD_LENGTH} characters.",
            )
            submitted = st.form_submit_button("Save and sign in", type="primary")
        if submitted and attempt(storage.reset_password, sent_to, code, password):
            st.session_state.reset_email = None
            go_to("welcome")
    if st.button("Back"):
        if sent_to is None:
            go_to("account")
        st.session_state.reset_email = None
        st.rerun()


# --- SCREEN 2: ONE STATEMENT AT A TIME ---
elif st.session_state.page == "quiz":
    idx = st.session_state.q_index
    item = DASS_21_ITEMS[idx]

    top_bar(in_check_in=True)
    question_boxes(idx, st.session_state.answers)
    st.html(f'<p class="mp-muted">{idx + 1} of 21. Over the past week:</p>')

    with st.container(key="question"):
        st.title(item["text"], anchor=False)

    with st.container(key="answers"):
        selected = st.radio(
            "How much did this apply to you?",
            options=list(ANSWER_LABELS),
            format_func=ANSWER_LABELS.get,
            index=st.session_state.answers[idx],  # None leaves the question unanswered
            key=f"radio_q_{idx}",
            label_visibility="collapsed",
            width="stretch",
        )

    if check_live_rushing(st.session_state.timings, idx):
        st.info("You're going quite fast. A few seconds on each statement gives you a truer result.")

    with st.container(key="nav"):
        col_back, col_next = st.columns([1, 2])
    with col_back:
        if idx == 0:
            if st.button("Back", width="stretch"):
                reset_quiz("welcome")
                st.rerun()
        elif st.button("Previous", width="stretch"):
            st.session_state.answers[idx] = selected
            st.session_state.q_index -= 1
            st.session_state.q_start_time = time.time()
            st.rerun()

    with col_next:
        label = "Continue" if idx == 20 else "Next"
        if st.button(label, type="primary", disabled=selected is None, width="stretch"):
            st.session_state.answers[idx] = selected
            st.session_state.timings[idx] += time.time() - st.session_state.q_start_time
            if idx < 20:
                st.session_state.q_index += 1
                st.session_state.q_start_time = time.time()
            else:
                st.session_state.page = "reflection"
            st.rerun()


# --- SCREEN 3: OPTIONAL NOTE ---
elif st.session_state.page == "reflection":
    top_bar(in_check_in=True)
    st.title("Anything you want to add?", anchor=False)
    st.write("A sentence or two about what was going on this week. You can leave this empty.")

    reflection_note = st.text_area(
        "Your note",
        value=st.session_state.note,
        placeholder="Exams, work, sleep, family, anything else",
        height=130,
    )
    if not is_guest():
        st.caption("Your note is saved with your scores, and you can read it again in your history.")

    with st.container(horizontal=True):
        back = st.button("Back")
        see_results = st.button("See my results", type="primary")

    if back:
        st.session_state.note = reflection_note
        st.session_state.q_start_time = time.time()
        go_to("quiz")

    if see_results:
        prior_history = load_history()
        previous_scores = None
        previous_date = None
        earlier = [c for c in prior_history or [] if c["id"] != st.session_state.replaces]
        if earlier:
            last = earlier[-1]
            previous_scores = {sub: last[sub] for sub in SUBSCALES}
            previous_date = last["date"]

        score_data = calculate_scores(st.session_state.answers, reflection_note)
        hesitations = analyze_hesitation(st.session_state.timings, min_seconds=8.0)

        # The results, and the support details if needed, show even if saving fails.
        check_in_id = store_check_in(
            storage.make_check_in(score_data["scores"], reflection_note, hesitations)
        )

        st.session_state.latest_result = {
            "score_data": score_data,
            "previous_scores": previous_scores,
            "history_loaded": prior_history is not None,
            "check_in_id": check_in_id,
            "hesitations": hesitations,
            "reflection_data": analyze_reflection(reflection_note),
            "quality_data": analyze_response_quality(
                st.session_state.answers, st.session_state.timings
            ),
            "rci_data": check_reliable_change(
                score_data["scores"],
                previous_scores,
                previous_date,
                local_time(datetime.now(timezone.utc)),
            ),
        }
        st.session_state.page = "results"
        st.rerun()


# --- SCREEN 4: RESULTS & HISTORY ---
elif st.session_state.page == "results":
    res = st.session_state.latest_result
    is_example = st.session_state.account is None

    top_bar()
    if res:
        now = local_time(datetime.now(timezone.utc))
        st.title("Your results", anchor=False)
        show_name("", st.session_state.account["name"], f", {now.day} {now:%B %Y}")
    elif is_example:
        st.title("Example history", anchor=False)
        st.caption("Sample data, to show what a few weeks of check-ins looks like.")
    else:
        st.title("Your history", anchor=False)
        show_name("", st.session_state.account["name"])

    if res:
        score_data = res["score_data"]
        quality = res["quality_data"]

        # Support comes first if scores are severe or item 21 was rated high
        if score_data["crisis_alert"] and score_data["crisis_resources"]:
            with st.container(key="support"):
                st.header("You don't have to handle this alone", anchor=False)
                st.write(score_data["crisis_resources"]["message"])
                helpline_list(score_data["crisis_resources"]["helplines"])

        if is_guest():
            st.caption("You're a guest, so these results are gone once you close or refresh the page.")
        elif res["check_in_id"] is None:
            st.warning("This check-in couldn't be saved, so it won't appear in your history.")

        if not quality["is_valid"]:
            with st.container(border=True):
                st.write(
                    "**These scores may not mean much.** " + " ".join(quality["flags"])
                    + " The scores only work if each answer fits your week."
                )
                retake_button()
        elif quality["all_same"]:
            # Possible for a good week, so this asks rather than warns.
            st.write(
                "You gave every statement the same answer. If that's how your week was, these results are right. "
                "If you were only clicking through, take it again when you have a few minutes."
            )
            retake_button()

        score_scales(score_data["scores"], score_data["severities"], res["previous_scores"])

        # Careless answers can't show a change, a good week or a statement worth a second thought.
        if quality["is_valid"]:
            st.header("Since last time", anchor=False)
            if res["history_loaded"]:
                for note in res["rci_data"]["notes"]:
                    st.write(note)
            else:
                st.write("Your earlier check-ins couldn't be loaded, so there is no comparison this time.")

        if quality["is_valid"] or score_data["primary_focus"] != "Balanced":
            st.header("Something to try", anchor=False)
            show_tip(score_data["primary_focus"])

        if res["hesitations"] and quality["is_valid"] and not quality["all_same"]:
            st.header("Where you paused", anchor=False)
            st.write("You took longer over these than the rest. They may be worth a second thought.")
            st.markdown("\n".join(f"- {h['text']}" for h in res["hesitations"]))

        if res["reflection_data"]["matched_keywords"]:
            st.header("In your note", anchor=False)
            st.write("You touched on: " + ", ".join(t.lower() for t in res["reflection_data"]["themes"]) + ".")

    history = storage.demo_history() if is_example else load_history()
    if history is None:
        st.error("Your history can't be loaded right now. Please try again in a minute.")
    elif len(history) >= 2:
        st.header("Over time", anchor=False)
        st.caption("The shaded area is the normal range. Scores run from 0 to 42.")
        st.plotly_chart(history_chart(history), width="stretch", config={"displayModeBar": False})
        with st.expander("See the numbers and notes"):
            table = pd.DataFrame(history)[["date", *SUBSCALES, "reflection_note"]].iloc[::-1]
            st.dataframe(
                table.rename(columns={"date": "Date", "reflection_note": "Note"}),
                hide_index=True,
                width="stretch",
            )
    elif history and not res:
        st.write("You have one check-in so far. Your chart starts with the second.")
    elif not history:
        st.write("You have no check-ins yet.")

    with st.container(horizontal=True):
        if is_example:
            if st.button("Start your own", type="primary"):
                go_to("welcome")
        else:
            if st.button("New check-in", type="primary"):
                reset_quiz("quiz")
                st.rerun()
            sign_out_button("Leave guest mode" if is_guest() else "Sign out")

    if not (res and res["score_data"]["crisis_alert"]):
        helplines_link()
