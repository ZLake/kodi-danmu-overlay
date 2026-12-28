# Installation and maintenance

[中文](INSTALL.zh-CN.md) · [Deployment](DEPLOY.md)

1. Obtain an authorized, dandanplay-compatible API service. The addon provides no media source.
2. Install the versioned addon ZIP from Kodi's add-on manager. In My add-ons → Services → Danmu Overlay → Settings, enter the service base URL, test the connection while idle, then enable the service. No endpoint is configured by default.
3. Play a movie or episode with recognized Kodi metadata. If no comments appear, check the localized service status from the settings; no match, empty result, filtered comments and API errors are distinct. Delayed metadata is rechecked at a bounded rate. Opening, AV-start and end events invalidate the previous overlay before Kodi queries. A confirmed continuous provisional plugin-to-stream handoff can re-use a stable ID, but title-only changes and temporary non-playing results do not establish a new item. Persistent plugin URLs require advancing playback time; local identity is checked periodically. Uncertain paths, contradictory IDs, or repeated stale metadata remain fail-closed until a confirmed identity or genuinely confirmed idle boundary. If the exact same item is replayed immediately and cannot be distinguished from stale metadata, toggle the overlay off and on from the quick menu to reinitialize without changing playback.
4. The addon does not use the subtitle track. Adjust display settings from the addon or quick menu.

## Optional player controls

A skin or remote shortcut can open the cross-skin quick menu:
```
RunScript(special://home/addons/service.danmu.overlay/quick_menu.py)
```
For the reviewed Arctic Zephyr Reloaded OSD1/OSD2 text layouts, stop playback and use the settings' Maintenance → Install OSD entry. Reload skin while idle after successful verification. The adapter adds a button to the right of Subtitles, with an exact original-file backup. The Side OSD and other native skin integrations are not supported.

Before upgrading, removing or downgrading the addon or changing skins, stop video and use Restore OSD entry, then Reload skin. The manifest stores the exact original and patched SHA-256, target and revision; if the active XML no longer matches the recorded patched bytes or verified legacy output, restoration is refused. Known earlier preview patches are supported only through exact reconstruction against their original backup. Ensure remaining skin files are compatible with the restored original version. Do not overwrite manual skin changes. The independent core still works without the optional adapter on compatible skins. Never share the private Kodi profile, endpoint, credentials or unredacted logs.
