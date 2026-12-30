FROM pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends espeak-ng ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir 'kokoro==0.9.4' 'transformers<5' 'Flask>=3.1,<4' 'numpy<3'
COPY app.py pronunciations.py index.html files.html audio-ui.js audio-ui.css pronunciations.js /app/
EXPOSE 7860
CMD ["python", "-u", "app.py"]
