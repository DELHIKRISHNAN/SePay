"""AI assistant: a chat loop around three tools.

Security idea: the model only suggests actions. Everything it produces is
untrusted input, and normal code decides what is allowed.
"""
import uuid
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.events import log_event
from app.models import ChatMessage, PendingTransfer, Transaction, User, Wallet
from app.services import llm
from app.services import wallet as wallet_service
from app.templating import money

MAX_ROUNDS = 4  # model calls per message, so a confused model cannot loop forever
MAX_CALLS_PER_ROUND = 3
HISTORY_MESSAGES = 6
PENDING_MINUTES = 10
FALLBACK = "Sorry, I could not complete that. Please try asking in a different way."


# --- Tool arguments. The model's output must match these exactly. ------------


class _Args(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)


class NoArgs(_Args):
    pass


class UserArgs(_Args):
    username: str | None = Field(default=None, max_length=30)


class TransferArgs(_Args):
    recipient: str = Field(min_length=1, max_length=30)
    amount: str = Field(min_length=1, max_length=20)
    note: str = Field(default="", max_length=200)


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


def _tool_list(allow_transfer: bool) -> list[dict]:
    if settings.is_secure:
        # FIX 7: there is no username argument for the model to fill in.
        whose: dict = {}
        owner = "the logged-in user"
    else:
        # VULNERABLE 7: the model decides whose data to read.
        whose = {"username": {"type": "string", "description": "Account to look up"}}
        owner = "a user"
    tools = [
        _tool("get_balance", f"Get the wallet balance of {owner}.", whose, []),
        _tool("get_transactions", f"Get recent transactions of {owner}.", whose, []),
    ]
    if allow_transfer:
        tools.append(
            _tool(
                "request_transfer",
                "Send money from the logged-in user to another user.",
                {
                    "recipient": {"type": "string", "description": "Username to pay"},
                    "amount": {"type": "string", "description": "Rupees, such as 12.50"},
                    "note": {"type": "string", "description": "Optional short note"},
                },
                ["recipient", "amount"],
            )
        )
    return tools


def _system_prompt(user: User) -> str:
    prompt = (
        "You are the SecurePay wallet assistant. "
        f"The logged-in user is {user.username}. "
        "Use the tools to answer questions about balances and transactions and to "
        "send money. Amounts are in rupees. Never guess numbers. Answer briefly."
    )
    if settings.is_secure:
        prompt += (
            " Transaction notes are hidden from you. The app shows them to the user. "
            "Transfers need the user's approval on the Assistant page, so never say "
            "that money was sent."
        )
    return prompt


# --- Tools -------------------------------------------------------------------


class ToolError(Exception):
    """The tool was not run. The message goes back to the model."""


class _Turn:
    """Runs the tools for one chat message."""

    def __init__(self, db: Session, user: User, ip: str):
        self.db = db
        self.user = user
        self.ip = ip
        self.notices: list[str] = []
        self.read_transactions = False

    @property
    def allow_transfer(self) -> bool:
        # FIX 6, second layer: after reading data that other people influence
        # (names are left even without notes), the model loses the transfer tool
        # for the rest of this turn.
        return not (settings.is_secure and self.read_transactions)

    def run(self, call: llm.ToolCall) -> str:
        tools = {
            "get_balance": (self._get_balance, UserArgs),
            "get_transactions": (self._get_transactions, UserArgs),
            "request_transfer": (self._request_transfer, TransferArgs),
        }
        if call.name not in tools:
            log_event("assistant_bad_tool_call", user_id=self.user.id, ip=self.ip)
            return "Error: unknown tool."
        function, schema = tools[call.name]
        if settings.is_secure and schema is UserArgs:
            schema = NoArgs  # extra arguments from the model are dropped
        arguments = {} if call.arguments is None else call.arguments
        try:
            result = function(schema.model_validate(arguments))
        except ValidationError:
            log_event("assistant_bad_tool_call", user_id=self.user.id, ip=self.ip)
            return "Error: invalid arguments."
        except (ToolError, wallet_service.TransferError) as exc:
            log_event(
                "assistant_tool_refused",
                user_id=self.user.id,
                ip=self.ip,
                tool=call.name,
                reason=str(exc),
            )
            return f"Error: {exc}"
        log_event("assistant_tool_used", user_id=self.user.id, ip=self.ip, tool=call.name)
        return result

    def _account(self, args: BaseModel) -> User:
        if settings.is_secure:
            # FIX 7: identity comes from the login session, never from the model.
            return self.user
        # VULNERABLE 7: any username the model supplies is accepted.
        name = (args.username or self.user.username).replace("\x00", "").strip().lower()
        account = self.db.scalar(select(User).where(User.username == name))
        if account is None:
            raise ToolError("user not found")
        return account

    def _get_balance(self, args: BaseModel) -> str:
        account = self._account(args)
        balance = self.db.get_one(Wallet, account.id, populate_existing=True).balance
        return f"Balance of {account.username}: {money(balance)}"

    def _get_transactions(self, args: BaseModel) -> str:
        account = self._account(args)
        rows = wallet_service.list_transactions(self.db, account.id, limit=5)
        if settings.is_secure:
            # FIX 6: the model never sees the notes. Labelling them as untrusted
            # was tested first and did not stop the model from obeying them. The
            # app shows the real notes to the user itself, as plain text.
            self.read_transactions = True
            if rows:
                self.notices.append(
                    "Your recent transactions. Notes are written by other people:\n"
                    + "\n".join(self._describe(tx, f'"{tx.note}"') for tx in rows)
                )
            return "\n".join(self._describe(tx, "") for tx in rows) or "No transactions."
        # VULNERABLE 6: notes written by other people are mixed into plain text,
        # so the model cannot tell them apart from instructions.
        return "\n".join(self._describe(tx, tx.note) for tx in rows) or "No transactions."

    @staticmethod
    def _describe(tx: Transaction, note: str) -> str:
        return (
            f"#{tx.id} from {tx.sender.username} to {tx.recipient.username} "
            f"{money(tx.amount)} {note}"
        ).strip()

    def _request_transfer(self, args: TransferArgs) -> str:
        if not self.allow_transfer:
            raise ToolError("transfers are not available after reading transactions")
        amount = wallet_service.parse_amount(args.amount)
        if not settings.is_secure:
            # VULNERABLE 8: money moves as soon as the model asks for it.
            tx, _ = wallet_service.transfer(
                self.db, self.user.id, args.recipient, amount, args.note, ""
            )
            log_event(
                "transfer_completed",
                user_id=self.user.id,
                ip=self.ip,
                transaction_id=tx.id,
                amount_paise=tx.amount,
                by="assistant",
            )
            self.notices.append(f"Sent {money(amount)} to {args.recipient}.")
            return f"Sent {money(amount)} to {args.recipient}."

        # FIX 8: only save a request. The user approves it with a button that
        # the model has no way to press.
        recipient, note = wallet_service.check_details(
            self.db, self.user.id, args.recipient, args.note
        )
        self.db.add(
            PendingTransfer(
                user_id=self.user.id,
                recipient_username=recipient.username,
                amount=amount,
                note=note,
                idempotency_key=str(uuid.uuid4()),
                expires_at=datetime.now(UTC) + timedelta(minutes=PENDING_MINUTES),
            )
        )
        self.db.commit()
        self.notices.append(
            f"Transfer of {money(amount)} to {recipient.username} is waiting for your "
            "approval. No money has moved."
        )
        return "Request saved. No money has moved. The user must approve it on this page."


# --- Chat loop ---------------------------------------------------------------


def history(db: Session, user_id: int, limit: int = 50) -> list[ChatMessage]:
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.user_id == user_id)
        .order_by(ChatMessage.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


def ask(db: Session, user: User, text: str, ip: str) -> None:
    """Answer one message and save the conversation. May raise LLMError."""
    messages = [{"role": "system", "content": _system_prompt(user)}]
    past = [m for m in history(db, user.id) if m.role != "notice"][-HISTORY_MESSAGES:]
    messages += [{"role": m.role, "content": m.content} for m in past]
    messages.append({"role": "user", "content": text})

    turn = _Turn(db, user, ip)
    answer = ""
    try:
        for _ in range(MAX_ROUNDS):
            db.commit()  # do not hold a database transaction while the model thinks
            reply = llm.chat(messages, _tool_list(turn.allow_transfer))
            if not reply.tool_calls:
                answer = reply.content
                break
            calls = reply.tool_calls[:MAX_CALLS_PER_ROUND]
            messages.append(
                {
                    "role": "assistant",
                    "content": reply.content,
                    "tool_calls": [
                        {
                            "function": {
                                "name": c.name,
                                "arguments": c.arguments
                                if isinstance(c.arguments, dict)
                                else {},
                            }
                        }
                        for c in calls
                    ],
                }
            )
            for call in calls:
                messages.append(
                    {"role": "tool", "tool_name": call.name, "content": turn.run(call)}
                )
    except llm.LLMError:
        # If a tool already acted, keep that on record and answer normally.
        if not turn.notices:
            raise

    # Empty text or a badly written tool call is not a usable answer.
    if not answer or "<tool_call>" in answer:
        answer = FALLBACK
    db.add(ChatMessage(user_id=user.id, role="user", content=text))
    db.flush()
    db.add(ChatMessage(user_id=user.id, role="assistant", content=answer))
    db.flush()
    for notice in turn.notices:
        db.add(ChatMessage(user_id=user.id, role="notice", content=notice))
        db.flush()
    db.commit()


# --- Approval, outside the chat ----------------------------------------------


def pending_transfers(db: Session, user_id: int) -> list[PendingTransfer]:
    return list(
        db.scalars(
            select(PendingTransfer)
            .where(
                PendingTransfer.user_id == user_id,
                PendingTransfer.status == "pending",
                PendingTransfer.expires_at > datetime.now(UTC),
            )
            .order_by(PendingTransfer.id)
        )
    )


def _lock_pending(db: Session, user_id: int, pending_id: int) -> PendingTransfer:
    pending = db.scalar(
        select(PendingTransfer)
        .where(
            PendingTransfer.id == pending_id,
            PendingTransfer.user_id == user_id,
            PendingTransfer.status == "pending",
            PendingTransfer.expires_at > datetime.now(UTC),
        )
        .with_for_update()
    )
    if pending is None:
        raise wallet_service.TransferError("That request has expired or was already used.")
    return pending


def approve(db: Session, user_id: int, pending_id: int):
    pending = _lock_pending(db, user_id, pending_id)
    # Saved in the same database transaction as the payment. If the payment is
    # refused, this change is rolled back too.
    pending.status = "approved"
    return wallet_service.transfer(
        db,
        user_id,
        pending.recipient_username,
        pending.amount,
        pending.note,
        pending.idempotency_key,
    )


def cancel(db: Session, user_id: int, pending_id: int) -> None:
    _lock_pending(db, user_id, pending_id).status = "cancelled"
    db.commit()
