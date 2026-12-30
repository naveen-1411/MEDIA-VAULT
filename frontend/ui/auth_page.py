"""Streamlit authentication pages."""

from __future__ import annotations

import streamlit as st

from backend.database.connection import close_session

from backend.authentication.auth_manager import AuthenticationError


def render_auth(auth) -> bool:
    if st.session_state.get("auth_session_id"):
        active = auth.session_manager.get_active(st.session_state["auth_session_id"])
        if active:
            return True
        st.session_state.pop("auth_session_id", None)

    st.markdown("## Account access")
    tabs = st.tabs(["Login", "Register", "Verify email", "Forgot password"])

    with tabs[0]:
        email = st.text_input("Email", key="login_email")
        password = st.text_input("Password", type="password", key="login_password")
        if st.button("Login", type="primary", key="login_button"):
            try:
                st.session_state["auth_session_id"] = auth.login(email, password)
                st.rerun()
            except (AuthenticationError, RuntimeError) as exc:
                st.error(str(exc))

    with tabs[1]:
        name = st.text_input("Name", key="signup_name")
        email = st.text_input("Email", key="signup_email")
        password = st.text_input("Password", type="password", key="signup_password")
        confirmation = st.text_input("Confirm password", type="password", key="signup_confirmation")
        st.caption(
            "Password must be at least 8 characters and include uppercase, lowercase, and digit characters."
        )
        if password and (
            len(password) < 8
            or not any(character.isupper() for character in password)
            or not any(character.islower() for character in password)
            or not any(character.isdigit() for character in password)
        ):
            st.error(
                "Password must be at least 8 characters and include uppercase, lowercase, and digit characters."
            )
        if confirmation:
            if password == confirmation:
                st.success("Passwords match.")
            else:
                st.error("Passwords do not match.")
        if st.button("Create account", key="signup_button"):
            try:
                user_id = auth.signup(name, email, password, confirmation)
                st.session_state["pending_user_id"] = user_id
                st.success("Account created. Check email for a verification code.")
            except (AuthenticationError, RuntimeError) as exc:
                st.error(str(exc))

    with tabs[2]:
        pending = st.session_state.get("pending_user_id")
        if pending:
            st.caption("Verification code expires in five minutes.")
        otp = st.text_input("Verification OTP", key="verify_otp")
        if st.button("Verify email", key="verify_button"):
            if not pending:
                st.error("No pending registration.")
            elif auth.verify_email(pending, otp):
                st.success("Email verified. You can log in.")
            else:
                st.error("Verification failed or code is expired.")

    with tabs[3]:
        reset_email = st.text_input("Account email", key="reset_email")
        reset_otp = st.text_input("Reset OTP", key="reset_otp")
        new_password = st.text_input("New password", type="password", key="reset_password")
        new_confirmation = st.text_input("Confirm new password", type="password", key="reset_confirmation")
        st.caption(
            "Password must be at least 8 characters and include uppercase, lowercase, and digit characters."
        )
        if new_password and (
            len(new_password) < 8
            or not any(character.isupper() for character in new_password)
            or not any(character.islower() for character in new_password)
            or not any(character.isdigit() for character in new_password)
        ):
            st.error(
                "Password must be at least 8 characters and include uppercase, lowercase, and digit characters."
            )
        if new_confirmation:
            if new_password == new_confirmation:
                st.success("Passwords match.")
            else:
                st.error("Passwords do not match.")
        if st.button("Send reset OTP", key="send_reset"):
            try:
                auth.request_password_reset(reset_email)
                st.success("If the account exists, an OTP will be sent.")
            except (AuthenticationError, RuntimeError) as exc:
                st.error(str(exc))
        if st.button("Reset password", key="reset_button"):
            try:
                if auth.reset_password(reset_email, reset_otp, new_password, new_confirmation):
                    st.success("Password reset. You can log in.")
                else:
                    st.error("Password reset failed.")
            except (AuthenticationError, RuntimeError) as exc:
                st.error(str(exc))

    return False


def logout(auth) -> None:
    session_id = st.session_state.get("auth_session_id")
    db_session = st.session_state.pop("db_session", None)
    try:
        if session_id:
            auth.session_manager.logout(session_id)
    except Exception:
        st.error("Logout could not be completed; the local session was cleared.")
    finally:
        close_session(db_session)
        st.session_state.pop("auth_session_id", None)
        st.rerun()
