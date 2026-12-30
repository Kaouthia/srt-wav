# Changelog

This file tracks changes to narration, voice settings, and output management in SRT to WAV / M4A.

## v0.4.2 - 2026-12-30 - Add a shared pronunciation dictionary with ZIP and JSON support

### Added

- Set pronunciations for words and phrases across all voices, previews and narration. The dictionary includes an editable rule for CUDA.
- Preview pronunciations before saving them. Rules can match case or use Kokoro phonemes, with a link to the English phoneme list and examples.
- Import and export the dictionary as JSON or a ZIP of individual rules. Imports keep existing rules when duplicates are found.

## v0.4.1 - 2026-12-30 - Improve narration, output management and setup

### Added

- The browser remembers the last preset or custom voice settings used for narration, including blend and speed. Trying a preview leaves that choice unchanged.
- Install or update to the latest published GitHub release from the command line on Windows or Linux. Both setup scripts check for Docker Compose v2.30.0 or newer.
- The Docker image and both WebUI pages use the version from the GitHub release tag.

### Fixed

- **Clear all** now stops playback, clears the queue and results, resets progress and restores the last narration settings. Saved audio remains available under **Output files**.
- Reloading the page no longer brings back a cleared batch.
- Elapsed time stops when a batch finishes, even if you reload the page later.
- Returning to narration after deleting audio shows only the players and downloads still available.
- Searching or filtering **Output files** removes hidden files from the selection before deletion.
- Updating the selected voice preset also refreshes the narration controls.

### Documentation

- Documented the six-hour limit per subtitle file and replaced the mock screenshots with real generation results.

## v0.4.0 - Add a drag-and-drop queue, live progress bars, and waveform players

### Added

- Drag and drop SRT files into a scrollable queue that shows each file's status.
- Track progress separately for the current file and the full batch.
- Seek through generated audio with compact waveform players that show the playback position.

### Changed

- **Output files** now groups each WAV file with its M4A counterpart.
- Audio and ZIP downloads use the same download icon.

### Documentation

- Added setup instructions, a sample SRT file and screenshots.

## v0.3.0 - Add batch generation, M4A output, and file management

### Added

- Generate narration for multiple SRT files in one batch.
- Create both WAV and AAC-encoded M4A files in a single generation pass.
- Download a ZIP containing all WAV files, all M4A files, or both formats.
- Browse, play, download, and delete generated audio from **Output files**.

## v0.2.0 - Add voice previews, blending, and presets

### Added

- Preview voices with your own text in the **Voice playground**.
- Choose from 28 English voices, blend two voices, and adjust speaking speed.
- Save voice settings as named presets and exchange them as a ZIP containing one JSON file per preset.

## v0.1.0 - Generate timed WAV narration from SRT files with Kokoro

### Added

- Generate WAV narration locally with Kokoro in Docker, aligned to the timings in an SRT file.
- Monitor generation progress and cancel a running job.
