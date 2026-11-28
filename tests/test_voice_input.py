from array import array
from struct import pack
from types import SimpleNamespace

from vanguard.voice_input import (SAMPLE_RATE, MicrophoneRecorder, append_transcript,
                                  discover_whisper_model, transcribe_pcm)


def test_voice_input_finds_an_existing_lm_studio_whisper_gguf(tmp_path):
    model_path = (tmp_path / "handy-computer" / "whisper-large-v3-turbo-gguf"
                  / "whisper-large-v3-turbo-F16.gguf")
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"fixture model")

    assert discover_whisper_model(tmp_path) == model_path.resolve()


def test_voice_transcript_is_appended_without_losing_typed_draft():
    assert append_transcript("Add a settings screen", "Also save the selected language.") == (
        "Add a settings screen\nAlso save the selected language."
    )
    assert append_transcript("", "Create a plan.") == "Create a plan."


def test_microphone_recorder_returns_float32_audio_and_stops_cleanly():
    settings = {}

    class FakeStream:
        def __init__(self, **kwargs):
            settings.update(kwargs)

        def start(self):
            settings["callback"](pack("<ff", 0.25, -0.25), 2, None, None)

        def stop(self):
            settings["stopped"] = True

        def close(self):
            settings["closed"] = True

    recorder = MicrophoneRecorder(stream_factory=FakeStream)
    recorder.start()
    pcm = recorder.stop()

    assert settings["samplerate"] == SAMPLE_RATE
    assert settings["channels"] == 1
    assert settings["dtype"] == "float32"
    assert list(pcm) == [0.25, -0.25]
    assert settings["stopped"] and settings["closed"]


def test_voice_input_transcribes_with_the_selected_local_whisper_model(tmp_path):
    model_path = tmp_path / "whisper-large-v3-turbo-F16.gguf"
    model_path.write_bytes(b"fixture model")
    calls = {}

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def run(self, pcm, **options):
            calls["pcm"] = pcm
            calls["options"] = options
            return SimpleNamespace(text="Создай план для Vanguard.")

    class Model:
        def __init__(self, path, **options):
            calls["model"] = (path, options)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def session(self):
            return Session()

    pcm = array("f", [0.1, -0.1] * 1600)
    transcript = transcribe_pcm(pcm, model_path, model_factory=Model)

    assert transcript == "Создай план для Vanguard."
    assert calls["model"] == (str(model_path.resolve()), {"backend": "auto"})
    assert calls["pcm"] is pcm
    assert calls["options"] == {"language": None, "timestamps": "none"}
