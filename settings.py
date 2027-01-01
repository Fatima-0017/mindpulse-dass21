import os

import streamlit as st


def setting(name: str) -> str:
    """Reads an environment variable or, failing that, a Streamlit secret."""
    value = os.environ.get(name, "")
    if not value:
        try:
            value = st.secrets.get(name, "")
        except FileNotFoundError:  # no secrets file, as in local development
            value = ""
    return value.strip()
