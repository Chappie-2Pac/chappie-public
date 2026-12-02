from __future__ import annotations

from pathlib import Path
from typing import Optional, Dict, Any, List

from chappie_core.settings_store import MAX_REASONING_TOKENS
from interfaces.llm_interface import LLMInterface


DEFAULT_MAGISTRAL_MODEL_ID = "magistral-7b"


def _is_cuda_oom(exc: BaseException) -> bool:
    message = str(exc).lower()
    return (
        "cuda out of memory" in message
        or "cuda error: out of memory" in message
        or "cublas_status_alloc_failed" in message
        or ("out of memory" in message and "cuda" in message)
    )


class TransformersLLM(LLMInterface):
    """
    Minimal transformers-based LLM adapter.
    """

    def __init__(
        self,
        model_id: str,
        *,
        device: str = "auto",
        torch_dtype: str = "auto",
        quantization: str = "none",
        allow_download: bool = False,
        max_gpu_memory_gb: Optional[float] = None,
        max_new_tokens: int = 512,
        temperature: float = 0.2,
    ) -> None:
        self.model_id = model_id
        self.device = device
        self.torch_dtype = torch_dtype
        self.quantization = quantization
        self.allow_download = bool(allow_download)
        self.max_gpu_memory_gb = max_gpu_memory_gb
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature

        self._model = None
        self._tokenizer = None

    def _load_backend(self) -> None:
        if self._model is not None and self._tokenizer is not None:
            return

        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
            import torch
        except Exception as exc:
            raise RuntimeError(
                "transformers/torch not available. Install with: pip install .[llm]"
            ) from exc

        dtype = None
        if self.torch_dtype != "auto":
            dtype = getattr(torch, self.torch_dtype, None)
            if dtype is None:
                raise ValueError(f"Unsupported torch dtype: {self.torch_dtype}")

        local_files_only = not self.allow_download
        try:
            self._tokenizer = AutoTokenizer.from_pretrained(
                self.model_id,
                local_files_only=local_files_only,
            )
        except Exception as exc:
            if not self.allow_download and not Path(self.model_id).expanduser().exists():
                raise RuntimeError(
                    "Transformers model is not available locally; downloading is "
                    "disabled. Run the explicit model-download flow or set "
                    "llm.allow_download=true deliberately."
                ) from exc
            raise
        if self._tokenizer.pad_token is None and self._tokenizer.eos_token is not None:
            self._tokenizer.pad_token = self._tokenizer.eos_token

        quant = (self.quantization or "none").lower()
        quant_config = None
        cpu_offload = False
        if quant in {"4bit", "8bit"}:
            try:
                import bitsandbytes  # noqa: F401
            except Exception as exc:
                raise RuntimeError(
                    "bitsandbytes is required for 4/8-bit quantization. "
                    "Install with: pip install bitsandbytes"
                ) from exc
            cpu_offload = bool(self.device == "auto" and self.max_gpu_memory_gb)
            if quant == "4bit":
                quant_config = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_compute_dtype=torch.float16,
                    llm_int8_enable_fp32_cpu_offload=cpu_offload,
                )
            else:
                quant_config = BitsAndBytesConfig(
                    load_in_8bit=True,
                    llm_int8_enable_fp32_cpu_offload=cpu_offload,
                )

        max_memory = None
        if self.device == "auto" and self.max_gpu_memory_gb:
            max_memory = {
                0: f"{self.max_gpu_memory_gb}GiB",
                "cpu": "48GiB",
            }
        try:
            if quant_config is not None:
                self._model = AutoModelForCausalLM.from_pretrained(
                    self.model_id,
                    torch_dtype=dtype,
                    device_map="auto",
                    max_memory=max_memory,
                    low_cpu_mem_usage=True,
                    quantization_config=quant_config,
                    local_files_only=local_files_only,
                )
            elif self.device == "auto":
                self._model = AutoModelForCausalLM.from_pretrained(
                    self.model_id,
                    torch_dtype=dtype,
                    device_map="auto",
                    max_memory=max_memory,
                    low_cpu_mem_usage=True,
                    local_files_only=local_files_only,
                )
            else:
                self._model = AutoModelForCausalLM.from_pretrained(
                    self.model_id,
                    torch_dtype=dtype,
                    local_files_only=local_files_only,
                )
                self._model.to(self.device)
        except Exception as exc:
            if _is_cuda_oom(exc):
                raise RuntimeError(
                    "Transformers model exceeded available GPU memory; use "
                    "quantization='4bit', a smaller model, or the llama.cpp "
                    "backend. Chappie does not silently fall back to CPU."
                ) from exc
            raise

        self._model.eval()

    def generate(
        self,
        prompt: str,
        *,
        context: Optional[str] = None,
        thinking_mode: str = "adaptive",
        max_thinking_tokens: Optional[int] = None,
        temperature: float = 0.2,
        stop: Optional[list[str]] = None,
    ) -> str:
        self._load_backend()
        assert self._model is not None
        assert self._tokenizer is not None

        full_prompt = prompt if not context else f"{context}\n\n{prompt}"
        inputs = self._encode_prompt(full_prompt)
        inputs = {k: v.to(self._model.device) for k, v in inputs.items()}

        max_tokens = self._resolve_max_tokens(thinking_mode, max_thinking_tokens)
        temp = temperature if temperature is not None else self.temperature

        output_ids = self._model.generate(
            **inputs,
            max_new_tokens=max_tokens,
            temperature=temp,
            do_sample=temp > 0,
            pad_token_id=self._tokenizer.pad_token_id,
            eos_token_id=self._tokenizer.eos_token_id,
        )

        generated = output_ids[0][inputs["input_ids"].shape[-1]:]
        text = self._tokenizer.decode(generated, skip_special_tokens=True)
        text = self._apply_stop_sequences(text, stop)
        return text.strip()

    def _encode_prompt(self, prompt: str) -> Dict[str, Any]:
        assert self._tokenizer is not None
        tokenizer = self._tokenizer
        if getattr(tokenizer, "chat_template", None) and hasattr(tokenizer, "apply_chat_template"):
            messages = [{"role": "user", "content": prompt}]
            try:
                rendered = tokenizer.apply_chat_template(
                    messages,
                    tokenize=False,
                    add_generation_prompt=True,
                )
            except TypeError:
                rendered = tokenizer.apply_chat_template(messages, tokenize=False)
            return tokenizer(rendered, return_tensors="pt")
        return tokenizer(prompt, return_tensors="pt")

    def _resolve_max_tokens(
        self,
        thinking_mode: str,
        max_thinking_tokens: Optional[int],
    ) -> int:
        if max_thinking_tokens is not None:
            return min(MAX_REASONING_TOKENS, max(1, max_thinking_tokens))

        if thinking_mode == "fast":
            return max(1, min(256, self.max_new_tokens))
        if thinking_mode == "deep":
            return max(1, self.max_new_tokens * 2)
        return max(1, self.max_new_tokens)

    def _apply_stop_sequences(self, text: str, stop: Optional[List[str]]) -> str:
        if not stop:
            return text

        earliest = None
        for token in stop:
            idx = text.find(token)
            if idx == -1:
                continue
            if earliest is None or idx < earliest:
                earliest = idx

        if earliest is None:
            return text
        return text[:earliest]

    def get_model_info(self) -> Dict[str, Any]:
        return {
            "provider": "transformers",
            "model_id": self.model_id,
            "device": self.device,
            "torch_dtype": self.torch_dtype,
            "quantization": self.quantization,
            "allow_download": self.allow_download,
            "max_gpu_memory_gb": self.max_gpu_memory_gb,
            "max_new_tokens": self.max_new_tokens,
        }

    def supports_deep_thinking(self) -> bool:
        return True


class Magistral7BLLM(TransformersLLM):
    """
    Convenience wrapper for Magistral 7B (update model_id if needed).
    """

    def __init__(
        self,
        model_id: str = DEFAULT_MAGISTRAL_MODEL_ID,
        *,
        device: str = "auto",
        torch_dtype: str = "auto",
        max_new_tokens: int = 512,
        temperature: float = 0.2,
    ) -> None:
        super().__init__(
            model_id=model_id,
            device=device,
            torch_dtype=torch_dtype,
            max_new_tokens=max_new_tokens,
            temperature=temperature,
        )
