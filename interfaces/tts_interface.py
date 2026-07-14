from abc import ABC, abstractmethod
from typing import Optional, Dict, Any


class TTSInterface(ABC):
    """
    Abstract interface for Text-to-Speech backends.

    Converts text into spoken audio output.
    """

    @abstractmethod
    def synthesize(
        self,
        text: str,
        *,
        output_path: str,
        language: Optional[str] = None,
        voice: Optional[str] = None,
    ) -> None:
        """
        Synthesize speech from text and write it to an audio file.

        Parameters
        ----------
        text:
            Text to be converted to speech.
        output_path:
            Target path for the generated audio file.
        language:
            Optional language hint (e.g. "en", "de").
        voice:
            Optional voice identifier (backend-specific).
        """
        raise NotImplementedError

    @abstractmethod
    def get_backend_info(self) -> Dict[str, Any]:
        """
        Return static information about the TTS backend.

        Examples:
        - engine_name
        - supported_languages
        - available_voices
        - offline_capable
        """
        raise NotImplementedError

    @abstractmethod
    def supports_streaming(self) -> bool:
        """
        Indicates whether the TTS backend supports streaming output.
        """
        raise NotImplementedError
