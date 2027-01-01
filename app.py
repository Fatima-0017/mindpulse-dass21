import time
from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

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
    st.session_state.account = None  # {"id", "username"} once signed in
if "q_index" not in st.session_state:
    st.session_state.q_index = 0
if "answers" not in st.session_state:
    st.session_state.answers = [None] * 21
if "timings" not in st.session_state:
    st.session_state.timings = [0.0] * 21
if "q_start_time" not in st.session_state:
    st.session_state.q_start_time = time.time()
if "latest_result" not in st.session_state:
    st.session_state.latest_result = None


def reset_quiz(target_page: str = "quiz"):
    st.session_state.q_index = 0
    st.session_state.answers = [None] * 21
    st.session_state.timings = [0.0] * 21
    st.session_state.q_start_time = time.time()
    st.session_state.page = target_page


def top_bar(can_stop: bool = False):
    """App name on the left and, during a check-in, a way out on the right."""
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.html('<p class="mp-name">MindPulse</p>', width="content")
        if can_stop:
            with st.popover("Stop", width="content"):
                st.write("Your answers so far won't be saved.")
                if st.button("Leave check-in", width="stretch"):
                    reset_quiz("welcome")
                    st.rerun()


def helplines_link():
    with st.expander("Talk to someone now"):
        helpline_list(CRISIS_RESOURCES["helplines"])


def load_history():
    """The signed-in person's check-ins, oldest first, or None if they can't be loaded."""
    try:
        return storage.get_history(st.session_state.account["id"])
    except SQLAlchemyError:
        return None


def account_form(key: str, label: str, action, note: str = ""):
    """Nickname and password form that signs the person in when `action` succeeds."""
    with st.form(key):
        nickname = st.text_input("Nickname", key=f"{key}_name")
        password = st.text_input("Password", type="password", key=f"{key}_password")
        if note:
            st.caption(note)
        submitted = st.form_submit_button(label, type="primary")
    if submitted:
        try:
            st.session_state.account = action(nickname, password)
        except storage.AccountError as problem:
            st.error(str(problem))
        except SQLAlchemyError:
            st.error("Accounts can't be reached right now. Please try again in a minute.")
        else:
            st.rerun()


def sign_out_button():
    if st.button("Sign out"):
        st.session_state.clear()
        st.rerun()


# --- SCREEN 1: WELCOME ---
if st.session_state.page == "welcome":
    top_bar()
    st.title("How has your past week been?", anchor=False)
    st.write(
        "Answer 21 short statements about the last seven days. You'll see where you stand on "
        "depression, anxiety and stress, and how that changes each time you come back."
    )

    if st.session_state.account:
        st.write(f"Signed in as **{st.session_state.account['username']}**")
        with st.container(horizontal=True):
            start = st.button("Start check-in", type="primary")
            view_history = st.button("See my history")
            sign_out_button()
        if start or view_history:
            st.session_state.latest_result = None
            reset_quiz("quiz" if start else "results")
            st.rerun()
    else:
        if storage.is_temporary():
            st.warning("No online database is connected, so check-ins may be lost when the app restarts.")
        sign_in_tab, create_tab = st.tabs(["Sign in", "Create account"])
        with sign_in_tab:
            account_form("sign_in", "Sign in", storage.sign_in)
        with create_tab:
            account_form(
                "create_account",
                "Create account",
                storage.create_account,
                f"Use at least {storage.MIN_PASSWORD_LENGTH} characters. A forgotten password can't be "
                "reset, so keep it somewhere safe. Other visitors can't see your check-ins, but the "
                "people who run this app can access its database.",
            )
        if st.button("Look at an example history", type="tertiary"):
            st.session_state.page = "results"
            st.rerun()

    st.divider()
    st.write(
        "MindPulse uses the DASS-21, a standard questionnaire for depression, anxiety and stress. "
        "It is for your own reflection and can't give you a diagnosis."
    )
    helplines_link()


# --- SCREEN 2: ONE STATEMENT AT A TIME ---
elif st.session_state.page == "quiz":
    idx = st.session_state.q_index
    item = DASS_21_ITEMS[idx]

    top_bar(can_stop=True)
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
        if idx > 0 and st.button("Previous", width="stretch"):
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
    top_bar(can_stop=True)
    st.title("Anything you want to add?", anchor=False)
    st.write("A sentence or two about what was going on this week. You can leave this empty.")

    reflection_note = st.text_area(
        "Your note",
        placeholder="Exams, work, sleep, family, anything else",
        height=130,
    )

    if st.button("See my results", type="primary"):
        prior_history = load_history()
        previous_scores = None
        previous_date = None
        if prior_history:
            last = prior_history[-1]
            previous_scores = {sub: last[sub] for sub in SUBSCALES}
            previous_date = last["date"]

        score_data = calculate_scores(st.session_state.answers)
        hesitations = analyze_hesitation(st.session_state.timings, min_seconds=8.0)

        try:
            storage.save_check_in(
                st.session_state.account["id"],
                storage.make_check_in(score_data["scores"], reflection_note, hesitations),
            )
            saved = True
        except SQLAlchemyError:
            saved = False  # still show the results, and the support details if needed

        st.session_state.latest_result = {
            "score_data": score_data,
            "previous_scores": previous_scores,
            "history_loaded": prior_history is not None,
            "saved": saved,
            "hesitations": hesitations,
            "reflection_data": analyze_reflection(reflection_note),
            "quality_data": analyze_response_quality(
                st.session_state.answers, st.session_state.timings
            ),
            "rci_data": check_reliable_change(score_data["scores"], previous_scores, previous_date),
        }
        st.session_state.page = "results"
        st.rerun()


# --- SCREEN 4: RESULTS & HISTORY ---
elif st.session_state.page == "results":
    res = st.session_state.latest_result
    is_example = st.session_state.account is None

    top_bar()
    if res:
        now = datetime.now()
        st.title("Your results", anchor=False)
        st.caption(f"{st.session_state.account['username']}, {now.day} {now:%B %Y}")
    elif is_example:
        st.title("Example history", anchor=False)
        st.caption("Sample data, to show what a few weeks of check-ins looks like.")
    else:
        st.title("Your history", anchor=False)
        st.caption(st.session_state.account["username"])

    if res:
        score_data = res["score_data"]
        quality = res["quality_data"]

        # Support comes first if scores are severe or item 21 was rated high
        if score_data["crisis_alert"] and score_data["crisis_resources"]:
            with st.container(key="support"):
                st.header("You don't have to handle this alone", anchor=False)
                st.write(score_data["crisis_resources"]["message"])
                helpline_list(score_data["crisis_resources"]["helplines"])

        if not res["saved"]:
            st.warning("This check-in couldn't be saved, so it won't appear in your history.")

        if not quality["is_valid"]:
            with st.container(border=True):
                st.write("**These scores may be off.** " + " ".join(quality["flags"]))
                if st.button("Retake it slowly"):
                    reset_quiz("quiz")
                    st.rerun()

        score_scales(score_data["scores"], score_data["severities"], res["previous_scores"])

        st.header("Since last time", anchor=False)
        if res["history_loaded"]:
            for note in res["rci_data"]["notes"]:
                st.write(note)
        else:
            st.write("Your earlier check-ins couldn't be loaded, so there is no comparison this time.")

        st.header("Something to try", anchor=False)
        show_tip(score_data["primary_focus"])

        if res["hesitations"]:
            st.header("Where you paused", anchor=False)
            st.write("You spent longest on these. They may be worth a second thought.")
            st.markdown(
                "\n".join(f"- {h['text']} ({h['seconds']:.0f} seconds)" for h in res["hesitations"])
            )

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
        with st.expander("See the numbers"):
            table = pd.DataFrame(history)[["date", *SUBSCALES]].iloc[::-1]
            st.dataframe(table.rename(columns={"date": "Date"}), hide_index=True, width="stretch")
    elif history and not res:
        st.write("You have one check-in so far. Your chart starts with the second.")
    elif not history:
        st.write("You have no check-ins yet.")

    with st.container(horizontal=True):
        if is_example:
            if st.button("Start your own", type="primary"):
                st.session_state.page = "welcome"
                st.rerun()
        else:
            if st.button("New check-in", type="primary"):
                reset_quiz("quiz")
                st.rerun()
            sign_out_button()

    if not (res and res["score_data"]["crisis_alert"]):
        helplines_link()
