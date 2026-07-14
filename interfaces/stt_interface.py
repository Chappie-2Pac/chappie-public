from abc import ABC, abstractmethod
from typing import Optional, Dict, Any


class STTInterface(ABC):
    """
    Abstract interface for Speech-to-Text backends.

    Converts audio input into textual representation.
    """

    @abstractmethod
    def transcribe(
        self,
        audio_path: str,
        *,
        language: Optional[str] = None,
        context_hint: Optional[str] = None,
    ) -> str:
        """
        Transcribe an audio file into text.

        Parameters
        ----------
        audio_path:
            Path to an audio file (wav, mp3, etc.).
        language:
            Optional language hint (e.g. "en", "de").
        context_hint:
            Optional textual hint to improve recognition accuracy.

        Returns
        -------
        str:
            Transcribed text.
        """
        raise NotImplementedError

    @abstractmethod
    def get_backend_info(self) -> Dict[str, Any]:
        """
        Return static information about the STT backend.

        Examples:
        - engine_name
        - supported_languages
        - offline_capable
        - realtime_capable
        """
        raise NotImplementedError

    @abstractmethod
    def supports_streaming(self) -> bool:
        """
        Indicates whether the STT backend supports streaming input.
        """
        raise NotImplementedError
