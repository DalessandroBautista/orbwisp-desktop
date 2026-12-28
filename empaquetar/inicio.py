"""Packaged entry point. Probe native codecs before launching the GUI in CI."""
import sys

if "--check-runtime" in sys.argv:
    import av
    from cryptography.hazmat.primitives.asymmetric import ed25519
    import ctranslate2
    import faster_whisper
    import sherpa_onnx
    from claude_live.i18n import LANGUAGES
    from claude_live import __main__ as desktop

    if not all((av, ed25519, ctranslate2, faster_whisper, sherpa_onnx, desktop, LANGUAGES)):
        raise RuntimeError("Missing desktop dependency")
else:
    from claude_live.__main__ import main
    main()
