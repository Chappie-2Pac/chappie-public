from abc import ABC, abstractmethod
from typing import Optional, Dict, Any


class LLMInterface(ABC):
    """
    Abstract interface for all Large Language Model backends.

    Chappie Core communicates with LLMs ONLY through this interface.
    """

    @abstractmethod
    def generate(
        self,
        prompt: str,
        *,
        context: Optional[str] = None,
        thinking_mode: str = "adaptive",  # fast | deep | adaptive
        max_thinking_tokens: Optional[int] = None,
        temperature: float = 0.2,
        stop: Optional[list[str]] = None,
    ) -> str:
        """
        Generate a response from the LLM.

        Parameters
        ----------
        prompt:
            The primary user or system prompt.
        context:
            Optional additional context (memory, summaries, constraints).
        thinking_mode:
            Controls reasoning depth. Must be respected by implementation.
        max_thinking_tokens:
            Upper bound for internal reasoning tokens. None = unlimited.
        temperature:
            Sampling temperature. Low by default for stability.
        stop:
            Optional stop sequences.

        Returns
        -------
        str:
            Final generated text output.
        """
        raise NotImplementedError

    @abstractmethod
    def get_model_info(self) -> Dict[str, Any]:
        """
        Return static information about the underlying model.

        Examples:
        - model_name
        - parameter_count
        - quantization
        - max_context_length
        - device
        """
        raise NotImplementedError

    @abstractmethod
    def supports_deep_thinking(self) -> bool:
        """
        Indicates whether the model backend supports extended reasoning
        or chain-of-thought style inference.
        """
        raise NotImplementedError
