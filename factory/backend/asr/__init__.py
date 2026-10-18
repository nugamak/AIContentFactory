"""ASR domain foundation for ``s1.transcribe`` (S1 plan §7, G8, G12, AR-1, AR-2).

Everything here is plain Python: no ASR, CUDA or numpy import. The faster-whisper backend that
implements ``backend.AsrBackend`` arrives with the S1.2c slice and imports its runtime lazily.
"""
