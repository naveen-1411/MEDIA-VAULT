"""Resend email delivery service."""

import os

import httpx


class EmailService:
    def send_otp(self, email: str, otp: str, purpose: str) -> None:
        environment = os.getenv("APP_ENV", "").strip().lower()
        resend_enabled = os.getenv("RESEND_ENABLED", "false").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

        if environment == "production":
            if not resend_enabled:
                raise RuntimeError("Resend email delivery is disabled")
            api_key = os.getenv("RESEND_API_KEY")
            from_email = os.getenv("RESEND_FROM_EMAIL")
            if not api_key or not from_email:
                raise RuntimeError("Resend email delivery is not configured")
        elif environment not in {"development", "test"}:
            raise RuntimeError("APP_ENV must be explicitly set to development, test, or production")
        elif not resend_enabled:
            print(f"[local OTP] {email}: {otp} ({purpose})")
            return
        else:
            api_key = os.getenv("RESEND_API_KEY")
            from_email = os.getenv("RESEND_FROM_EMAIL")
            if not api_key or not from_email:
                raise RuntimeError("Resend is not configured")

        try:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "from": from_email,
                    "to": [email],
                    "subject": "Your verification code" if purpose == "verify" else "Your password reset code",
                    "text": f"Your code is {otp}. It expires in 5 minutes.",
                },
                timeout=10,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise RuntimeError("Email delivery failed") from exc
