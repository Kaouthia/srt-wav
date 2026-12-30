# SRT to WAV / M4A

Created by [John Aldred](https://www.johnaldred.com).

Turn subtitle files into natural-sounding, timed voiceovers locally with [Kokoro](https://github.com/hexgrad/kokoro).

SRT to WAV / M4A is a lightweight browser-based interface for running Kokoro in a Docker container. Upload a single subtitle file or a whole batch, choose a voice (or blend two), and download narration that follows the original subtitle timings. The application runs on your own computer; no speech API, subscription or API key is required.

![Narration generator, live queue, completed audio and voice playground](docs/screenshots/main.png)

*A batch of three sample subtitle files rendered with a blend of Bella and Lewis.*

## Features

- Generate timed voiceovers directly from SRT subtitle files.
- Drag and drop multiple subtitle files and process them as a batch.
- Choose from all 28 English voices (British and American) and blend any two.
- Preview voices with custom text and control speaking speed.
- Set custom pronunciations for words and phrases across all voices.
- Save named voice presets; export a ZIP with one JSON file per preset and import them later.
- Generate both uncompressed WAV and AAC M4A from a single synthesis pass.
- Follow individual file progress, overall progress and estimated remaining time.
- Listen and seek using compact waveform players; download files separately or as a batch ZIP.
- Browse, play, download and delete generated files.

## Quick start

You need a 64-bit PC with an NVIDIA GPU, current drivers and Docker Compose v2.30.0 or newer. Start Docker before running setup. Docker handles Python, Kokoro and FFmpeg.

Browse to an **empty folder** and run the command for your system. Setup installs the [latest published release](https://github.com/Kaouthia/srt-wav/releases/latest). It skips drafts and pre-releases.

### Windows

Use [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with [WSL 2 and Linux containers](https://docs.docker.com/desktop/features/gpu/). In File Explorer, open the destination folder, type `powershell` in the address bar and press Enter.

```powershell
cmd /d /c "curl.exe -fsSLO https://raw.githubusercontent.com/Kaouthia/srt-wav/main/setup.cmd && .\setup.cmd"
```

### Linux

Use Docker Engine with the Compose plugin and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). Setup uses `curl` and `tar`.

```sh
curl -fsSLO https://raw.githubusercontent.com/Kaouthia/srt-wav/main/setup.sh && sh ./setup.sh
```

### Open the app

Visit [http://localhost:7860](http://localhost:7860). The first build downloads the Docker image and dependencies. The first voice preview or generation also downloads model files. Allow time and disk space for both.

The commands download only the [Windows setup script](setup.cmd) or [Linux setup script](setup.sh) from `main`. The script downloads the tagged source and saves the version in `.env` for Docker Compose and the WebUI. If GitHub has no published release, setup stops.

To run a local source checkout, use `docker compose up --build -d` in the folder containing `compose.yaml`. Without an installed release version, the Docker image and WebUI show `dev`.

This build requires CUDA. CPU-only systems, other GPU vendors and macOS are unsupported.

## Using the app

### Generate a voiceover

1. Drag one or more SRT files onto the upload area, or click it to choose files.
2. Select a voice or a saved preset. A blend of 0% uses only Voice 1; moving the slider right adds Voice 2.
3. Adjust speaking speed if desired. A value of 1.00 is normal; 0.95 is 5% slower.
4. Click **Generate audio**. The queue and progress bars update as each file is processed.
5. Listen to the results, then download the format you need. For a batch, use the ZIP download buttons.

You can use [the example subtitle file](examples/sample.srt) to try it out.

Your browser remembers the preset or custom voice settings from your last narration job. **Clear all** restores those settings. Previewing another voice leaves them unchanged.

### Experiment with voices

The **Voice playground** on the right lets you generate a preview without uploading an SRT. Select two voices, adjust their blend and speaking speed, and click **Generate & listen**.

Click **Use in narration** to copy the settings into the main form. To save a voice, enter a name and select **Save new**. Exported presets contain voice settings only; they do not contain generated audio or model weights.

When blending American and British voices, Voice 1 determines the pronunciation pipeline, except when the blend is set to 100% Voice 2.

### Customise pronunciations

The **Pronunciation dictionary** below the Voice playground starts with an editable rule that reads `CUDA` as `Cooda`. Select **Edit** beside it and choose **Preview pronunciation** to hear it with the current playground voice.

To add a rule, enter the word or phrase under **Written as** and how it should sound under **Pronounce as**. Preview it, then select **Add rule**. Choose **Match case** to restrict the rule to that capitalisation. For precise control, select **Use Kokoro phonemes** and enter the sounds without slashes.

Rules apply to whole words in previews and narration. Longer phrases take priority. Your original SRT files stay unchanged.

**Export JSON** saves the whole dictionary in one file. **Export ZIP** saves a separate JSON file for each rule. **Import ZIP / JSON** accepts either format and skips duplicates, keeping your existing pronunciations.

## Subtitle timing and audio formats

Each SRT file can cover up to **six hours**. The latest cue must end at or before `06:00:00,000`, including any silence before the first cue.

The output keeps the original subtitle cue start times and the final subtitle end time. Short utterances leave silence in their slots. If an utterance takes longer than its slot, FFmpeg speeds it up to fit without truncating speech. Overlapping cues are mixed.

For more natural narration, avoid splitting sentences across cues unnecessarily. A lower speaking speed may still be overridden by timing correction if there is not enough room in a subtitle slot.

Each input file produces:

- **WAV:** 24 kHz mono, 16-bit PCM (uncompressed).
- **M4A:** AAC audio, targeting 128 kbps.

Both formats are generated from the same speech synthesis pass. Up to 200 SRT files can be submitted in one batch, subject to a combined upload limit of approximately 31 MB in the WebUI. A failed file does not stop processing the other valid files. Cancellation takes effect between inference chunks and retains completed files.

## Output files

Select **Output files** in the main interface to find narration generated by the current or previous runs.

![Output files with waveform players, format filters, download and delete controls](docs/screenshots/output-files.png)

*The same three narrations, each with WAV and M4A downloads.*

WAV and M4A files belonging to the same generation are grouped together. Click a waveform to seek within the audio, download either format, or use the checkboxes to delete selected files. Filter to WAV or M4A before selecting files if you only want to delete one format.

### Where files are stored

The project stores the following data beside `compose.yaml`.

| Path | Contents |
| --- | --- |
| `cache/` | Downloaded Kokoro model and voice files |
| `output/` | Generated WAV and M4A files in per-job directories |
| `output/presets/` | Your saved voice presets |
| `output/pronunciations.json` | Your pronunciation dictionary, saved on first change |

Stopping, removing or rebuilding the container keeps this data. There is no automatic audio expiry. Batch ZIP archives are built on demand and are not permanently stored. Voice previews are held in memory until the next preview or a restart.

## Update

Let any running batch finish. In the folder containing `compose.yaml`, run the command for your system. It downloads the latest published release, rebuilds the image and starts the app. Your model cache, generated audio and presets stay in place. Back up any changes you made to project files such as `compose.yaml` because setup replaces them.

**Windows PowerShell**

```powershell
.\setup.cmd --update
```

**Linux**

```sh
sh ./setup.sh --update
```

## Stop, restart or remove

Run these commands in the same folder where you ran setup.

Stop the running application with the following command.

```sh
docker compose stop
```

Start it again:

```sh
docker compose start
```

Remove the application's container and network, keeping your local cache and files:

```sh
docker compose down
```

Remove the application image as well:

```sh
docker compose down --rmi all
```

To completely remove the project's downloaded models, generated audio and presets, first export or download anything you want to keep, then remove the container and delete the project folder. Docker's shared build cache may remain.

## Troubleshooting

- **Port 7860 is already in use:** Stop the other application using that port, or edit the host port in `compose.yaml` (the port before the final `:7860`). Open the corresponding localhost address.
- **CUDA is unavailable:** Verify that Docker can access your NVIDIA GPU. On Windows, confirm that Docker Desktop is using WSL 2 and Linux containers. On Linux, verify the NVIDIA Container Toolkit configuration.
- **First launch seems slow:** The initial build and first generation may download dependencies and model files. View the application log:
  ```sh
  docker compose logs -f
  ```
  Press Ctrl+C to leave the log view; the container continues running in detached mode.
- **Speech sounds rushed:** Some subtitle slots are too short for their text. Merge cues that split the same sentence or adjust the subtitle timing where appropriate.
- **How to check the application is running:**
  ```sh
  docker compose ps
  ```

## Acknowledgements

- [Kokoro](https://github.com/hexgrad/kokoro) and the [Kokoro-82M model](https://huggingface.co/hexgrad/Kokoro-82M) by hexgrad and contributors - speech synthesis and voice embeddings.
- [FFmpeg](https://ffmpeg.org/) - audio encoding and timing correction.
- [PyTorch](https://pytorch.org/) - GPU inference.
- [Flask](https://flask.palletsprojects.com/) - serves the WebUI locally.

## License

Copyright 2026 John Aldred.

The application source is licensed under the [Apache License 2.0](LICENSE). Third-party packages, model files and Docker base images retain their respective licenses. Kokoro's model and library are distributed separately under Apache 2.0.

See [CHANGELOG.md](CHANGELOG.md) for version history.
