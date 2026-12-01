from __future__ import annotations

import email
import imaplib
import json
from email.header import decode_header
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from chappie_core.connectors.base import ConnectorBase, ConnectorResult
from chappie_core.connectors.registry import register_connector


def _decode_header(value: Optional[str]) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded: List[str] = []
    for part, encoding in parts:
        if isinstance(part, bytes):
            decoded.append(part.decode(encoding or "utf-8", errors="ignore"))
        else:
            decoded.append(str(part))
    return " ".join(decoded).strip()


def _extract_text(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            if content_type == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
        return ""
    payload = msg.get_payload(decode=True)
    if not payload:
        return ""
    return payload.decode(msg.get_content_charset() or "utf-8", errors="ignore")


def _load_state(path: Path) -> Set[str]:
    if not path.exists():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    if isinstance(payload, list):
        return {str(item) for item in payload}
    return set()


def _save_state(path: Path, seen: Set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(seen), ensure_ascii=True, indent=2), encoding="utf-8")


@register_connector
class EmailConnector(ConnectorBase):
    name = "email"
    description = "Fetch IMAP email headers + body into JSON files (no attachments)."
    requires_network = True

    def run(self, *, dry_run: bool, **kwargs: Any) -> ConnectorResult:
        host = str(self.config.get("host") or "").strip()
        user = str(self.config.get("user") or "").strip()
        password = str(self.config.get("password") or "").strip()
        if not (host and user and password):
            return ConnectorResult(
                connector=self.name,
                status="error",
                message="Missing host/user/password in connector config.",
            )

        if dry_run:
            return ConnectorResult(
                connector=self.name,
                status="dry_run",
                message="dry_run",
                data={"host": host, "user": user},
            )

        if self.network_policy is None:
            return ConnectorResult(
                connector=self.name,
                status="error",
                message="Network policy is required for email connector access.",
            )

        port = int(self.config.get("port", 993) or 993)
        mailbox = str(self.config.get("mailbox") or "INBOX")
        limit = int(self.config.get("limit", 10) or 10)
        unseen_only = bool(self.config.get("unseen_only", True))
        output_dir = Path(
            str(self.config.get("output_dir") or "storage/connectors/email")
        ).expanduser()
        output_dir.mkdir(parents=True, exist_ok=True)
        state_path = Path(
            str(self.config.get("state_path") or "storage/connectors/email_state.json")
        )
        seen = _load_state(state_path)

        use_ssl = bool(self.config.get("ssl", True))
        scheme = "https" if use_ssl else "http"
        safe_url, reason = self.network_policy.check_url(
            f"{scheme}://{host}:{port}",
            context="email_imap",
            action="network.email",
        )
        if not safe_url:
            return ConnectorResult(
                connector=self.name,
                status="error",
                message=f"Network policy blocked email connector: {reason}",
            )

        if use_ssl:
            client = imaplib.IMAP4_SSL(host, port)
        else:
            client = imaplib.IMAP4(host, port)

        client.login(user, password)
        client.select(mailbox)
        criteria = "UNSEEN" if unseen_only else "ALL"
        status, data = client.search(None, criteria)
        if status != "OK":
            client.logout()
            return ConnectorResult(
                connector=self.name,
                status="error",
                message=f"IMAP search failed: {status}",
            )

        ids = data[0].split()
        fetched = 0
        stored: List[str] = []

        for msg_id in reversed(ids):
            if fetched >= limit:
                break
            msg_id_str = msg_id.decode("utf-8", errors="ignore")
            if msg_id_str in seen:
                continue
            status, msg_data = client.fetch(msg_id, "(BODY.PEEK[])")
            if status != "OK" or not msg_data:
                continue
            raw = msg_data[0][1]
            msg = email.message_from_bytes(raw)
            payload = {
                "id": msg_id_str,
                "subject": _decode_header(msg.get("Subject")),
                "from": _decode_header(msg.get("From")),
                "to": _decode_header(msg.get("To")),
                "date": _decode_header(msg.get("Date")),
                "body": _extract_text(msg),
            }
            output_path = output_dir / f"email_{msg_id_str}.json"
            output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            stored.append(str(output_path))
            seen.add(msg_id_str)
            fetched += 1

        client.logout()
        _save_state(state_path, seen)

        return ConnectorResult(
            connector=self.name,
            status="ok",
            message="completed",
            data={"stored": stored, "fetched": fetched},
        )
