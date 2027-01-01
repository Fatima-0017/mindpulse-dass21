# MindPulse

A DASS-21 check-in app built with Streamlit. It is for self-reflection, not diagnosis.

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
