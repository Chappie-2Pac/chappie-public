from memory.memory_manager import MemoryManager
from interfaces.llm_tools import build_default_tool_router


def test_llm_tools_project_read_file(tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("hello", encoding="utf-8")

    router = build_default_tool_router(source_root=tmp_path)
    result = router.call("project.read_file", {"path": "note.txt", "max_bytes": 10})

    assert result["content"] == "hello"
    assert result["truncated"] is False

    outside = router.call("project.read_file", {"path": str(tmp_path.parent / "other.txt")})
    assert "error" in outside


def test_llm_tools_memory_search(tmp_path):
    memory = MemoryManager(persist=False)
    memory.write("note1", "alpha beta gamma")

    router = build_default_tool_router(source_root=tmp_path, memory_manager=memory)
    result = router.call("memory.search", {"query": "alpha", "limit": 2})

    assert result
    assert result[0]["id"] == "note1"
