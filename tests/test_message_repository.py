# 단일 messages 저장소 구조와 동작을 검증하는 파일

import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest
import uuid
from contextlib import closing
from pathlib import Path

from app.chat.message_repository import MessageRepository


class MessageRepositoryTest(unittest.TestCase):
    # messages 테이블 하나만 생성되는지 검증하는 함수
    def test_creates_only_messages_table(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "history.sqlite3"
            MessageRepository(database_path)

            with closing(sqlite3.connect(database_path)) as connection:
                tables = [
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                ]
                columns = {
                    row[1]: row[2]
                    for row in connection.execute(
                        "PRAGMA table_info(messages)"
                    ).fetchall()
                }
                indexes = {
                    row[1]
                    for row in connection.execute(
                        "PRAGMA index_list(messages)"
                    ).fetchall()
                }

            self.assertEqual(tables, ["messages"])
            self.assertEqual(
                set(columns),
                {
                    "id",
                    "conversation_id",
                    "sequence",
                    "input",
                    "output",
                    "status",
                    "created_at",
                },
            )
            self.assertEqual(columns["id"], "UUID")
            self.assertEqual(columns["conversation_id"], "UUID")
            self.assertIn("idx_messages_conversation_sequence", indexes)

    # 한 대화의 순번이 1부터 증가하는지 검증하는 함수
    def test_saves_and_reads_turns_in_sequence(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MessageRepository(Path(directory) / "history.sqlite3")
            conversation_id = repository.create_conversation_id()
            first = repository.save_turn(conversation_id, "안녕하세요", "반갑습니다.")
            second = repository.save_turn(
                conversation_id,
                "철도 교량이 뭐예요?",
                "철도를 통과시키는 교량입니다.",
            )
            turns = repository.get_turns(conversation_id)

            uuid.UUID(conversation_id)
            uuid.UUID(first["id"])
            uuid.UUID(second["id"])
            self.assertEqual([item["sequence"] for item in turns], [1, 2])
            self.assertEqual(turns[0]["input"], "안녕하세요")
            self.assertEqual(turns[1]["output"], "철도를 통과시키는 교량입니다.")

    def test_concurrent_writers_get_distinct_sequences(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MessageRepository(Path(directory) / "history.sqlite3")
            conversation = repository.create_conversation_id()
            with ThreadPoolExecutor(max_workers=4) as pool:
                jobs = [pool.submit(repository.save_turn, conversation, str(i), "응답")
                        for i in range(12)]
                for job in jobs:
                    job.result()
            turns = repository.get_turns(conversation)
            self.assertEqual([t["sequence"] for t in turns], list(range(1, 13)))
            self.assertEqual({t["input"] for t in turns}, {str(i) for i in range(12)})

    # 실패한 응답을 null 출력으로 저장할 수 있는지 검증하는 함수
    def test_allows_failed_turn_with_null_output(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MessageRepository(Path(directory) / "history.sqlite3")
            conversation_id = repository.create_conversation_id()
            repository.save_turn(
                conversation_id,
                "처리 중 실패할 질문",
                None,
                status="FAILED",
            )

            turn = repository.get_turns(conversation_id)[0]

            self.assertIsNone(turn["output"])
            self.assertEqual(turn["status"], "FAILED")
            self.assertIsNotNone(turn["created_at"])

    # 저장 비활성화 시 DB 파일을 만들지 않는지 검증하는 함수
    def test_disabled_repository_does_not_create_database(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "history.sqlite3"
            repository = MessageRepository(database_path, enabled=False)
            conversation_id = repository.create_conversation_id()
            repository.save_turn(conversation_id, "저장하지 않음", "응답")

            self.assertFalse(database_path.exists())
            self.assertEqual(repository.get_turns(conversation_id), [])

    # 같은 대화와 순번의 중복 저장이 차단되는지 검증하는 함수
    def test_unique_conversation_sequence_constraint(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "history.sqlite3"
            repository = MessageRepository(database_path)
            conversation_id = repository.create_conversation_id()
            repository.save_turn(conversation_id, "첫 질문", "첫 답변")

            with closing(sqlite3.connect(database_path)) as connection:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "INSERT INTO messages "
                        "(id, conversation_id, sequence, input, output) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (
                            str(uuid.uuid4()),
                            conversation_id,
                            1,
                            "중복 질문",
                            "중복 답변",
                        ),
                    )

    def test_existing_tables_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            with closing(sqlite3.connect(path)) as con:
                con.execute("CREATE TABLE messages (unrelated TEXT)")
            with self.assertRaises(ValueError):
                MessageRepository(path)
            with closing(sqlite3.connect(path)) as con:
                self.assertEqual(con.execute("PRAGMA table_info(messages)").fetchone()[1], "unrelated")
