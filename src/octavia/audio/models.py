"""Where the voice models live, and how to fetch them once (they are gitignored)."""

from pathlib import Path

import httpx

from octavia.config import Settings

KOKORO_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
WHISPER_FILES = ["config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
PHONEME_REPO = "onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX"


def missing_models(settings: Settings) -> list[Path]:
    needed = [
        settings.whisper_dir / "model.bin",
        settings.kokoro_model_path,
        settings.kokoro_voices_path,
    ]
    return [p for p in needed if not p.exists()]


def missing_phoneme_model(settings: Settings) -> list[Path]:
    """Kept apart: a missing phoneme model disables drills, not conversation voice."""
    needed = [settings.phoneme_model_path, settings.phoneme_dir / "vocab.json"]
    return [p for p in needed if not p.exists()]


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")  # never leave a half file under the real name
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r  {dest.name}: {done * 100 // total} %", end="", flush=True)
    print()
    tmp.rename(dest)


def download_all(settings: Settings) -> None:
    """Fetch whatever is missing: Whisper from Hugging Face, Kokoro from its GitHub release."""
    if not (settings.whisper_dir / "model.bin").exists():
        from huggingface_hub import snapshot_download  # comes with faster-whisper

        print(f"⬇️  Whisper {settings.stt_model} → {settings.whisper_dir}")
        snapshot_download(
            f"Systran/faster-whisper-{settings.stt_model}",
            local_dir=settings.whisper_dir,
            allow_patterns=WHISPER_FILES,
        )
    if missing_phoneme_model(settings):
        from huggingface_hub import snapshot_download

        rel = settings.phoneme_model_path.relative_to(settings.phoneme_dir).as_posix()
        print(f"⬇️  Phoneme model ({settings.phoneme_model_variant}) → {settings.phoneme_dir}")
        snapshot_download(
            PHONEME_REPO,
            local_dir=settings.phoneme_dir,
            allow_patterns=[rel, "vocab.json", "preprocessor_config.json", "config.json"],
        )
    for path in (settings.kokoro_model_path, settings.kokoro_voices_path):
        if not path.exists():
            print(f"⬇️  {path.name} → {path.parent}")
            _download(f"{KOKORO_RELEASE}/{path.name}", path)
