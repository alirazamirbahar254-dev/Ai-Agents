import os
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import MagicMock, call, patch

os.environ.setdefault("API_KEY", "test-key")
os.environ.setdefault("BASE_URL", "https://example.invalid/v1")

database_module = types.ModuleType("database.db")
database_module.pool = MagicMock()

with patch.dict(sys.modules, {"database.db": database_module}):
    import router.router as chat_api
    import agent.memory as agent_memory
    import agent.loop as agent_loop
    from fastapi import HTTPException
    from schemas.schema import ChatModel, SwitchChatModel


class ChatMemorySwitchTests(unittest.TestCase):
    def test_chat_titles_are_scoped_to_authenticated_user(self):
        titles = [(42, "My chat")]
        with patch.object(chat_api, "get_all_titles", return_value=titles) as get_titles:
            result = chat_api.chat_titles({"user_id": 7})

        get_titles.assert_called_once_with(7)
        self.assertEqual(result, {"chat_titles": titles})

    def test_new_chat_switch_does_not_extract_memory(self):
        with (
            patch.object(chat_api, "schedule_memory_save") as schedule_memory_save,
        ):
            chat_api.switch_chat(SwitchChatModel(), {"user_id": 7})

        schedule_memory_save.assert_not_called()

    def test_existing_chat_switch_saves_owned_complete_history(self):
        history = [
            {"role": "user", "content": "Remember this"},
            {"role": "assistant", "content": "I will."},
        ]
        with (
            patch.object(chat_api, "get_owned_chat_history", return_value=history) as get_history,
            patch.object(chat_api, "schedule_memory_save") as schedule_memory_save,
        ):
            result = chat_api.switch_chat(SwitchChatModel(previous_chat_id=42), {"user_id": 7})

        get_history.assert_called_once_with(42, 7)
        schedule_memory_save.assert_called_once_with(history, user_id=7, chat_id=42)
        self.assertEqual(result, {"switch_chat": "Chat context switched successfully."})

    def test_switch_rejects_chat_owned_by_another_user(self):
        with (
            patch.object(chat_api, "get_owned_chat_history", return_value=None),
            patch.object(chat_api, "schedule_memory_save") as schedule_memory_save,
        ):
            with self.assertRaises(HTTPException) as error:
                chat_api.switch_chat(
                    SwitchChatModel(previous_chat_id=42),
                    {"user_id": 7},
                )

        self.assertEqual(error.exception.status_code, 404)
        schedule_memory_save.assert_not_called()

    def test_new_chat_is_created_for_authenticated_owner(self):
        with (
            patch.object(chat_api, "create_new_chat", return_value=42) as create_new_chat,
            patch.object(chat_api, "get_chat_history", return_value=[]),
            patch.object(chat_api, "run_agent", return_value="Hello") as run_agent,
            patch.object(chat_api, "save_message"),
        ):
            result = chat_api.chat(ChatModel(message="Hi"), {"user_id": 7})

        create_new_chat.assert_called_once_with("Hi", 7)
        run_agent.assert_called_once_with([], 7)
        self.assertEqual(result["chat_id"], 42)

    def test_normal_message_persists_both_roles_without_extracting_memory(self):
        with (
            patch.object(chat_api, "create_new_chat") as create_new_chat,
            patch.object(chat_api, "save_message") as save_message,
            patch.object(chat_api, "get_chat_history", return_value=[]),
            patch.object(chat_api, "run_agent", return_value="Hello"),
            patch.object(chat_api, "schedule_memory_save") as schedule_memory_save,
        ):
            result = chat_api.chat(
                ChatModel(message="Hi", chat_id=42),
                {"user_id": 7},
            )

        create_new_chat.assert_not_called()
        self.assertEqual(
            save_message.call_args_list,
            [
                call(42, "user", "Hi"),
                call(42, "assistant", "Hello"),
            ],
        )
        schedule_memory_save.assert_not_called()
        self.assertEqual(result, {"response": "Hello", "chat_id": 42})

    def test_memory_endpoint_uses_authenticated_user(self):
        expected = [{"user_id": 7, "memory_key": "date_of_birth", "value": "2004-04-06"}]
        with patch.object(chat_api.memory, "get_memory", return_value=expected) as get_memory:
            result = chat_api.get_memory({"user_id": 7})

        get_memory.assert_called_once_with(7)
        self.assertEqual(result, {"memory": expected})

    def test_run_agent_loads_memories_for_the_authenticated_user(self):
        response = MagicMock()
        response.choices[0].message.content = "Hello"
        response.choices[0].message.tool_calls = []
        saved_memories = [{"user_id": 7, "memory_key": "date_of_birth", "value": "2004-04-06"}]
        with (
            patch.object(agent_loop, "get_memory", return_value=saved_memories) as get_memory,
            patch.object(agent_loop, "ask_agent", return_value=response) as ask_agent,
        ):
            result = agent_loop.run_agent([], 7)

        get_memory.assert_called_once_with(7)
        self.assertEqual(result, "Hello")
        self.assertIn("2004-04-06", ask_agent.call_args.args[0][0]["content"])

    def test_simultaneous_agent_requests_use_separate_user_memories(self):
        responses = []

        def ask_with_user_memory(messages, **kwargs):
            responses.append(messages[0]["content"])
            response = MagicMock()
            response.choices[0].message.content = "Hello"
            response.choices[0].message.tool_calls = []
            return response

        with (
            patch.object(
                agent_loop,
                "get_memory",
                side_effect=lambda user_id: [{"user_id": user_id}],
            ) as get_memory,
            patch.object(agent_loop, "ask_agent", side_effect=ask_with_user_memory),
            ThreadPoolExecutor(max_workers=2) as executor,
        ):
            results = list(executor.map(
                lambda user_id: agent_loop.run_agent([], user_id),
                [7, 8],
            ))

        self.assertEqual(results, ["Hello", "Hello"])
        self.assertCountEqual(
            [call.args[0] for call in get_memory.call_args_list],
            [7, 8],
        )
        self.assertTrue(any('"user_id": 7' in prompt for prompt in responses))
        self.assertTrue(any('"user_id": 8' in prompt for prompt in responses))

    def test_background_memory_saves_are_deduplicated_per_user_and_chat(self):
        history = [{"role": "user", "content": "Remember this"}]
        with (
            patch.object(agent_memory, "_memory_executor") as executor,
            patch.object(agent_memory, "_saved_chat_fingerprints", {}),
            patch.object(agent_memory, "_pending_memory_saves", set()),
        ):
            first = agent_memory.schedule_memory_save(history, 7, 42)
            duplicate = agent_memory.schedule_memory_save(history, 7, 42)
            other_user = agent_memory.schedule_memory_save(history, 8, 42)

        self.assertTrue(first)
        self.assertFalse(duplicate)
        self.assertTrue(other_user)
        self.assertEqual(executor.submit.call_count, 2)
        self.assertEqual(executor.submit.call_args_list[0].args[2:4], (7, 42))
        self.assertEqual(executor.submit.call_args_list[1].args[2:4], (8, 42))

    def test_memory_extraction_inserts_under_the_authenticated_user(self):
        history = [{"role": "user", "content": "My birthday is April 6, 2004"}]
        response = MagicMock()
        response.choices[0].message.content = (
            '{"new_memories": [{"category": "personal_info", '
            '"memory_key": "date_of_birth", "value": "2004-04-06"}], '
            '"updates": []}'
        )
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        expected = ("INSERT INTO memories (user_id,memory_key, value, category) "
                    "VALUES (%s, %s, %s, %s)")

        with (
            patch.object(agent_memory, "extract_memory", return_value={"memories": []}),
            patch.object(agent_memory, "get_memory", return_value=[]) as get_memory,
            patch.object(agent_memory, "duplicate_check", return_value=[]),
            patch.object(agent_memory, "ask_agent", return_value=response),
            patch.object(agent_memory.pool, "connection") as pool_connection,
        ):
            pool_connection.return_value.__enter__.return_value = connection
            agent_memory.save_memory(history, user_id=7, chat_id=734)

        get_memory.assert_called_once_with(7)
        cursor.execute.assert_called_once_with(
            expected,
            (7, "date_of_birth", "2004-04-06", "personal_info"),
        )

    def test_background_save_failure_is_logged_and_clears_pending_state(self):
        pending_key = ((7, 42), "fingerprint")
        with (
            patch.object(agent_memory, "_pending_memory_saves", {pending_key}) as pending,
            patch.object(agent_memory, "save_memory", side_effect=RuntimeError("database unavailable")),
            self.assertLogs(agent_memory.logger, level="ERROR"),
        ):
            agent_memory._save_memory_in_background([], 7, 42, pending_key)

        self.assertNotIn(pending_key, pending)

    def test_chat_switch_returns_while_memory_extraction_is_still_running(self):
        started = Event()
        release = Event()
        finished = Event()
        history = [{"role": "user", "content": "Remember this"}]

        def slow_save(*args, **kwargs):
            started.set()
            release.wait(timeout=2)
            finished.set()

        try:
            with (
                patch.object(chat_api, "get_owned_chat_history", return_value=history),
                patch.object(agent_memory, "save_memory", side_effect=slow_save),
            ):
                result = chat_api.switch_chat(
                    SwitchChatModel(previous_chat_id=987654),
                    {"user_id": 987654},
                )

            self.assertTrue(started.wait(timeout=1))
            self.assertFalse(finished.is_set())
            self.assertEqual(result, {"switch_chat": "Chat context switched successfully."})
        finally:
            release.set()
            finished.wait(timeout=1)

    def test_unchanged_chat_history_is_not_extracted_twice(self):
        history = [{"role": "user", "content": "Remember this"}]
        response = MagicMock()
        response.choices[0].message.content = '{"new_memories": [], "updates": []}'
        with (
            patch.object(agent_memory, "extract_memory", return_value={"memories": []}) as extract,
            patch.object(agent_memory, "get_memory", return_value=[]),
            patch.object(agent_memory, "ask_agent", return_value=response),
        ):
            first_result = agent_memory.save_memory(history, user_id=7, chat_id=42)
            second_result = agent_memory.save_memory(history, user_id=7, chat_id=42)

        self.assertTrue(first_result)
        self.assertFalse(second_result)
        extract.assert_called_once_with(history)


if __name__ == "__main__":
    unittest.main()
