# gemini-audio-transcription-api
REST API for gemini audio transcription

Build and run
```
docker compose up -d --build
```

Usage example:
```
curl -X POST "http://127.0.0.1:8000/describe-audio" \
     -H "Authorization: Bearer <API_BEARER_TOKEN>" \
     -F "prompt=Transcribe the audio. If multiple speakers are present, please identify them using labels. For example Speaker A, Speaker B at the beginning of each line spoken by that individual" \
     -F "audio_file=@./speech.wav"
```

amd64 docker image: https://hub.docker.com/repository/docker/theapu/gemini-audio-transcription-api/general
