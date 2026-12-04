from chappie_core.config import ChappieConfig
from interfaces.llm_interface import LLMInterface
from interfaces.transformers_llm import TransformersLLM
from interfaces.llama_cpp_llm import LlamaCppLLM


def build_llm(config: ChappieConfig) -> LLMInterface:
    provider = config.llm.provider

    if provider == "transformers":
        return TransformersLLM(
            model_id=config.llm.model_id,
            device=config.llm.device,
            torch_dtype=config.llm.torch_dtype,
            quantization=config.llm.quantization,
            allow_download=config.llm.allow_download,
            max_gpu_memory_gb=config.llm.max_gpu_memory_gb,
            max_new_tokens=config.llm.max_new_tokens,
            temperature=config.llm.temperature,
        )

    if provider == "llama_cpp":
        if not config.llm.model_path:
            raise ValueError("llama_cpp requires llm.model_path to a GGUF file.")
        return LlamaCppLLM(
            model_path=config.llm.model_path,
            binary_path=config.llm.llama_cpp_binary,
            context_length=config.llm.context_length,
            gpu_layers=config.llm.gpu_layers,
            threads=config.llm.threads,
            max_new_tokens=config.llm.max_new_tokens,
            temperature=config.llm.temperature,
        )

    raise ValueError(f"Unsupported LLM provider: {provider}")
