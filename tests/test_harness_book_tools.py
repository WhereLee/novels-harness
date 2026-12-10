from __future__ import annotations

from bookfriend.harness.book_tools import register_book_tools
from bookfriend.harness.tools import ToolCall, ToolPipeline, ToolRegistry


class FakeBookTools:
    def execute(self, name: str, args: dict):
        return {"name": name, "args": args}


def test_register_book_tools_and_execute_through_pipeline() -> None:
    registry = ToolRegistry()
    register_book_tools(registry, FakeBookTools())
    names = {tool.name for tool in registry.all()}
    assert {"list_chapters", "search_text", "read_chapter"} <= names

    result = ToolPipeline(registry).run(
        ToolCall("call-1", "read_chapter", {"chapter": 7, "start": 1}),
        context=type("Ctx", (), {"cancelled": False})(),
    )
    assert result.is_error is False
    assert '"chapter":7' in result.content
