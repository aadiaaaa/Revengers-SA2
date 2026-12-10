"""Pluggable SMS provider abstraction supporting free MockSmsProvider and env-configured Twilio / MSG91 adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

import httpx

from app.config import settings


class SmsProviderError(RuntimeError):
    """Raised when an SMS provider configuration is missing or transport fails."""


@dataclass(frozen=True)
class SmsDispatchResult:
    provider_name: str
    recipient: str
    segment_index: int
    segment_total: int
    message_id: str
    status: str  # "sent" | "failed"
    dispatched_at: str
    error_detail: str | None = None


class SmsProvider(ABC):
    provider_name: str

    @abstractmethod
    def send_sms(
        self,
        *,
        to_number: str,
        body: str,
        segment_index: int = 1,
        segment_total: int = 1,
    ) -> SmsDispatchResult:
        raise NotImplementedError


class MockSmsProvider(SmsProvider):
    """Free development & demo SMS transport capturing dispatches cleanly without paid keys."""

    provider_name = "mock"
    _outbox: list[dict[str, object]] = []

    def send_sms(
        self,
        *,
        to_number: str,
        body: str,
        segment_index: int = 1,
        segment_total: int = 1,
    ) -> SmsDispatchResult:
        msg_id = f"MOCK-SMS-{uuid.uuid4().hex[:10].upper()}"
        ts = datetime.now(timezone.utc).isoformat()
        self._outbox.append(
            {
                "message_id": msg_id,
                "to": to_number,
                "segment_index": segment_index,
                "segment_total": segment_total,
                "body": body,
                "dispatched_at": ts,
            }
        )
        return SmsDispatchResult(
            provider_name=self.provider_name,
            recipient=to_number,
            segment_index=segment_index,
            segment_total=segment_total,
            message_id=msg_id,
            status="sent",
            dispatched_at=ts,
        )

    @classmethod
    def get_outbox(cls) -> list[dict[str, object]]:
        return list(cls._outbox)

    @classmethod
    def clear_outbox(cls) -> None:
        cls._outbox.clear()


class TwilioSmsProvider(SmsProvider):
    """Twilio REST API SMS adapter (all credentials exclusively from environment variables)."""

    provider_name = "twilio"

    def send_sms(
        self,
        *,
        to_number: str,
        body: str,
        segment_index: int = 1,
        segment_total: int = 1,
    ) -> SmsDispatchResult:
        sid = settings.twilio_account_sid
        token = settings.twilio_auth_token
        from_num = settings.twilio_from_number
        if not sid or not token or not from_num:
            raise SmsProviderError(
                "Twilio SMS provider selected but TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / TWILIO_FROM_NUMBER are not configured."
            )
        ts = datetime.now(timezone.utc).isoformat()
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        try:
            with httpx.Client(timeout=10.0) as client:
                res = client.post(
                    url,
                    data={"From": from_num, "To": to_number, "Body": body},
                    auth=(sid, token),
                )
            res.raise_for_status()
            payload = res.json()
            return SmsDispatchResult(
                provider_name=self.provider_name,
                recipient=to_number,
                segment_index=segment_index,
                segment_total=segment_total,
                message_id=str(payload.get("sid", "")),
                status="sent",
                dispatched_at=ts,
            )
        except Exception as exc:
            return SmsDispatchResult(
                provider_name=self.provider_name,
                recipient=to_number,
                segment_index=segment_index,
                segment_total=segment_total,
                message_id=f"TWILIO-ERR-{uuid.uuid4().hex[:8]}",
                status="failed",
                dispatched_at=ts,
                error_detail=str(exc),
            )


class Msg91SmsProvider(SmsProvider):
    """MSG91 SMS adapter (all credentials exclusively from environment variables)."""

    provider_name = "msg91"

    def send_sms(
        self,
        *,
        to_number: str,
        body: str,
        segment_index: int = 1,
        segment_total: int = 1,
    ) -> SmsDispatchResult:
        auth_key = settings.msg91_auth_key
        sender_id = settings.msg91_sender_id
        if not auth_key or not sender_id:
            raise SmsProviderError(
                "MSG91 SMS provider selected but MSG91_AUTH_KEY / MSG91_SENDER_ID are not configured."
            )
        ts = datetime.now(timezone.utc).isoformat()
        try:
            with httpx.Client(timeout=10.0) as client:
                res = client.post(
                    "https://control.msg91.com/api/v5/flow/",
                    headers={"authkey": auth_key, "Content-Type": "application/json"},
                    json={"sender": sender_id, "mobiles": to_number, "message": body},
                )
            res.raise_for_status()
            payload = res.json()
            return SmsDispatchResult(
                provider_name=self.provider_name,
                recipient=to_number,
                segment_index=segment_index,
                segment_total=segment_total,
                message_id=str(payload.get("request_id", uuid.uuid4().hex[:10])),
                status="sent",
                dispatched_at=ts,
            )
        except Exception as exc:
            return SmsDispatchResult(
                provider_name=self.provider_name,
                recipient=to_number,
                segment_index=segment_index,
                segment_total=segment_total,
                message_id=f"MSG91-ERR-{uuid.uuid4().hex[:8]}",
                status="failed",
                dispatched_at=ts,
                error_detail=str(exc),
            )


def get_sms_provider(provider_override: str | None = None) -> SmsProvider:
    choice = (provider_override or settings.sms_provider or "mock").strip().lower()
    if choice == "twilio":
        return TwilioSmsProvider()
    if choice == "msg91":
        return Msg91SmsProvider()
    return MockSmsProvider()
