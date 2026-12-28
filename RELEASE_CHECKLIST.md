# Private-preview to public-release checklist

The current build is **unreleased**. No public repository, tag or release has been created. Keep the tested addon version unchanged until real-device acceptance; review changes afterward.

## Completed locally
- Source archive allowlisted; no private configuration, address, token, hardware identifier, cache, log, screenshot, upstream skin sources, or backup bundled.
- Original adapted MIT notice retained; third-party attributions and project ownership review documented.
- English and Chinese README; install/disable/restore procedures.
- See the final candidate validation report for exact test counts and Python versions. Actual GitHub CI is pending.
- Synthetic 40,000-comment benchmark maintains zero unexpected runtime pool/driver drops; bounded planner intentionally filters overloaded lanes. Performance numbers describe the simulated Python layer, not decoded video or GPU.
- Mocked actual skin maintenance script checks apply, byte-exact backup, idempotent apply, safe refusal while video is playing or unsupported skin, exact restore and refusal to overwrite external edits/corrupt backup.
- Mocked actual quick-menu script checks remote adjustments, persistence and sanitized notifications.

## Hardware acceptance and remaining release blockers
1. [x] Confirmed target addon and skin versions; previous installer and original skin backup retained.
2. [x] Installed 0.2.5, verified original settings unchanged.
3. [x] Core verified in limited real-device sequence with unchanged skin before adapter: actual episode matching, subtitles and original audio; fullscreen, pause, resume, seeks and episode change. Compare high-bitrate direct play with overlay disabled/enabled/disabled; measure Kodi dropped/skipped frames, video queue, subtitle and HDR behavior; final long-run CPU measurement remains unverified.
4. [x] OSD1 text layout and quick menu independently verified; OSD2 and other skin/device combinations unverified: known active text layout, place button immediately right of subtitle, native labels/focus/directions, menu close and no playback disruption, opacity adjustment, toggle persistence (other settings exercised offline), paused/frozen preview and resync.
5. [x] Verified byte-identical skin restore and reapplied the desired adapter. Capture anonymized results; do not retain user video frames, settings, identifiers or logs in release.
6. [x] Installed exact v0.2.6 and repeated episode startup/switch, actual idle replay, pause/resume/seek, HDR actual-comment off/on/off, native OSD1 remote controls, settings, and manifest exact restore/reapply. [ ] Confirm user agrees to release. Additional Kodi versions/OSes and skins remain unverified; run public GitHub CI after repository creation and inspect output.
7. [ ] Confirm public project name, maintainer identity, license/copyright attribution, visibility, and user approval of exact source. Publish only on explicit user instruction.
8. [ ] Ask whether to clean temporary work after acceptance; retain approved code, stable installer and necessary rollback backup.
