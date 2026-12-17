# 대화 턴을 SQLite messages 테이블에 저장하는 파일

import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


MESSAGE_COLUMNS = {
    "id",
    "conversation_id",
    "sequence",
    "input",
    "output",
    "status",
    "created_at",
}


class MessageRepository:
    # 메시지 저장소를 초기화하는 함수
    def __init__(self, database_path: Path, enabled: bool = True):
        self.database_path = Path(database_path)
        self.enabled = enabled

        if self.enabled:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_database()

    # SQLite 연결을 생성하는 함수
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = DELETE")

        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    # messages 테이블을 생성하거나 기존 구조를 이전하는 함수
    def _initialize_database(self) -> None:
        with self._connect() as connection:
            tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }

            if "messages" in tables:
                columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(messages)"
                    ).fetchall()
                }

                if columns != MESSAGE_COLUMNS:
                    raise ValueError("대화 저장소의 컬럼이 일치하지 않습니다.")
            else:
                self._create_messages_table(connection)

            self._ensure_indexes(connection)

    # 단일 messages 테이블을 생성하는 함수
    @staticmethod
    def _create_messages_table(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE TABLE messages (
                id UUID PRIMARY KEY,
                conversation_id UUID NOT NULL,
                sequence INTEGER NOT NULL,
                input TEXT NOT NULL,
                output TEXT,
                status VARCHAR(20) NOT NULL DEFAULT 'SUCCESS',
                created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_messages_conversation_sequence
                    UNIQUE (conversation_id, sequence)
            );

            CREATE INDEX idx_messages_conversation_sequence
            ON messages (conversation_id, sequence);
            """
        )

    # 대화 순서 조회 인덱스를 보장하는 함수
    @staticmethod
    def _ensure_indexes(connection: sqlite3.Connection) -> None:
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_conversation_sequence "
            "ON messages (conversation_id, sequence)"
        )

    # 새로운 대화 식별자를 생성하는 함수
    @staticmethod
    def create_conversation_id() -> str:
        return str(uuid.uuid4())

    # 대화 턴을 저장하는 함수
    def save_turn(
        self,
        conversation_id: str,
        user_input: str,
        agent_output: str | None,
        status: str = "SUCCESS",
    ) -> dict[str, Any]:
        conversation_id = _validate_uuid(conversation_id, "conversation_id")
        message_id = str(uuid.uuid4())

        if not self.enabled:
            return {
                "id": message_id,
                "conversation_id": conversation_id,
                "sequence": 0,
                "input": user_input,
                "output": agent_output,
                "status": status,
            }

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 AS next_sequence "
                "FROM messages WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            sequence = int(row["next_sequence"])
            connection.execute(
                "INSERT INTO messages("
                "id, conversation_id, sequence, input, output, status"
                ") VALUES (?, ?, ?, ?, ?, ?)",
                (
                    message_id,
                    conversation_id,
                    sequence,
                    user_input,
                    agent_output,
                    status,
                ),
            )

        return {
            "id": message_id,
            "conversation_id": conversation_id,
            "sequence": sequence,
            "input": user_input,
            "output": agent_output,
            "status": status,
        }

    # 대화 턴을 순서대로 조회하는 함수
    def get_turns(self, conversation_id: str) -> list[dict[str, Any]]:
        conversation_id = _validate_uuid(conversation_id, "conversation_id")

        if not self.enabled:
            return []

        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, conversation_id, sequence, input, output, "
                "status, created_at FROM messages "
                "WHERE conversation_id = ? ORDER BY sequence ASC",
                (conversation_id,),
            ).fetchall()

        return [dict(row) for row in rows]

    # 저장된 대화가 있는지 확인하는 함수
    def conversation_exists(self, conversation_id: str) -> bool:
        conversation_id = _validate_uuid(conversation_id, "conversation_id")

        if not self.enabled:
            return False

        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM messages WHERE conversation_id = ? LIMIT 1",
                (conversation_id,),
            ).fetchone()

        return row is not None

    # 저장된 대화 목록을 조회하는 함수
    def list_conversations(self, limit: int = 10) -> list[dict[str, Any]]:
        if not self.enabled:
            return []

        with self._connect() as connection:
            rows = connection.execute(
                "SELECT conversation_id, COUNT(*) AS turn_count, "
                "MAX(created_at) AS updated_at FROM messages "
                "GROUP BY conversation_id ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()

        return [dict(row) for row in rows]


# UUID 문자열을 검증하는 함수
def _validate_uuid(value: str, field_name: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError(f"{field_name}은 UUID 형식이어야 합니다: {value}") from error
