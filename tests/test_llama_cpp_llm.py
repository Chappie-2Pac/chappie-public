from types import SimpleNamespace

from interfaces import llama_cpp_llm


def test_llama_cli_generation_is_single_turn_and_clean(
    monkeypatch, tmp_path
):
    model = tmp_path / "model.gguf"
    model.write_bytes(b"test")
    binary = tmp_path / "llama-cli"
    binary.write_bytes(b"test")
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return SimpleNamespace(
            returncode=0,
            stdout="banner\nSay hello\nAnswer text\n\n[ Prompt: 1.0 t/s ]\nExiting...\n",
            stderr="",
        )

    monkeypatch.setattr(llama_cpp_llm.subprocess, "run", fake_run)
    llm = llama_cpp_llm.LlamaCppLLM(
        str(model),
        binary_path=str(binary),
        gpu_layers=0,
        max_new_tokens=8,
    )

    result = llm.generate("Say hello", thinking_mode="fast")

    assert result == "Answer text"
    assert "--single-turn" in captured["command"]
    assert "--no-display-prompt" in captured["command"]
    assert "--no-show-timings" in captured["command"]
    assert captured["kwargs"]["capture_output"] is True
    assert captured["kwargs"]["text"] is True


def test_llama_cli_uses_local_resolution(monkeypatch, tmp_path):
    model = tmp_path / "model.gguf"
    model.write_bytes(b"test")
    binary = tmp_path / "llama-cli"
    binary.write_bytes(b"test")
    binary.chmod(0o755)

    monkeypatch.setattr(llama_cpp_llm, "resolve_tool", lambda _name: str(binary))
    llm = llama_cpp_llm.LlamaCppLLM(str(model), gpu_layers=0)

    assert llm._resolve_binary() == str(binary)
