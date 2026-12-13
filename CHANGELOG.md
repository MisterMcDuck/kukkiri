# Changelog

## 0.16.2

### Fixes

- Videos with a wrong frame rate in the file no longer come out too long and out of sync
- Logs list all restore options
- The add-mosaic command works again
- kiyo-ltx's memory-mapped test option no longer turns restored areas black on Windows
- If kiyo-ltx produces invalid values (NaN), the restore stops with an error instead of writing black areas

## 0.16.1

### Fixes

- Faster restores: up to about 35% less time with kiyo-v4 and kiyo-ltx, most on 1080p and larger videos
- kiyo-ltx starts faster on GPUs with 32 GB or more: its model loads in seconds on Linux and in about half the time on Windows with NVIDIA
- Clearer logs: face mosaics left unrestored on purpose are listed with their times

## 0.16.0

### New

- AMD GPUs (alpha): Radeon RX 7900 / 7800 / 7700 and RX 9070 / 9060 on Windows 11 ([kukkiri-setup-amd.exe](https://huggingface.co/treehog/kukkiri/resolve/main/windows/kukkiri-setup-amd.exe)) and Linux. Slower than NVIDIA
- Settings profiles: save the restore settings under a name and switch between them (Advanced)
- When the queue finishes, the PC can sleep or shut down (the button next to Watch)

### Fixes

- A clip that runs out of GPU memory in kiyo-ltx is tried once more before the restore fails
- Restores work with FFmpeg 9 (they failed at once with "Unrecognized option 'vsync'"); FFmpeg 4.4 keeps working
- Less GPU memory for 4K VR and other video above 1080p, which ran out of memory on 16 GB cards

## 0.15.8

### Fixes

- kiyo-ltx on Windows runs at full speed when kukkiri or its models folder is in a folder with non-English characters (it ran uncompiled, slower)

## 0.15.7

### Fixes

- A mosaic that suddenly grows, jumps or is cut by the edge of the picture no longer flashes unrestored for a frame

### Changes

- kiyo-ltx minimum area size (Advanced, or `--ltx-min-size`): areas smaller than this share of the picture height are restored by kiyo, larger ones by kiyo-ltx. Lower it if small areas look smeared or change shape between frames
- The kiyo-ltx strength setting has an (i) that explains when to change it

## 0.15.6

### Changes

- The update prompt has a Quick update button when an update is a quick one (a few MB, settings and models kept) and no longer shows the installer download

### Fixes

- Restores on Windows work when kukkiri or its models folder is in a folder with non-English characters
- On NVIDIA systems without the driver's video decoder and encoder libraries (some Docker setups and rented GPUs), restores read and write video with ffmpeg instead of failing, and say so in the log (kiyo-ltx running in passes and `--gpus` still need them). On GPUs without a video encoder (A100, H100) the video is encoded with ffmpeg

## 0.15.5

### Fixes

- kiyo-ltx on smaller GPUs uses less GPU memory in its last pass, so it is much less likely to run out there, and an out-of-memory error is now logged before the cleanup

## 0.15.4

### New

- The app shows how long each finished video took, in its Time left column
- Model downloads, announcements and the app's full-installer updates use a Hugging Face mirror when `HF_ENDPOINT` is set (for example `https://hf-mirror.com`), for networks that cannot reach huggingface.co
- Model files downloaded by hand from Hugging Face are recognised under their published names: put them in one folder and pick it as the Weights folder (Advanced). They are checked and moved into place at the first restore, and a missing file is named
- kiyo-ltx uses comfy-kitchen's int8 attention and fp16 convolution kernels when the comfy-kitchen package is installed (optional; faster on some GPUs, output not bit-identical). Without it nothing changes (thanks to @sh202603)

### Fixes

- Only missing model files are downloaded: files already in the Weights folder are never replaced (they may be your own weights), and nothing is downloaded into a folder with your own trained detector. `kukkiri download-weights` still replaces files that differ from the release

## 0.15.3

### Fixes

- GPU memory limit errors are reported as the limit, not as system memory, and the details always go into the log
- kiyo-ltx frees locked memory between passes

## 0.15.2

### New

- The app shows each video's progress as a percentage on its bar (with one decimal, so it visibly moves on long restores)
- The app can show short announcements from the kukkiri team (once each), and asks again at every start to update a version that has a known problem

### Fixes

- kiyo-ltx uses less GPU memory in its VAE: about 0.5 GB less in one pass and 1 GB less in the staged pass on 16 GB cards (thanks to @sh202603)

## 0.15.1

This update comes as the full installer once (about 3 GB); quick in-app updates work again after it.

### Fixes

- Windows: in-app updates downloaded and prepared the new version but never applied it at the next start; they now apply
- Windows: every update step is written to `kukkiri-update.log` in the log folder, including at start-up; an update left waiting is offered again with Restart now
- 8K VR on a GPU without enough memory stops right away and says how much it needs (it ran out of memory a few minutes in)

## 0.15.0

### New

- kiyo-ltx strength (`--ltx-strength`, and in the app under Advanced): how strongly kiyo-ltx applies its restoration training (default 1.0; 0.7 to 1.2 recommended). Lower values invent less detail but restore less firmly; any value other than 1.0 downloads a 1.3 GB file once, and restoring is just as fast

### Fixes

- `-o` with a folder (an existing one, or a path ending in `/`) for a single input video writes the usual file name inside it (it took the folder as the file name, and the final step failed)

## 0.14.3

### Faster

- kiyo-ltx on 32 GB GPUs is about 40% faster: the whole model now stays on the GPU (these cards report a bit under 32 GB and ran in low-VRAM mode)
- kiyo-ltx on GPUs under 32 GB is about 14% faster: the model blocks streamed from RAM are copied one block ahead, while the block before runs (thanks to @sh202603)

### New

- `--bitrate MBPS` sets the output's average bitrate directly (command line; replaces `--quality`)
- Windows: each release from now on also has a small installer of its code alone (`kukkiri-update-<version>.exe` on GitHub), to go back to it later in seconds; see the Windows guide
- In-app updates write each step (offered, downloaded, checked, handed over, or why it failed) to `kukkiri-update.log` in the log folder
- Hugging Face keeps the newest full installer of every minor version from 0.13 on, besides the five newest

### Fixes

- 8K VR (and any output wider or taller than 4096) is encoded as HEVC: H.264 stops at 4096 a side, and such videos failed right after the start
- Windows guide: uninstalling also removes the downloaded models (the guide said they were kept); how to keep them for a reinstall

## 0.14.2

### Fixes

- The update check runs at every start (it ran once a day, so a version released after the day's first start was only offered the next day); Later puts an update off for the rest of the day
- Output quality "Same as the source" now comes out about the source's size (it averaged a bit under, which could show slight banding in smooth gradients)
- Long 4K and VR restores hand unused GPU memory back after busy scenes when the card is nearly full (e.g. about 2 GB less at the peak on a 24 GB card), so they are less likely to run out of memory late in the video

## 0.14.1

### New

- Move videos up and down the queue (▲ ▼ next to Remove): the queue restores from the top
- Output quality in Advanced (`--quality` on the command line): same as the source (default), smaller files, or higher

### Fixes

- Windows: PyTorch hands unused GPU memory back on long runs, as on Linux (about 9 % faster for kiyo-v4 at 4K in our test)
- Restored videos come out about the size of the source (they were 1.5x larger, and up to 2x on low-bitrate videos such as 540p)

## 0.14.0

### New

- In-app updates on Windows (alpha): kukkiri tells you when a new version is out and shows its notes; most updates download a few MB instead of the full installer, and a version that does not start is rolled back automatically. This release still needs the full installer once; quick updates start with the next one
- Earlier Windows installers stay available on Hugging Face (the last five versions)
- Resource use in Advanced (alpha): cap kukkiri's GPU memory, RAM and GPU time (`--gpu-memory`, `--ram`, `--gpu-time` on the command line)
- Pause button: freeze a restore and resume it later

### Fixes

- After running out of GPU memory, kukkiri now stops instead of staying open with the GPU memory still in use
- Restores of long videos (15 minutes or more, or several GPUs) no longer keep up to a few GB of GPU memory in the background ([#10](https://github.com/treehog2/kukkiri/issues/10), thanks to @sh202603 for the report and the fix)
- 4K on 8 GB GPUs no longer runs out of GPU memory
- kiyo-ltx above 1080p on 16 GB GPUs runs in passes instead of running out of GPU memory ([#9](https://github.com/treehog2/kukkiri/issues/9), thanks to @sh202603 for the measurements)
- kiyo-v4 on 6 GB GPUs; videos above 1080p are restored at 1080p on GPUs under 8 GB

## 0.13.0

Much less morphing: fixes for mosaics that sit close together, merge or split, and for kiyo-ltx's chunk seams.

### Fixes

- No more morphing on still shots where two mosaics sit close together: a weak box spanning both no longer splits the restoration in two
- When two mosaics merge into one, or one separates into two, the restoration fades across over 12 frames where the two areas overlap, instead of switching in one frame
- A mosaic the detector half-misses for a single frame no longer flashes back for that frame
- kiyo-ltx: no more details drawn twice where its 3-second chunks overlap (an eye or a nail changing mid-blend); each chunk continues from the previous one

## 0.12.3

### Fixes

- Less GPU memory at the start of each batch: 4K and VR videos stalled or ran out of GPU memory partway on 24 GB cards
- On Linux (not WSL), PyTorch hands unused GPU memory back on long runs ([GPU memory](https://github.com/treehog2/kukkiri/blob/main/docs/linux.md#gpu-memory))

## 0.12.2

### Fixes

- kiyo-ltx: no faint bright rim or soft band around the restored areas ([#8](https://github.com/treehog2/kukkiri/issues/8), thanks to @sh202603 for the measurements and the fix)
- kiyo-ltx on 8-12 GB GPUs uses about 2 GB less GPU memory near the end of a restore, which ran out on some cards ([#7](https://github.com/treehog2/kukkiri/issues/7))

## 0.12.1

### Fixes

- Black restored areas on GTX 16-series and Quadro T-series GPUs (T400 to T2000): kiyo now runs in full precision on them (slower)
- kiyo-v4 on 6 GB GPUs no longer runs out of GPU memory

## 0.12.0

### Fixes

- New detector for restoration: finds more faint or partial mosaics
- The time left is closer to the real time on long videos and in kiyo-ltx's passes on smaller GPUs
- Less GPU memory in the detection step, which filled 8 GB cards

### Improvements

- Log files: the RAM line works on Windows, no folder paths in the settings, no repeated progress lines, and no warning about the detector "not optimized for inference"
- The Windows guide and the download sizes are up to date

## 0.11.0

### Fixes

- kiyo-ltx on 8-15 GB GPUs no longer runs out of memory on long videos ([#3](https://github.com/treehog2/kukkiri/issues/3), thanks to @sh202603 for finding the cause)
- Long videos no longer slow down or stall on 16 GB GPUs: kiyo-ltx uses less GPU memory, and memory no longer builds up from one part to the next
- Model downloads continue where they stopped after a dropped connection, instead of starting over ([#5](https://github.com/treehog2/kukkiri/issues/5))
- kiyo-ltx on GPUs under 15 GB uses much less temporary disk space, and checks there is enough before starting

### Improvements

- Every run saves a log file in `%LOCALAPPDATA%\kukkiri\logs` (Windows) or `~/.cache/kukkiri/logs`. It lists your GPU, RAM and versions, and hides your folder and video names. Please attach it when reporting a problem
- Error messages say what to try next
- The time left is estimated from the first restored frames, and "preparing" is shown until then
