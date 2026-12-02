---
applyTo: "src/pyatmos_serial/protocol/**"
---

# Protocol

ATMOSNET framing is implemented from captured traffic and lab documentation.

- Sync is `EE BB`. Header CRC-8 poly `0x2F` init `0xFF`. Payload CRC-16/XMODEM.
- Type 1/2 carry a payload; types 4 and F are header-only.
- `CODEC_IMPLEMENTED` is `True` while this module parses live/captured frames.
- Do not invent opcodes or field meanings without a capture-backed test.
- Prefer adding a telemetry decoder over guessing inside the frame parser.
