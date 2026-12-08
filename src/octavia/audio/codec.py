"""Audio encode/decode with PyAV (bundles ffmpeg's libraries: no system ffmpeg needed).

Telegram voice notes are OGG/Opus. We decode them ourselves into 16 kHz mono float32 for
Whisper (faster-whisper's own decoder is not compatible with PyAV 19), and encode Kokoro's
24 kHz float32 output to OGG/Opus at 48 kHz (Opus' native rate). Everything stays in memory.
"""

import io

import av
import numpy as np
from numpy.typing import NDArray

WHISPER_RATE = 16_000
OPUS_RATE = 48_000


def decode_to_pcm(data: bytes, rate: int = WHISPER_RATE) -> NDArray[np.float32]:
    """Any audio container (OGG/Opus, MP3, WAV…) → mono float32 samples at `rate`."""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
    chunks: list[NDArray[np.float32]] = []
    with av.open(io.BytesIO(data), "r") as container:
        for frame in container.decode(audio=0):
            chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
        chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def encode_ogg_opus(samples: NDArray[np.float32], rate: int, bitrate: int = 32_000) -> bytes:
    """Mono float32 samples → OGG/Opus bytes (what Telegram's send_voice expects)."""
    buf = io.BytesIO()
    with av.open(buf, "w", format="ogg") as out:
        stream = out.add_stream("libopus", rate=OPUS_RATE)
        stream.layout = "mono"
        stream.bit_rate = bitrate
        frame = av.AudioFrame.from_ndarray(
            np.ascontiguousarray(samples, dtype=np.float32).reshape(1, -1),
            format="flt",
            layout="mono",
        )
        frame.sample_rate = rate
        resampler = av.AudioResampler(format="s16", layout="mono", rate=OPUS_RATE)
        for f in resampler.resample(frame) + resampler.resample(None):
            for packet in stream.encode(f):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return buf.getvalue()
