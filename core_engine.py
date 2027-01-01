import re
from datetime import datetime
from statistics import median
from typing import Dict, List, Optional

# Official DASS-21 Items & Subscale Mapping (D = Depression, A = Anxiety, S = Stress)
DASS_21_ITEMS = [
    {"id": 1, "subscale": "S", "text": "I found it hard to wind down"},
    {"id": 2, "subscale": "A", "text": "I was aware of dryness of my mouth"},
    {"id": 3, "subscale": "D", "text": "I couldn't seem to experience any positive feeling at all"},
    {"id": 4, "subscale": "A", "text": "I experienced breathing difficulty (e.g., excessively rapid breathing, breathlessness in the absence of physical exertion)"},
    {"id": 5, "subscale": "D", "text": "I found it difficult to work up the initiative to do things"},
    {"id": 6, "subscale": "S", "text": "I tended to over-react to situations"},
    {"id": 7, "subscale": "A", "text": "I experienced trembling (e.g., in the hands)"},
    {"id": 8, "subscale": "S", "text": "I felt that I was using a lot of nervous energy"},
    {"id": 9, "subscale": "A", "text": "I was worried about situations in which I might panic and make a fool of myself"},
    {"id": 10, "subscale": "D", "text": "I felt that I had nothing to look forward to"},
    {"id": 11, "subscale": "S", "text": "I found myself getting agitated"},
    {"id": 12, "subscale": "S", "text": "I found it difficult to relax"},
    {"id": 13, "subscale": "D", "text": "I felt down-hearted and blue"},
    {"id": 14, "subscale": "S", "text": "I was intolerant of anything that kept me from getting on with what I was doing"},
    {"id": 15, "subscale": "A", "text": "I felt I was close to panic"},
    {"id": 16, "subscale": "D", "text": "I was unable to become enthusiastic about anything"},
    {"id": 17, "subscale": "D", "text": "I felt I wasn't worth much as a person"},
    {"id": 18, "subscale": "S", "text": "I felt that I was rather touchy"},
    {"id": 19, "subscale": "A", "text": "I was aware of the action of my heart in the absence of physical exertion (e.g., sense of heart rate increase, heart missing a beat)"},
    {"id": 20, "subscale": "A", "text": "I felt scared without any good reason"},
    {"id": 21, "subscale": "D", "text": "I felt that life was meaningless"},
]

SUBSCALE_TIPS = {
    "Depression": (
        "Low mood and low energy respond best to small, low-friction wins rather than big goals. "
        "Try stepping outside for 5 minutes of daylight, drinking a glass of water, or completing one tiny 2-minute task."
    ),
    "Anxiety": (
        "Physical tension and racing thoughts benefit from grounding your nervous system first. "
        "Try physiological sighing (two quick inhales through the nose, one long slow exhale through the mouth) for 60 seconds."
    ),
    "Stress": (
        "Chronic overload comes from carrying too many open loops at once. "
        "Write down the top 3 things demanding your attention today, pick only one to tackle first, and give yourself a 10-minute screen-free break."
    ),
    "Balanced": (
        "Your scores are currently in the normal range across all three areas. "
        "Keep protecting your sleep schedule and checking in regularly to spot early shifts before they build up."
    ),
}

CRISIS_RESOURCES = {
    "message": (
        "Your answers suggest this week has been very hard. This isn't a diagnosis, but please consider "
        "talking to a mental health professional, or to one of these support lines today."
    ),
    "helplines": [
        "In immediate danger: 1122 in Pakistan, or your local emergency number",
        "Umang, 24 hours a day: 0311-7786264",
        "Rozan, Monday to Friday, 9 am to 5 pm: 0304-111-1741 or 0800-22444",
        "Outside Pakistan: findahelpline.com",
    ],
}

# Words in the optional note that offer support whatever the scores are. Showing the helplines
# when they aren't needed does little harm, so this doesn't try to rule out "I'm not suicidal".
SUPPORT_NOTE_PATTERN = re.compile(
    r"suicid|self[\s-]?harm|(kill|hurt|harm|cut)(ing|ting)? my\s?self|end(ing)? (my life|it all)"
    r"|(want|wanted|wanting|wish|ready|going) (to|i could) die|(wish i (was|were)|better off) dead"
    r"|(don'?t|do not) (want to|wanna) (live|be alive|be here|exist|wake up)"
    r"|(no|any) (reason|point) (to|in) (live|living)"
    r"|khud\s?-?k[ua]shi|marna (chaht[ai]|hai)|خودکشی|خود کشی|مرنا چاہ",
    re.IGNORECASE,
)
SUPPORT_NOTE_MESSAGE = (
    "Thank you for writing that down. If you're thinking about hurting yourself or ending your life, "
    "please talk to someone now. You can call one of these lines even if you aren't sure how serious it is."
)

# Item 21 ("I felt that life was meaningless") offers support on its own, whatever the subscale totals.
SUPPORT_ITEM_ID = 21
SUPPORT_ITEM_MIN_ANSWER = 2
SUPPORT_ITEM_MESSAGE = (
    "You said that life has felt meaningless this past week. That can be a heavy thing to carry, and you don't "
    "have to carry it alone. Please consider talking to someone you trust, a mental health professional, or a "
    "confidential support line today."
)

# Reliable change is 4 raw points per subscale; scores here are doubled (0-42), so the cut-off is 8.
RELIABLE_CHANGE_POINTS = 8


def get_severity(subscale: str, score: int) -> str:
    """Returns official DASS-21 severity label (using multiplied 0-42 scores)."""
    if subscale == "Depression":
        if score <= 9:
            return "Normal"
        elif score <= 13:
            return "Mild"
        elif score <= 20:
            return "Moderate"
        elif score <= 27:
            return "Severe"
        return "Extremely Severe"

    elif subscale == "Anxiety":
        if score <= 7:
            return "Normal"
        elif score <= 9:
            return "Mild"
        elif score <= 14:
            return "Moderate"
        elif score <= 19:
            return "Severe"
        return "Extremely Severe"

    elif subscale == "Stress":
        if score <= 14:
            return "Normal"
        elif score <= 18:
            return "Mild"
        elif score <= 25:
            return "Moderate"
        elif score <= 33:
            return "Severe"
        return "Extremely Severe"

    return "Unknown"


def calculate_scores(answers: List[int], note: str = "") -> Dict:
    """
    Takes 21 responses (each 0-3), calculates multiplied D/A/S totals,
    assigns severity labels, selects tailored advice, and checks whether the answers
    or the optional note call for showing support.
    """
    if len(answers) != 21:
        raise ValueError(f"Expected 21 answers, got {len(answers)}.")

    raw_totals = {"D": 0, "A": 0, "S": 0}
    for item, val in zip(DASS_21_ITEMS, answers):
        raw_totals[item["subscale"]] += int(val)

    scores = {
        "Depression": raw_totals["D"] * 2,
        "Anxiety": raw_totals["A"] * 2,
        "Stress": raw_totals["S"] * 2,
    }

    severities = {sub: get_severity(sub, val) for sub, val in scores.items()}

    severity_rank = {"Normal": 0, "Mild": 1, "Moderate": 2, "Severe": 3, "Extremely Severe": 4}
    highest_sub = max(
        scores.keys(),
        key=lambda k: (severity_rank[severities[k]], scores[k])
    )

    primary_focus = "Balanced" if severity_rank[severities[highest_sub]] == 0 else highest_sub

    severe_score = any(
        severities[sub] in ("Severe", "Extremely Severe") for sub in scores
    )
    support_item_raised = any(
        item["id"] == SUPPORT_ITEM_ID and int(val) >= SUPPORT_ITEM_MIN_ANSWER
        for item, val in zip(DASS_21_ITEMS, answers)
    )
    support_note = bool(SUPPORT_NOTE_PATTERN.search((note or "").replace("\u2019", "'")))
    crisis_alert = support_note or severe_score or support_item_raised

    crisis_resources = None
    if support_note:
        crisis_resources = {**CRISIS_RESOURCES, "message": SUPPORT_NOTE_MESSAGE}
    elif severe_score:
        crisis_resources = CRISIS_RESOURCES
    elif support_item_raised:
        crisis_resources = {**CRISIS_RESOURCES, "message": SUPPORT_ITEM_MESSAGE}

    return {
        "scores": scores,
        "severities": severities,
        "primary_focus": primary_focus,
        "recommended_tip": SUBSCALE_TIPS[primary_focus],
        "crisis_alert": crisis_alert,
        "crisis_resources": crisis_resources,
    }


# Shortest believable time to read a statement, choose an answer and press Next. It allows a fast
# 300 words a minute plus 1.5 seconds. Times are measured on the server, so they include the
# network delay; a lower limit would miss people who click straight through.
MIN_SECONDS = [1.5 + 0.2 * len(item["text"].split()) for item in DASS_21_ITEMS]


def _too_fast(timings: List[float]) -> List[bool]:
    return [0 < seconds < shortest for seconds, shortest in zip(timings, MIN_SECONDS)]


def check_live_rushing(timings: List[float], current_idx: int) -> bool:
    """Mid-quiz check: True if the last 5 statements were all answered too fast to be read."""
    return current_idx >= 5 and all(_too_fast(timings)[current_idx - 5 : current_idx])


def analyze_response_quality(answers: List[int], timings: List[float]) -> Dict:
    """
    Evaluates Insufficient Effort Responding (IER) across 4 psychometric signals:
    1. Most statements answered faster than they can be read (one long pause does not hide this)
    2. Straightlining (7+ identical non-zero responses in a row, or rushed all-zeros)
    3. Repeating click patterns (e.g., 1-2-1-2 or 0-1-2-3) that run for 10 or more answers
    4. Semantic twin inconsistency across closely related DASS-21 pairs
    """
    clean_answers = [int(a if a is not None else 0) for a in answers]
    total_seconds = round(sum(timings), 1)
    flags = []

    rushed = sum(_too_fast(timings)) > len(timings) / 2
    if rushed:
        flags.append("You answered most statements faster than they can be read.")

    same_streak = 1
    max_nonzero_streak = 0
    for i in range(1, len(clean_answers)):
        if clean_answers[i] == clean_answers[i - 1]:
            same_streak += 1
            if clean_answers[i] != 0:
                max_nonzero_streak = max(max_nonzero_streak, same_streak)
        else:
            same_streak = 1

    if max_nonzero_streak >= 7:
        flags.append(
            f"You gave the same answer {max_nonzero_streak} times in a row."
        )
    elif rushed and all(a == 0 for a in clean_answers):
        flags.append("Every answer was 0.")

    # Short repeats turn up by chance in honest answers, so a pattern has to run for 10 or more.
    has_cycle = any(
        len(set(run)) > 1 and all(run[k] == run[k - period] for k in range(period, len(run)))
        for period, length in ((2, 10), (3, 12), (4, 12))
        for run in (clean_answers[i : i + length] for i in range(len(clean_answers) - length + 1))
    )

    if has_cycle:
        flags.append(
            "Your answers follow a repeating pattern."
        )

    twin_pairs = [(0, 11), (2, 15), (10, 17)]
    severe_mismatches = sum(
        1 for i, j in twin_pairs if abs(clean_answers[i] - clean_answers[j]) >= 3
    )
    if severe_mismatches >= 2:
        flags.append(
            "Some statements that mean nearly the same thing got opposite answers."
        )

    if len(flags) == 0:
        confidence = "High Reflection Depth"
    elif len(flags) == 1:
        confidence = "Moderate Reflection Confidence"
    else:
        confidence = "Low Reflection Confidence (Rushed / Pattern Detected)"

    return {
        "is_valid": len(flags) == 0,
        "all_same": len(set(clean_answers)) == 1,
        "confidence_label": confidence,
        "flags": flags,
        "total_seconds": total_seconds,
    }


def analyze_hesitation(timings: List[float], min_seconds: float = 8.0) -> List[Dict]:
    """
    Up to 2 statements the person clearly slowed down on, judged against their own usual pace
    and the statement's length. Over 2 minutes more likely means they stepped away.
    """
    if len(timings) != 21:
        return []

    pace = median(seconds / shortest for seconds, shortest in zip(timings, MIN_SECONDS))
    paired = []
    for item, sec, shortest in zip(DASS_21_ITEMS, timings, MIN_SECONDS):
        ratio = sec / shortest
        if min_seconds <= sec <= 120 and ratio >= 2.5 * pace:
            paired.append((ratio, {
                "id": item["id"],
                "subscale": item["subscale"],
                "text": item["text"],
                "seconds": round(sec, 1),
            }))

    paired.sort(key=lambda pair: pair[0], reverse=True)
    return [found for _, found in paired[:2]]


def _mentions(text: str, keyword: str, skip_negated: bool) -> bool:
    """Finds a whole word, with its common endings. Can skip "not good" and "wasn't calm"."""
    for match in re.finditer(rf"\b{re.escape(keyword)}(s|es|ed|ing|ness)?\b", text):
        before = text[: match.start()].replace("\u2019", "'")
        if not (skip_negated and re.search(r"(\b(not|no|never|nothing|cannot)|n't)(\s+\w+){0,2}\s+$", before)):
            return True
    return False


def analyze_reflection(note_text: str) -> Dict:
    """Lightweight keyword/theme scanner for the optional 2-sentence reflection box."""
    if not note_text or not note_text.strip():
        return {"has_note": False, "themes": [], "matched_keywords": []}

    text_lower = note_text.lower()
    theme_lexicon = {
        "Sleep & Exhaustion": ["sleep", "insomnia", "tired", "exhausted", "fatigue", "awake", "burnout", "burned out"],
        "Worry & Panic": ["panic", "anxious", "worried", "overthinking", "heart", "scared", "nervous", "fear"],
        "Work & Academic Pressure": ["exam", "deadline", "work", "study", "pressure", "overwhelmed", "busy", "fail"],
        "Low Mood & Isolation": ["lonely", "alone", "hopeless", "sad", "empty", "pointless", "cry", "unmotivated"],
        "Positive & Grounded": ["better", "calm", "grateful", "good", "improving", "relaxed", "hopeful", "happy"],
    }

    detected_themes = []
    matched_words = []

    for theme, keywords in theme_lexicon.items():
        hits = [kw for kw in keywords if _mentions(text_lower, kw, theme == "Positive & Grounded")]
        if hits:
            detected_themes.append(theme)
            matched_words.extend(hits)

    return {
        "has_note": True,
        "themes": detected_themes if detected_themes else ["General Reflection"],
        "matched_keywords": list(set(matched_words)),
    }


def check_reliable_change(
    current_scores: Dict[str, int],
    previous_scores: Optional[Dict[str, int]],
    previous_date: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict:
    """
    Adapts comparison framing to the actual check-in cadence (same-day, daily, or weekly)
    and flags reliable change (RELIABLE_CHANGE_POINTS or more on the doubled 0-42 subscale scores).
    """
    if not previous_scores:
        return {
            "cadence_label": "Baseline Session",
            "notes": ["This is your first check-in, so there is nothing to compare yet. Come back in a week to see what has changed."],
        }

    cadence_label = "Check-In Comparison"
    time_phrase = "since your last check-in"

    if previous_date:
        # Count calendar days, so that last night is "yesterday". Both times are the person's own.
        previous_day = datetime.strptime(previous_date, "%Y-%m-%d %H:%M").date()
        days = ((now or datetime.now()).date() - previous_day).days
        if days <= 0:
            cadence_label = "Same-Day Check-In Comparison"
            time_phrase = "since your earlier check-in today"
        elif days == 1:
            cadence_label = "Daily Check-In Comparison"
            time_phrase = "since yesterday"
        else:
            cadence_label = f"Multi-Day Comparison ({days} Days)"
            time_phrase = f"over the past {days} days"

    insights = []
    for sub in ["Depression", "Anxiety", "Stress"]:
        diff = current_scores[sub] - previous_scores[sub]
        if diff >= RELIABLE_CHANGE_POINTS:
            insights.append(f"**{sub}** went up by {diff} points {time_phrase}.")
        elif diff <= -RELIABLE_CHANGE_POINTS:
            insights.append(f"**{sub}** went down by {abs(diff)} points {time_phrase}.")

    if not insights:
        insights.append(f"No meaningful change {time_phrase} (each score moved by less than {RELIABLE_CHANGE_POINTS} points).")

    return {
        "cadence_label": cadence_label,
        "notes": insights,
    }
