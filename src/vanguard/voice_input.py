"""Local voice-input primitives for the Vanguard desktop composer."""

import os
import sys
import threading
from array import array
from pathlib import Path

SAMPLE_RATE = 16_000
MAX_RECORDING_SECONDS = 10 * 60


class VoiceInputError(RuntimeError):
    """An actionable error raised by local microphone or transcription steps."""


def discover_whisper_model(models_root=None, configured_path=None):
    """Find the user's configured or cached Whisper GGUF model."""
    if configured_path is not None:
        candidate = Path(configured_path).expanduser()
        return candidate.resolve() if candidate.is_file() and candidate.suffix.casefold() == ".gguf" else None

    environment_path = os.environ.get("VANGUARD_WHISPER_MODEL")
    if environment_path:
        candidate = Path(environment_path).expanduser()
        return candidate.resolve() if candidate.is_file() and candidate.suffix.casefold() == ".gguf" else None

    root = Path(models_root).expanduser() if models_root else Path.home() / ".lmstudio" / "models"
    if not root.is_dir():
        return None
    candidates = [path.resolve() for path in root.rglob("*.gguf")
                  if path.is_file() and "whisper" in path.name.casefold()]
    if not candidates:
        return None
    candidates.sort(key=lambda path: (
        "large-v3-turbo" not in path.name.casefold(),
        "q8_0" not in path.name.casefold(),
        "q5_k_m" not in path.name.casefold(),
        path.as_posix().casefold(),
    ))
    return candidates[0]


def append_transcript(existing_text, transcript):
    """Append reviewed speech text without deleting the user's typed draft."""
    transcript = (transcript or "").strip()
    existing_text = existing_text or ""
    if not transcript:
        return existing_text
    separator = "" if not existing_text or existing_text[-1].isspace() else "\n"
    return existing_text + separator + transcript


class MicrophoneRecorder:
    """Capture mono 16 kHz float32 audio in memory until stopped."""

    def __init__(self, stream_factory=None, max_seconds=MAX_RECORDING_SECONDS):
        if max_seconds <= 0:
            raise ValueError("max_seconds must be positive")
        self._stream_factory = stream_factory
        self._max_frames = int(SAMPLE_RATE * max_seconds)
        self._chunks = []
        self._frames = 0
        self._lock = threading.Lock()
        self._stream = None
        self._input_status = ""

    @property
    def duration_seconds(self):
        with self._lock:
            return self._frames / SAMPLE_RATE

    @property
    def limit_reached(self):
        with self._lock:
            return self._frames >= self._max_frames

    def start(self):
        if self._stream is not None:
            raise VoiceInputError("Запись уже идёт.")
        if self._stream_factory is None:
            try:
                import sounddevice as sd
            except ImportError as error:
                raise VoiceInputError(
                    "Компонент микрофона не установлен. Запусти установку Vanguard с голосовой поддержкой."
                ) from error
            self._stream_factory = sd.InputStream
        self._chunks = []
        self._frames = 0
        self._input_status = ""
        try:
            self._stream = self._stream_factory(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._capture
            )
            self._stream.start()
        except Exception as error:
            self.abort()
            raise VoiceInputError(f"Не удалось открыть микрофон: {error}") from error

    def _capture(self, indata, frames, _time_info, status):
        if status:
            self._input_status = str(status)
        if hasattr(indata, "tobytes"):
            data = indata.tobytes()
        else:
            data = memoryview(indata).tobytes()
        with self._lock:
            remaining = self._max_frames - self._frames
            count = min(max(0, frames), max(0, remaining), len(data) // 4)
            if count:
                self._chunks.append(data[:count * 4])
                self._frames += count

    def stop(self):
        if self._stream is None:
            raise VoiceInputError("Запись с микрофона не запущена.")
        stream, self._stream = self._stream, None
        try:
            stream.stop()
        except Exception as error:
            try:
                stream.close()
            except Exception:
                pass
            self._chunks = []
            raise VoiceInputError(f"Не удалось завершить запись с микрофона: {error}") from error
        finally:
            try:
                stream.close()
            except Exception:
                pass
        with self._lock:
            audio_bytes = b"".join(self._chunks)
            self._chunks = []
        if not audio_bytes:
            raise VoiceInputError("Микрофон не передал звук. Проверь устройство ввода и попробуй ещё раз.")
        pcm = array("f")
        pcm.frombytes(audio_bytes)
        if sys.byteorder != "little":
            pcm.byteswap()
        return pcm

    def abort(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._chunks = []
            self._frames = 0


def transcribe_pcm(pcm, model_path, language=None, *, model_factory=None):
    """Transcribe mono 16 kHz float32 PCM with a local Whisper GGUF model."""
    model_path = Path(model_path).expanduser().resolve()
    if not model_path.is_file():
        raise VoiceInputError(f"Whisper-модель не найдена: {model_path}")
    if pcm is None or len(pcm) == 0:
        raise VoiceInputError("Запись пустая. Запиши голосовое сообщение ещё раз.")

    if model_factory is None:
        try:
            import transcribe_cpp
        except ImportError as error:
            raise VoiceInputError(
                "Компонент локального Whisper не установлен. Запусти установку Vanguard с голосовой поддержкой."
            ) from error
        model_factory = transcribe_cpp.Model

    try:
        with model_factory(str(model_path), backend="auto") as model:
            with model.session() as session:
                result = session.run(pcm, language=language, timestamps="none")
    except Exception as error:
        raise VoiceInputError(f"Локальный Whisper не смог распознать запись: {error}") from error

    transcript = (result.text or "").strip()
    if not transcript:
        raise VoiceInputError("Речь не распознана. Попробуй говорить ближе к микрофону и чуть дольше.")
    return transcript
