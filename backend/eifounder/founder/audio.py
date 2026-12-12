"""Bounded PCM envelope for a future authenticated voice turn."""

from dataclasses import dataclass
from struct import Struct

PCM_SAMPLE_RATE = 16000
PCM_CHANNELS = 1
PCM_SAMPLE_BYTES = 2
MAX_CLIP_SECONDS = 15
WAV_HEADER = Struct("<4sI4s4sIHHIIHH4sI")
MAX_CLIP_FRAMES = PCM_SAMPLE_RATE * MAX_CLIP_SECONDS
MAX_WAV_BYTES = WAV_HEADER.size + MAX_CLIP_FRAMES * PCM_SAMPLE_BYTES


@dataclass(frozen=True)
class ClipSize:
    frames: int

    @property
    def duration_ms_ceiling(self) -> int:
        return (self.frames * 1000 + PCM_SAMPLE_RATE - 1) // PCM_SAMPLE_RATE


def validate_wav_pcm(clip: bytes) -> ClipSize:
    """Check the canonical WAV layout, deriving duration from actual in-memory bytes."""
    size = len(clip)
    if not WAV_HEADER.size < size <= MAX_WAV_BYTES:
        raise ValueError("audio_size")
    (
        riff,
        riff_size,
        wave,
        fmt,
        fmt_size,
        encoding,
        channels,
        sample_rate,
        byte_rate,
        alignment,
        bits,
        data,
        pcm_size,
    ) = WAV_HEADER.unpack_from(clip)
    if (
        (riff, wave, fmt, data) != (b"RIFF", b"WAVE", b"fmt ", b"data")
        or (fmt_size, encoding, channels, sample_rate, alignment, bits)
        != (16, 1, PCM_CHANNELS, PCM_SAMPLE_RATE, PCM_SAMPLE_BYTES, 16)
        or byte_rate != PCM_SAMPLE_RATE * PCM_SAMPLE_BYTES
    ):
        raise ValueError("audio_format")
    if riff_size != size - 8 or pcm_size != size - WAV_HEADER.size or pcm_size % alignment:
        raise ValueError("audio_length")
    return ClipSize(frames=pcm_size // alignment)
