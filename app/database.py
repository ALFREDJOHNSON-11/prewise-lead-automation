
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from app.models import LeadInput, LeadStatus


# ==================================================
# CONFIGURATION
# ==================================================

DB_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "leads.db"
)

MAX_AUTOMATED_MESSAGES_PER_LEAD = 2


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ==================================================
# DATABASE CONNECTION
# ==================================================

@contextmanager
def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(
        str(DB_PATH),
        timeout=10,
    )

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")

    try:
        yield conn
    finally:
        conn.close()


# ==================================================
# INITIALISE DATABASE
# ==================================================

def init_db() -> None:

    with get_connection() as conn:

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                external_id TEXT,
                name TEXT NOT NULL,
                email TEXT,
                email_norm TEXT,
                phone TEXT,
                phone_norm TEXT,
                message TEXT NOT NULL,
                qualification_json TEXT NOT NULL DEFAULT '{}',
                score TEXT,
                reason TEXT,
                confidence REAL NOT NULL DEFAULT 0
                    CHECK (confidence >= 0 AND confidence <= 1),
                status TEXT NOT NULL DEFAULT 'New',
                owner TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_leads_email
            ON leads(email_norm);

            CREATE INDEX IF NOT EXISTS idx_leads_phone
            ON leads(phone_norm);

            CREATE INDEX IF NOT EXISTS idx_leads_status
            ON leads(status);

            CREATE UNIQUE INDEX IF NOT EXISTS idx_source_external_id
            ON leads(source, external_id)
            WHERE external_id IS NOT NULL;

            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY (lead_id) REFERENCES leads(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_activities_lead
            ON activities(lead_id);

            CREATE TABLE IF NOT EXISTS webhook_events (
                idempotency_key TEXT PRIMARY KEY,
                lead_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (lead_id) REFERENCES leads(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id TEXT NOT NULL,
                action_type TEXT NOT NULL,
                message TEXT,
                delivery_status TEXT NOT NULL,
                idempotency_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                FOREIGN KEY (lead_id) REFERENCES leads(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_actions_lead
            ON actions(lead_id);
            """
        )

        conn.commit()


# ==================================================
# NORMALISE CONTACT DETAILS
# ==================================================

def normalize_email(email: Optional[str]) -> Optional[str]:

    return email.strip().lower() if email else None


def normalize_phone(phone: Optional[str]) -> Optional[str]:

    if not phone:
        return None

    digits = re.sub(r"\D", "", phone)

    return digits if len(digits) >= 7 else None


# ==================================================
# CONVERT DATABASE ROW
# ==================================================

def row_to_dict(row: sqlite3.Row) -> dict:

    result = dict(row)

    result["qualification"] = json.loads(
        result.pop("qualification_json")
    )

    result.pop("email_norm", None)
    result.pop("phone_norm", None)

    return result


# ==================================================
# ACTIVITY HISTORY
# ==================================================

def record_activity(
    conn: sqlite3.Connection,
    lead_id: str,
    event_type: str,
    details: Optional[dict] = None,
) -> None:

    conn.execute(
        """
        INSERT INTO activities
        (lead_id, event_type, details_json, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (
            lead_id,
            event_type,
            json.dumps(details or {}),
            utc_now(),
        ),
    )


# ==================================================
# FIND EXISTING LEADS
# ==================================================

def find_by_external_id(
    conn: sqlite3.Connection,
    source: str,
    external_id: Optional[str],
):

    if not external_id:
        return None

    return conn.execute(
        """
        SELECT * FROM leads
        WHERE source = ? AND external_id = ?
        """,
        (source, external_id),
    ).fetchone()


def find_by_email(
    conn: sqlite3.Connection,
    email_norm: Optional[str],
):

    if not email_norm:
        return None

    return conn.execute(
        """
        SELECT * FROM leads
        WHERE email_norm = ?
        """,
        (email_norm,),
    ).fetchone()


def find_by_phone(
    conn: sqlite3.Connection,
    phone_norm: Optional[str],
):

    if not phone_norm:
        return None

    return conn.execute(
        """
        SELECT * FROM leads
        WHERE phone_norm = ?
        """,
        (phone_norm,),
    ).fetchone()


# ==================================================
# CONSERVATIVE DUPLICATE RESOLUTION
# ==================================================

def resolve_duplicate(
    conn: sqlite3.Connection,
    email_norm: Optional[str],
    phone_norm: Optional[str],
):

    email_match = find_by_email(conn, email_norm)
    phone_match = find_by_phone(conn, phone_norm)

    if (
        email_match
        and phone_match
        and email_match["id"] != phone_match["id"]
    ):
        raise ValueError(
            "Email and phone match different leads. "
            "Human review is required."
        )

    existing = email_match or phone_match

    if existing is None:
        return None, None

    old_email = existing["email_norm"]
    old_phone = existing["phone_norm"]

    if (
        email_norm
        and old_email
        and email_norm != old_email
    ):
        raise ValueError(
            "The matched phone belongs to a lead with "
            "a different email. Human review is required."
        )

    if (
        phone_norm
        and old_phone
        and phone_norm != old_phone
    ):
        raise ValueError(
            "The matched email belongs to a lead with "
            "a different phone. Human review is required."
        )

    if email_match and phone_match:
        matched_by = "email_and_phone"
    elif email_match:
        matched_by = "email"
    else:
        matched_by = "phone"

    return existing, matched_by


# ==================================================
# CREATE OR RETRIEVE LEAD
# ==================================================

def create_or_get_lead(
    lead: LeadInput,
    idempotency_key: Optional[str] = None,
) -> tuple[dict, bool]:

    init_db()

    email = str(lead.email) if lead.email else None
    email_norm = normalize_email(email)
    phone_norm = normalize_phone(lead.phone)
    source = lead.source.value

    with get_connection() as conn:

        try:

            conn.execute("BEGIN IMMEDIATE")

            # Check repeated webhook.
            if idempotency_key:

                event = conn.execute(
                    """
                    SELECT lead_id FROM webhook_events
                    WHERE idempotency_key = ?
                    """,
                    (idempotency_key,),
                ).fetchone()

                if event:

                    row = conn.execute(
                        "SELECT * FROM leads WHERE id = ?",
                        (event["lead_id"],),
                    ).fetchone()

                    if row is None:
                        raise RuntimeError(
                            "Webhook references missing lead."
                        )

                    conn.commit()

                    return row_to_dict(row), False

            # Check source-specific external ID.
            external_match = find_by_external_id(
                conn,
                source,
                lead.external_id,
            )

            if external_match:

                old_email = external_match["email_norm"]
                old_phone = external_match["phone_norm"]

                if (
                    email_norm
                    and old_email
                    and email_norm != old_email
                ):
                    raise ValueError(
                        "Repeated external ID has a conflicting email."
                    )

                if (
                    phone_norm
                    and old_phone
                    and phone_norm != old_phone
                ):
                    raise ValueError(
                        "Repeated external ID has a conflicting phone."
                    )

                lead_id = external_match["id"]

                record_activity(
                    conn,
                    lead_id,
                    "duplicate_webhook_received",
                    {"source": source},
                )

                created = False

            else:

                # Resolve identity using email and phone.
                existing, matched_by = resolve_duplicate(
                    conn,
                    email_norm,
                    phone_norm,
                )

                if existing:

                    lead_id = existing["id"]

                    conn.execute(
                        """
                        UPDATE leads
                        SET
                            email = COALESCE(email, ?),
                            email_norm = COALESCE(email_norm, ?),
                            phone = COALESCE(phone, ?),
                            phone_norm = COALESCE(phone_norm, ?),
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            email,
                            email_norm,
                            lead.phone,
                            phone_norm,
                            utc_now(),
                            lead_id,
                        ),
                    )

                    record_activity(
                        conn,
                        lead_id,
                        "duplicate_received",
                        {
                            "incoming_source": source,
                            "external_id": lead.external_id,
                            "matched_by": matched_by,
                        },
                    )

                    created = False

                else:

                    lead_id = str(uuid4())
                    timestamp = utc_now()

                    conn.execute(
                        """
                        INSERT INTO leads (
                            id, source, external_id, name,
                            email, email_norm,
                            phone, phone_norm,
                            message, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            lead_id,
                            source,
                            lead.external_id,
                            lead.name,
                            email,
                            email_norm,
                            lead.phone,
                            phone_norm,
                            lead.message,
                            timestamp,
                            timestamp,
                        ),
                    )

                    record_activity(
                        conn,
                        lead_id,
                        "lead_created",
                        {"source": source},
                    )

                    created = True

            # Store idempotency key.
            if idempotency_key:

                conn.execute(
                    """
                    INSERT INTO webhook_events
                    (idempotency_key, lead_id, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (idempotency_key, lead_id, utc_now()),
                )

            row = conn.execute(
                "SELECT * FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            conn.commit()

            return row_to_dict(row), created

        except Exception:

            conn.rollback()
            raise


# ==================================================
# VALID LEAD STATUS TRANSITIONS
# ==================================================

ALLOWED_TRANSITIONS = {

    LeadStatus.NEW: {
        LeadStatus.QUALIFYING,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
    },

    LeadStatus.QUALIFYING: {
        LeadStatus.SCORED,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
    },

    LeadStatus.SCORED: {
        LeadStatus.FOLLOW_UP_SENT,
        LeadStatus.HANDED_OVER,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },

    LeadStatus.FOLLOW_UP_SENT: {
        LeadStatus.HANDED_OVER,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },

    LeadStatus.HANDED_OVER: {
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },

    LeadStatus.CLOSED: set(),

    LeadStatus.OPTED_OUT: set(),
}


# ==================================================
# CHANGE LEAD STATUS
# ==================================================

def transition_status(
    lead_id: str,
    new_status: LeadStatus,
    reason: Optional[str] = None,
) -> dict:

    init_db()

    with get_connection() as conn:

        try:

            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute(
                "SELECT * FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            if row is None:
                raise ValueError("Lead not found.")

            current_status = LeadStatus(row["status"])

            if current_status == new_status:

                conn.commit()
                return row_to_dict(row)

            allowed = ALLOWED_TRANSITIONS[current_status]

            if new_status not in allowed:

                raise ValueError(
                    f"Invalid status transition: "
                    f"{current_status.value} -> {new_status.value}"
                )

            conn.execute(
                """
                UPDATE leads
                SET status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_status.value,
                    utc_now(),
                    lead_id,
                ),
            )

            record_activity(
                conn,
                lead_id,
                "status_changed",
                {
                    "from": current_status.value,
                    "to": new_status.value,
                    "reason": reason,
                },
            )

            updated = conn.execute(
                "SELECT * FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            conn.commit()

            return row_to_dict(updated)

        except Exception:

            conn.rollback()
            raise


# ==================================================
# SAVE AI QUALIFICATION
# ==================================================

def save_qualification(
    lead_id: str,
    qualification: dict,
    model_name: Optional[str] = None,
    prompt_version: str = "1.0",
) -> dict:

    init_db()

    with get_connection() as conn:

        try:

            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute(
                "SELECT id FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            if row is None:
                raise ValueError("Lead not found.")

            conn.execute(
                """
                UPDATE leads
                SET qualification_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(qualification),
                    utc_now(),
                    lead_id,
                ),
            )

            record_activity(
                conn,
                lead_id,
                "qualification_completed",
                {
                    "confidence": qualification.get("confidence"),
                    "missing_critical_fields": (
                        qualification.get("missing_critical_fields", [])
                    ),
                    "requires_human_review": (
                        qualification.get("requires_human_review", False)
                    ),
                    "prompt_version": prompt_version,
                    "model": model_name,
                },
            )

            updated = conn.execute(
                "SELECT * FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            conn.commit()

            return row_to_dict(updated)

        except Exception:

            conn.rollback()
            raise


# ==================================================
# SAVE LEAD SCORING RESULT
# ==================================================

def save_score(
    lead_id: str,
    score: str,
    reason: str,
    confidence: float,
    signals: Optional[dict] = None,
    rubric_version: str = "1.0",
) -> dict:

    init_db()

    if score not in {"Hot", "Warm", "Cold"}:
        raise ValueError("Invalid lead score.")

    if not 0 <= confidence <= 1:
        raise ValueError("Confidence must be between 0 and 1.")

    with get_connection() as conn:

        try:

            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute(
                "SELECT * FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            if row is None:
                raise ValueError("Lead not found.")

            conn.execute(
                """
                UPDATE leads
                SET score = ?,
                    reason = ?,
                    confidence = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    score,
                    reason,
                    confidence,
                    utc_now(),
                    lead_id,
                ),
            )

            record_activity(
                conn,
                lead_id,
                "lead_scored",
                {
                    "score": score,
                    "reason": reason,
                    "confidence": confidence,
                    "signals": signals or {},
                    "rubric_version": rubric_version,
                },
            )

            updated = conn.execute(
                "SELECT * FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            conn.commit()

            return row_to_dict(updated)

        except Exception:

            conn.rollback()
            raise


# ==================================================
# RETRIEVE LEADS
# ==================================================

def get_lead(lead_id: str) -> Optional[dict]:

    init_db()

    with get_connection() as conn:

        row = conn.execute(
            "SELECT * FROM leads WHERE id = ?",
            (lead_id,),
        ).fetchone()

        return row_to_dict(row) if row else None


def list_leads(limit: int = 100) -> list[dict]:

    init_db()

    limit = max(1, min(limit, 500))

    with get_connection() as conn:

        rows = conn.execute(
            """
            SELECT * FROM leads
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        return [
            row_to_dict(row)
            for row in rows
        ]


# ==================================================
# RETRIEVE ACTIVITY HISTORY
# ==================================================

def get_activity_history(
    lead_id: str,
) -> list[dict]:

    init_db()

    with get_connection() as conn:

        rows = conn.execute(
            """
            SELECT id, lead_id, event_type,
                   details_json, created_at
            FROM activities
            WHERE lead_id = ?
            ORDER BY id ASC
            """,
            (lead_id,),
        ).fetchall()

        return [
            {
                "id": row["id"],
                "lead_id": row["lead_id"],
                "event_type": row["event_type"],
                "details": json.loads(row["details_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]


# ==================================================
# CREATE AUTOMATED ACTION
# ==================================================

def create_action(
    lead_id: str,
    action_type: str,
    message: Optional[str],
    delivery_status: str,
    idempotency_key: str,
) -> tuple[dict, bool]:
    """
    Store an action exactly once.

    Automated messages are limited to two per lead.
    Opted-out leads cannot receive automated messages.
    """

    init_db()

    allowed_action_types = {
        "consultation_invitation",
        "personalized_follow_up",
        "parked",
        "human_handover",
    }

    if action_type not in allowed_action_types:
        raise ValueError("Unsupported action type.")

    with get_connection() as conn:

        try:

            conn.execute("BEGIN IMMEDIATE")

            # Check idempotency before enforcing message limits.
            existing = conn.execute(
                """
                SELECT * FROM actions
                WHERE idempotency_key = ?
                """,
                (idempotency_key,),
            ).fetchone()

            if existing:

                conn.commit()
                return dict(existing), False

            lead = conn.execute(
                "SELECT status FROM leads WHERE id = ?",
                (lead_id,),
            ).fetchone()

            if lead is None:
                raise ValueError("Lead not found.")

            current_status = lead["status"]

            # Absolute opt-out protection.
            if current_status == LeadStatus.OPTED_OUT.value:
                raise ValueError(
                    "No action is permitted for an opted-out lead."
                )

            automated_actions = {
                "consultation_invitation",
                "personalized_follow_up",
            }

            if action_type in automated_actions:

                count = conn.execute(
                    """
                    SELECT COUNT(*) AS total
                    FROM actions
                    WHERE lead_id = ?
                    AND action_type IN (
                        'consultation_invitation',
                        'personalized_follow_up'
                    )
                    AND delivery_status IN ('simulated', 'sent')
                    """,
                    (lead_id,),
                ).fetchone()["total"]

                if count >= MAX_AUTOMATED_MESSAGES_PER_LEAD:

                    raise ValueError(
                        "Automated message limit reached."
                    )

            cursor = conn.execute(
                """
                INSERT INTO actions (
                    lead_id,
                    action_type,
                    message,
                    delivery_status,
                    idempotency_key,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    lead_id,
                    action_type,
                    message,
                    delivery_status,
                    idempotency_key,
                    utc_now(),
                ),
            )

            action = conn.execute(
                "SELECT * FROM actions WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()

            record_activity(
                conn,
                lead_id,
                "action_recorded",
                {
                    "action_type": action_type,
                    "delivery_status": delivery_status,
                },
            )

            conn.commit()

            return dict(action), True

        except Exception:

            conn.rollback()
            raise


# ==================================================
# RETRIEVE ACTION HISTORY
# ==================================================

def get_action_history(
    lead_id: str,
) -> list[dict]:

    init_db()

    with get_connection() as conn:

        rows = conn.execute(
            """
            SELECT *
            FROM actions
            WHERE lead_id = ?
            ORDER BY id ASC
            """,
            (lead_id,),
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]
