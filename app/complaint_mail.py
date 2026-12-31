"""Transactional complaint mail. Store the event, never a copy of the case text."""

import asyncio
from datetime import timedelta, timezone
from html import escape
import logging

import httpx
from sqlalchemy import select, update

from app.auth_router import send_webhook_email
from app.config import get_settings
from app.db import AdminComplaint, AdminComplaintUpdate, ComplaintMail, SecurityUser, get_session_factory, utcnow

logger = logging.getLogger(__name__)
STATUS = {
    "received": ("Received", "The Security Auditor has received your complaint. Keep this number for tracking."),
    "under_progress": ("In progress", "Your complaint is being reviewed. Check the portal for updates."),
    "details_requested": ("Details requested", "Please open the complaint and reply to the auditor’s request in the portal."),
    "resolved": ("Resolved", "The auditor has recorded a resolution. Open your complaint to read the outcome."),
}


def render_mail(number, status, registered, created_at):
    label, guidance = STATUS[status]
    title = "Complaint registered" if registered else "Complaint status updated"
    when = (created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at)
    when = when.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y, %H:%M IST")
    subject = f"DRISHTI | {title} | {number} | {label}"
    body = f"""<div style="font:15px/1.6 Arial,sans-serif;color:#20364b;max-width:580px;margin:auto">
    <div style="background:#173b5a;color:white;padding:16px 22px"><strong>DRISHTI</strong> &nbsp; / &nbsp; Security Auditor</div>
    <div style="padding:22px;border:1px solid #dce4ec">
    <h2 style="margin:0 0 16px">{title}</h2>
    <div style="background:#f3f6f9;padding:16px">Complaint number &nbsp; <strong>{escape(number)}</strong><br>
    Status &nbsp; <strong>{label}</strong><br>Recorded &nbsp; {when}</div>
    <p>{guidance}</p><p>Sign in to DRISHTI and select <strong>Complaint to Admin</strong>.
    Search for the complaint number above to view the latest status and conversation.</p>
    <p style="color:#526477;font-size:13px">For your privacy, complaint details are only available after sign-in.
    Do not reply with passwords, verification codes or evidence.</p></div></div>"""
    return subject, body


async def deliver(update_id: int) -> None:
    """Commit the send intent before HTTP. Never replay an ambiguous delivery."""
    factory = get_session_factory()
    now = utcnow()
    async with factory() as db:
        claimed = await db.execute(
            update(ComplaintMail)
            .where(ComplaintMail.update_id == update_id, ComplaintMail.next_attempt <= now,
                   ComplaintMail.state.in_(("queued", "retrying")), ComplaintMail.attempts < 3)
            .values(state="sending", next_attempt=now + timedelta(minutes=5), attempts=ComplaintMail.attempts + 1)
        )
        if not claimed.rowcount:
            return
        mail, event, case, email = (await db.execute(
            select(ComplaintMail, AdminComplaintUpdate, AdminComplaint, SecurityUser.email)
            .join(AdminComplaintUpdate, AdminComplaintUpdate.id == ComplaintMail.update_id)
            .join(AdminComplaint, AdminComplaint.id == AdminComplaintUpdate.complaint_pk)
            .outerjoin(SecurityUser, SecurityUser.username == AdminComplaint.reporter_username)
            .where(ComplaintMail.update_id == update_id)
        )).one()
        await db.commit()

    state, retry = "sent", None
    try:
        if not email:
            raise ValueError("No registered address")
        subject, body = render_mail(case.complaint_id, event.status, mail.registered, event.created_at)
        await send_webhook_email(email, subject, body, get_settings())
    except Exception as exc:
        logger.warning("Complaint mail event %s failed (%s)", update_id, type(exc).__name__)
        # A read timeout or a lost acknowledgement can follow a successful send.
        # Only retry transport failures known to happen before dispatch.
        cause = exc.__cause__ or exc
        before_send = isinstance(cause, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))
        if before_send:
            # A failed redirect can occur after the original POST was accepted.
            try:
                request = cause.request
            except RuntimeError:
                before_send = False
            else:
                before_send = request.method == "POST" and request.url == httpx.URL(get_settings().OTP_WEBHOOK_URL)
        state = "failed" if before_send or not email or getattr(exc, "status_code", None) == 503 else "unknown"
        if before_send and mail.attempts < 3:
            state = "retrying"
            retry = utcnow() + timedelta(minutes=mail.attempts * 2)

    async with factory() as db:
        await db.execute(update(ComplaintMail).where(
            ComplaintMail.update_id == update_id, ComplaintMail.attempts == mail.attempts
        ).values(state=state, next_attempt=retry))
        await db.commit()


async def send_pending(update_id: int) -> None:
    try:
        await deliver(update_id)
    except Exception:
        logger.exception("Could not process complaint mail event %s", update_id)


async def retry_worker() -> None:
    """Recover queued notifications after restarts and transient service failures."""
    while True:
        await asyncio.sleep(60)
        try:
            async with get_session_factory()() as db:
                # A worker may have stopped after dispatch but before recording the result.
                await db.execute(update(ComplaintMail).where(
                    ComplaintMail.state == "sending", ComplaintMail.next_attempt <= utcnow()
                ).values(state="unknown", next_attempt=None))
                await db.commit()
                ids = (await db.scalars(select(ComplaintMail.update_id)
                    .where(ComplaintMail.state.in_(("queued", "retrying")), ComplaintMail.next_attempt <= utcnow())
                    .order_by(ComplaintMail.next_attempt).limit(25))).all()
            for update_id in ids:
                await send_pending(update_id)
        except Exception:
            logger.exception("Could not read pending complaint mail")
