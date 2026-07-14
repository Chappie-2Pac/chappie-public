from chappie_core.config import ChappieConfig
from interfaces.tts_interface import TTSInterface
from interfaces.tts_backends import CommandTTS, EspeakTTS, PiperTTS


def build_tts(config: ChappieConfig) -> TTSInterface:
    provider = config.tts.provider

    if provider == "piper":
        if not config.tts.model_path:
            raise ValueError("piper provider requires tts.model_path.")
        return PiperTTS(model_path=config.tts.model_path, binary_path=config.tts.binary_path)

    if provider == "espeak":
        return EspeakTTS(binary_path=config.tts.binary_path, voice=config.tts.voice)

    if provider == "command":
        if not config.tts.command_template:
            raise ValueError("command provider requires tts.command_template.")
        return CommandTTS(
            command_template=config.tts.command_template,
            model_path=config.tts.model_path,
        )

    raise ValueError(f"Unsupported TTS provider: {provider}")
