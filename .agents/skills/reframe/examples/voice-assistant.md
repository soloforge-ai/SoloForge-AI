# Example: Voice Assistant

## User's plain-language problem
“My voice assistant sometimes starts listening too early, stops while someone is still speaking, and struggles when several people talk.”

## Reframe directions to investigate
These are candidate terms to research, not pre-verified findings:
- Voice Activity Detection (VAD)
- Endpointing
- VAD hangover or padding
- Speaker diarization
- Overlapping speech detection
- Automatic Speech Recognition (ASR)
- Streaming transcription
- Acoustic echo cancellation
- Noise suppression
- Turn-taking or turn detection

## What a good result should distinguish
- Detecting speech versus deciding that a conversational turn has ended.
- Speaker diarization versus speaker identification.
- Single-speaker segmentation versus overlapping speech.
- Acoustic front-end problems versus ASR transcription errors.
- Streaming latency versus final transcript accuracy.

## Hidden considerations to test
- Background noise, accents, microphone distance, and room acoustics.
- False starts, short pauses, interruptions, and overlapping speakers.
- Latency budget and partial versus final transcript behavior.
- Whether audio is stored, processed locally, or sent to a provider.
- Consent, retention, privacy, and speaker-label uncertainty.

## Success signal
The rewritten problem identifies the exact audio pipeline stages that fail and separates speech detection, endpointing, diarization, and recognition where evidence supports those distinctions.
