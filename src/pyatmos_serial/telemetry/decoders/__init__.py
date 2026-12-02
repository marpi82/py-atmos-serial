"""Payload decoders registered by the telemetry pipeline."""

from pyatmos_serial.telemetry.decoders.c0_reply import decode_c0_reply
from pyatmos_serial.telemetry.decoders.c0_wg import decode_c0_wg
from pyatmos_serial.telemetry.decoders.display import (
    assemble_display_record_stream,
    decode_display,
    decode_display_payloads,
)
from pyatmos_serial.telemetry.decoders.identify import decode_identify

# Display frames are handled by TelemetryPipeline (per-frame + window assemble).
DEFAULT_DECODERS = (
    decode_c0_wg,
    decode_c0_reply,
    decode_identify,
)

__all__ = [
    "DEFAULT_DECODERS",
    "assemble_display_record_stream",
    "decode_c0_reply",
    "decode_c0_wg",
    "decode_display",
    "decode_display_payloads",
    "decode_identify",
]
