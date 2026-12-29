# Danmu Overlay for Kodi (preview)

Optional monochrome emoji font: [installation, license and compatibility notes](docs/EMOJI_FONT.md) (optional; tested glyph rendering on one Android TV, broader compatibility unverified).

An independent native Kodi danmaku overlay for a user-configured, dandanplay-compatible Danmu API. It does not set, replace, or disable the video subtitle track, alter audio/video playback, or obtain media. See [中文说明](README.zh-CN.md).

**v0.2.8 Preview adds an optional monochrome emoji font and platform-tag compatibility; the core v0.2.7 playback-control fix remains. Independent review and targeted Android TV regression of the reviewed candidate passed; both three-tag cases rendered correctly with native subtitles and 4K/Atmos playback. Candidate CI passed on Python 3.8, 3.10, 3.12 and 3.13. The hardened first-install write path is covered by automated tests but has not been repeated on physical hardware; broader device/skin compatibility remains unverified.**

## Features
- Native Kodi GUI animation, bounded label pool and precomputed collision/density scheduling. No Python video-frame drawing or native binary dependencies.
- Asynchronous bounded API requests, cancellation on media changes, local bounded cache; strict episode/season matching.
- Adjustable font size, opacity, coverage, density, crossing time, time offset.
- Actual pause freezes the current overlay; opening or closing playback-control OSD or the Danmu quick menu while video plays leaves comments moving. Seeking invalidates the old overlay.
- Optional OSD skin adapter. Core service does not require a particular NAS, Jellyfin, Android, or skin. Metadata is read from Kodi JSON-RPC for recognized movie/episode items.

## Requirements and compatibility
Python 3 Kodi addon API (`xbmc.python >= 3.0.0`); a user-operated or authorized compatible Danmu API that supports `/api/v2/match`, `/api/v2/search/episodes`, `/api/v2/comment/{episodeId}`. Use trusted, authorized services and media. Preview tested on a limited Kodi configuration; broad platform and version compatibility is not yet established. The reason for releasing the source is to enable users with different Kodi versions, devices, skins and API deployments to validate and improve compatibility together. A common [report template](CONTRIBUTING.md) covers environment and reproducible metrics. A skin must provide usable font aliases and allow native overlay controls. Fonts are selected from the active skin when available; fallback uses a common alias. Missing glyphs depend on installed skin fonts.

## Install and configure
If you do not have a compatible API service, see the [LogVar Docker deployment example](docs/DEPLOY.md). Download the installable ZIP from [GitHub Releases](https://github.com/ZLake/kodi-danmu-overlay/releases), then install it from Kodi's add-on manager. Open the add-on settings, provide the API base URL (including the deployment-specific path token if needed), then enable the service. It is disabled by default and includes no configured service or credentials.
- Example only: `http://192.0.2.10:9321/example-token` (reserved documentation address; not a live host).
- Numeric IPv4 and IPv6 addresses are accepted by default; DNS hostnames are advanced opt-in, because OS DNS resolution may not honor socket cancellation. Use HTTPS when crossing untrusted networks; TLS certificates are verified. Redirects and URL userinfo/query credentials are rejected.
- Only the media title/basename/season/episode information required for matching is sent to the configured API. No full playback URL, token from media URLs, telemetry, or account configuration is exported. The API base URL is stored by Kodi in the private add-on profile; do not publish this profile or logs. As with other local Kodi settings, a path token is not encrypted by the add-on.

## Playback controls
Settings remain accessible in Kodi's ordinary add-on settings on any supported skin. For skins with custom shortcut/keymap support, a local Kodi built-in can open the quick menu during fullscreen video:
```
RunScript(special://home/addons/service.danmu.overlay/quick_menu.py)
```
The optional Arctic Zephyr Reloaded text OSD adapter puts a localized button immediately right of Subtitles in the left control group. It is not installed automatically and must be applied while video is stopped:
```
RunScript(special://home/addons/service.danmu.overlay/install_osd.py)
```
Only reviewed OSD1/OSD2 layouts are accepted. The script validates actual source anchors, makes a content-addressed local backup, preserves unrelated controls, and refuses incompatible layouts. The settings also expose localized current status, an idle-only API connection check, and install/restore/reload actions. Reload the skin after verified installation. To restore the exact original skin file, stop playback, run the same script with argument `restore`, then reload. The rollback manifest records both original and patched file hashes, patch revision and target. Restore before upgrading, removing the addon, changing skin, or downgrading; ensure the original XML and remaining skin files are from the same compatible version. Skin updates may replace the patch; do not force it onto unfamiliar versions. Side/icon OSD, Estuary native button integration and other skins require separate adapters; do not assume they already work.

Full [installation](docs/INSTALL.md) and [compatibility/performance](docs/COMPATIBILITY.md) notes are available.

## Real-device validation

The v0.2.5 real-device run used a real 4K Dolby Vision / 23.976 fps film using Jellyfin HTTP Direct Play and a populated LogVar timeline was tested overlay off/on/off. At the three sample points, bitrate was 86.88 / 84.83 / 91.16 Mb/s; cumulative dropped/skipped frames were 0/0 in all three, video queue sampled at 97–99%, Chinese subtitles and English Atmos track remained selected. A/V correction count stayed at one. These are short, sequential observations on one device, not a universal performance guarantee. The v0.2.5 native OSD adapter was verified with Arctic Zephyr Reloaded 3.0.3 and exact restore/reapply. v0.2.6 repeated the episode change, same-item replay after confirmed idle, pause/seek, native OSD and manifest restore/reapply on that device. A further 4K Dolby Vision off/on/off run (8/12/8 one-second samples, actual 1,830-comment schedule) recorded 0 dropped/skipped frames at all three checkpoints, with video queue minimum 97%/98%/97%, original Atmos audio and Chinese subtitles. Snapshot rates: 80.56/89.43/70.54 Mb/s. These are short, sequential observations, not long-run performance claims. See [test environment and limitations](docs/COMPATIBILITY.md).

## Development/test
```sh
python3 -m unittest discover -s tests -v
python3 tests/benchmark.py
```
Host tests use synthetic comments and mock GUI/network helpers. They validate correctness and bounded work, not decoder FPS or rendering performance on every device. The optional reference-skin test is skipped if the separately obtained upstream fixture is absent. Do not bundle third-party skin or Kodi source in release archives. Build local candidate artifacts with `python scripts/build_release.py`; see the [release workflow](docs/RELEASE_WORKFLOW.md).

## Acknowledgments

- [kodi.Plugin.danmuapi](https://github.com/myzhongqiang/kodi.Plugin.danmuapi) (Miller): adapted filename matching and protocol integration; original MIT notice retained.
- [LogVar / danmu_api](https://github.com/huangxd-/danmu_api): real backend tested and official deployment/API documentation.
- [Kodi](https://github.com/xbmc/xbmc): native GUI APIs and implementation review.
- [Arctic Zephyr Reloaded](https://github.com/beatmasterRS/skin.arctic.zephyr.mod): actual XML layout used by the optional OSD adapter.
- [CommentCoreLibrary](https://github.com/jabbany/CommentCoreLibrary): actual compatibility test fixtures and format documentation; fixtures are not redistributed.

## License and upstream
MIT license as recorded in the add-on; retained upstream notice and references are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Maintained by [ZLake](https://github.com/ZLake). The original upstream copyright notice is retained.
