# MindPulse

MindPulse is a web app for checking in on your mental wellbeing. You answer the 21 statements of the DASS-21, a standard questionnaire for depression, anxiety and stress, and see where you stand and how that changes over time.

**Live app: [mindpulse-21.streamlit.app](https://mindpulse-21.streamlit.app)**. You can try it as a guest, without an account.

It is for anyone aged 14 or older who wants to reflect on their past week. It is not a diagnosis.

<img src="docs/results.png" width="560" alt="Results page with a score scale each for depression, anxiety and stress, the change since last time, and an illustrated activity">

*The screenshots use a sample account with made-up answers.*

## What it does

- **Asks one statement at a time.** Nothing is selected for you, so a skipped statement can't count as a 0.
- **Shows each score on its own scale**, with the severity levels marked and your last check-in beside it.
- **Tracks change over time** and only reports a change big enough to matter.
- **Suggests something to try**, based on the area that stands out most.
- **Notices careless answers** and says so, instead of treating the scores as real.
- **Shows helplines first** when the answers or the note suggest someone may need support. They can also be opened from the home and results pages.
- **Keeps history private to each account**, with passwords stored only as salted hashes. You can delete your account and everything in it.

| Answering | History |
| --- | --- |
| ![A statement with four answers, from 0 to 3](docs/question.png) | ![Line charts of depression, anxiety and stress over five check-ins](docs/history.png) |

## How the scoring works

Each answer is worth 0 to 3 points. Seven statements belong to each area. Their points are added up and doubled, so that the scores can be compared with the original 42-statement version. Each score runs from 0 to 42.

| Level | Depression | Anxiety | Stress |
| --- | --- | --- | --- |
| Normal | 0-9 | 0-7 | 0-14 |
| Mild | 10-13 | 8-9 | 15-18 |
| Moderate | 14-20 | 10-14 | 19-25 |
| Severe | 21-27 | 15-19 | 26-33 |
| Extremely severe | 28-42 | 20-42 | 34-42 |

A score has to move by at least 8 points before the app says it went up or down. This is the 4-point threshold that NovoPsych gives for undoubled scores, doubled to match.

Helplines appear at the top of the results if any score is severe or extremely severe, if "I felt that life was meaningless" is answered 2 or 3, or if the note contains wording about suicide or self-harm.

## How it notices careless answers

Clicking through without reading still produces a score, so the app looks for four signs:

1. **Speed.** More than half of the statements were answered faster than they can be read. The limit depends on the length of each statement.
2. **The same answer over and over.** The same answer, other than 0, was given 7 or more times in a row. All zeros count only if they were also rushed, because a good week can honestly look like that.
3. **A repeating pattern**, such as 1, 2, 1, 2, that runs for at least 10 answers.
4. **Contradictions.** Statements that mean nearly the same thing got opposite answers, in at least two of three pairs.

If any sign is found, a warning and a retake button appear above the scores. The app also leaves out the "Since last time" section. A retake replaces the careless check-in.

These limits were chosen for this app. They have not been tested in a study.

<img src="docs/careless-answers.png" width="560" alt="Results page saying &quot;These scores may not mean much&quot; after the same answer was clicked 21 times">

## Limits

- **It can't diagnose anything.** The DASS-21 measures how strong symptoms have been over the past week. Only a professional can make a diagnosis.
- **It relies on honest answers.** The checks above catch obvious clicking through, not every careless or untrue answer.
- **Notes are matched by keywords.** The app doesn't understand what a note means, so it can miss things or show helplines when they aren't needed.
- **Helplines are mostly for Pakistan.** Elsewhere, it points to [findahelpline.com](https://findahelpline.com).
- **Refreshing the page signs you out** and loses an unfinished check-in.
- **Password reset needs an email account to be set up.** Until then, the app says the feature is in progress.
- **Whoever runs the app can read its database**, including scores and notes.

## How it is built

The app is written in Python with Streamlit. Charts use Plotly, and data is stored through SQLAlchemy in Postgres, or in SQLite when run locally.

| File | What it holds |
| --- | --- |
| `app.py` | The screens and the steps between them |
| `core_engine.py` | Statements, scoring, careless-answer checks and support rules |
| `storage.py` | Accounts, passwords and saved check-ins |
| `ui.py` | Page styles, score scales and the history chart |
| `tips.py` | The illustrated activities |
| `mailer.py` | Password reset emails |
| `settings.py` | Reads settings and secrets |
| `test_app.py` | Automated tests |

## Run it locally

    pip install -r requirements.txt
    streamlit run app.py

Without a database setting, accounts and check-ins go to `dass_data.db` in this folder.

## Publish it on Streamlit Community Cloud

1. Create a free Postgres database, for example at [Neon](https://neon.com), and copy its connection string.
2. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub. If the app is not listed, create it from this repository with `app.py` as the main file.
3. In the app's settings, open Secrets and add the line from `.streamlit/secrets.toml.example` with your connection string.
4. To let people reset forgotten passwords, also add `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` from the same example file. The Gmail account needs 2-Step Verification before Google offers app passwords.
5. Open the app. If the "No online database is connected" message is gone, the setting was found.

Never commit the connection string. Anyone who has it can read every check-in.
The app creates its tables the first time it connects.

## Test

    python -m unittest

Set `TEST_DATABASE_URL` to run the tests on Postgres. That database is wiped.

## Sources

- Lovibond, S.H. & Lovibond, P.F. (1995). *Manual for the Depression Anxiety Stress Scales* (2nd ed.). Sydney: Psychology Foundation. [dass.psy.unsw.edu.au](https://dass.psy.unsw.edu.au)
- NovoPsych. [DASS-21 scoring, severity levels and change thresholds](https://novopsych.com/assessments/depression/depression-anxiety-stress-scales-short-form-dass-21/)
- Typeface: Atkinson Hyperlegible Next, under the [licence in this repository](static/atkinson-hyperlegible-next-LICENSE.txt).
