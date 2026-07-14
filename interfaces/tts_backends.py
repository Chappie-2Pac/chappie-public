import shlex
import shutil
import subprocess
from typing import Any, Dict, Optional

from interfaces.tts_interface import TTSInterface


class PiperTTS(TTSInterface):
    def __init__(self, *, model_path: str, binary_path: str = "piper") -> None:
        self.model_path = model_path
        self.binary_path = binary_path

    def synthesize(
        self,
        text: str,
        *,
        output_path: str,
        language: Optional[str] = None,
        voice: Optional[str] = None,
    ) -> None:
        if not self.model_path:
            raise ValueError("Piper requires a model_path.")
        cmd = [
            self.binary_path,
            "--model",
            self.model_path,
            "--output_file",
            output_path,
        ]
        if voice:
            cmd.extend(["--speaker", voice])
        subprocess.run(cmd, input=text, text=True, check=True)

    def get_backend_info(self) -> Dict[str, Any]:
        return {
            "engine_name": "piper",
            "model_path": self.model_path,
            "binary_path": self.binary_path,
            "binary_available": bool(shutil.which(self.binary_path)),
            "offline_capable": True,
        }

    def supports_streaming(self) -> bool:
        return False


class EspeakTTS(TTSInterface):
    def __init__(self, *, binary_path: str = "espeak-ng", voice: Optional[str] = None) -> None:
        self.binary_path = binary_path
        self.voice = voice

    def synthesize(
        self,
        text: str,
        *,
        output_path: str,
        language: Optional[str] = None,
        voice: Optional[str] = None,
    ) -> None:
        cmd = [self.binary_path]
        voice_hint = voice or language or self.voice
        if voice_hint:
            cmd.extend(["-v", voice_hint])
        cmd.extend(["-w", output_path, text])
        subprocess.run(cmd, check=True)

    def get_backend_info(self) -> Dict[str, Any]:
        return {
            "engine_name": "espeak",
            "binary_path": self.binary_path,
            "binary_available": bool(shutil.which(self.binary_path)),
            "offline_capable": True,
        }

    def supports_streaming(self) -> bool:
        return False


class CommandTTS(TTSInterface):
    def __init__(self, *, command_template: str, model_path: Optional[str] = None) -> None:
        self.command_template = command_template
        self.model_path = model_path

    def synthesize(
        self,
        text: str,
        *,
        output_path: str,
        language: Optional[str] = None,
        voice: Optional[str] = None,
    ) -> None:
        if not self.command_template:
            raise ValueError("Command TTS requires a command_template.")
        payload = self.command_template.format(
            text=text,
            output_path=output_path,
            language=language or "",
            voice=voice or "",
            model_path=self.model_path or "",
        )
        cmd = shlex.split(payload)
        subprocess.run(cmd, check=True)

    def get_backend_info(self) -> Dict[str, Any]:
        return {
            "engine_name": "command",
            "command_template": self.command_template,
            "model_path": self.model_path,
            "offline_capable": True,
        }

    def supports_streaming(self) -> bool:
        return False
