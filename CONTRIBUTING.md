# Contributing and compatibility reports

We have validated the early native rendering approach on one home-theater setup. Open sourcing this project is an invitation to test more Kodi versions, hardware, skins, and compatible API deployments. Reports, reproducible test cases, fixes, new skin adapters, translations, and documentation are welcome.

Use the compatibility issue template to report:
- Addon version/commit, OS, device/CPU architecture and RAM if known, exact Kodi build and skin.
- API project/version, deployment and cache status; media server/version, NAS CPU/RAM/storage, link type and measured speed if available.
- Media playback route, direct play or transcode, codec, resolution, frame rate, HDR/bitrate; comment count/types and overlay settings.
- Reproduction steps, expected and observed results, test duration. Compare the same clip with danmaku off/on/off and record dropped/skipped frames, buffering and CPU when available.
- Sanitized evidence only. Do not disclose credentials, tokens, IPs, private media paths or viewing history, device serial numbers, MAC addresses, unauthorized media frames or third-party comment text.

Run the offline tests and benchmarks when modifying the scheduler or parser:

```sh
python3 -m unittest discover -s tests -v
python3 tests/benchmark.py
python3 tests/benchmark_profiles.py
```

Test render changes through real Kodi playback and state what could not be verified. Maintain independent subtitle/audio/video playback and bounded resource use. See [中文贡献与反馈](CONTRIBUTING.zh-CN.md).
