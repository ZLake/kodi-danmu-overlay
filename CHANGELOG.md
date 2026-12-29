# Changelog

## 0.2.8 — 2026-12-29 · preview
- Optional separately packaged OFL monochrome emoji font: explicit verified Arctic Zephyr maintenance, exact restoration, default skin font profile unchanged.
- Conservative dedicated-font symbol width budgeting at schedule time; no extra per-frame rendering. Optional 33 observed platform text labels map to semantic Unicode equivalents before width calculation; unknown labels are preserved. The one-film sample covered 293/311 bracket tokens, not a universal coverage claim.
- Presentation-only BMP aliases for 1,437 supplementary emoji/symbols; default fonts, original text/cache and native subtitles remain untouched. Sony BRAVIA 9 / Kodi Maven 22 RC2: both originally missing emoji cases confirmed visually during 4K HEVC and Atmos playback; both three-tag samples also render correctly as equivalent Unicode glyphs, paused overlay screenshots match pixel-for-pixel, and the real device rollback manifest reconstructs the original font XML byte-for-byte. Host-only performance measurement is documented; candidate CI passed on four Python versions. The hardened first-install write path has automated coverage but was not repeated on physical hardware.
- Independent review: verify the pinned font hash at runtime per changed file identity, add two punctuation width bounds, require restart after font change, and improve safe backup publication/write-failure cleanup.
- 新增独立可选 OFL 单色表情字体，明确安装和逐字节回滚；默认皮肤字体不变。实机验证两条真实 emoji 弹幕成功，原字幕、4K 及 Atmos 保留；独立复审及最终候选版两组三连表情实机复测通过；四组 Python CI 通过；加固后首次写入路径有自动测试覆盖，未重新进行实机首次安装；其他环境待验证。

## 0.2.7 — 2026-12-28 · preview
- Fix: opening or dismissing the playback OSD or Danmu quick menu no longer freezes the overlay or holds the video clock. Only actual playback pause freezes active comments; existing seek and buffering handling is unchanged.
- Add continuous-service regression coverage for OSD and quick-menu transitions, actual pause/resume with and without a menu, and live playback-clock synchronization.
- Android TV targeted acceptance: 1,917 scheduled comments; OSD/quick-menu motion, actual pause (12 visible comments, pixel-identical upper third), resume and menu dismissal verified.
- 修复：播放控制栏和弹幕快捷菜单不再冻结弹幕；仅真实暂停才冻结，恢复即继续滚动，保留跳转和缓冲处理。新增服务主循环回归测试；同一 Android TV 实机专项验证通过。

## 0.2.6 — 2026-12-28 · first public preview
- Separate playback opening, AV-start and hard end callbacks; invalidate old jobs before reading Kodi metadata or paths. Preserve previous-item guard through temporary empty paths, path/read errors and single not-playing observations.
- Verify stable media identity (type, Kodi ID plus coherent series/season/episode or movie title/year), not mutable episode titles or file names. Require stable metadata, raw path and callback epoch before committing; low-rate local metadata polling detects silent same-URL changes.
- Allow confirmed same-item provisional plugin-to-stream handoffs, including blank gaps; require advancing playback clock for persistent plugin URLs. Ambiguous transitions remain fail-closed with an explicit off/on retry.
- Persist original and patched file hashes with patch revision and target in a bounded rollback manifest. Verify current and older preview patches byte-for-byte; refuse unknown, corrupted or concurrently edited files. Restore before upgrading or changing skin.
- Independent offline regression and real-device acceptance are distinct; 0.2.5 hardware results remain historical. GitHub CI passed on Python 3.8, 3.10, 3.12 and 3.13.

## 0.2.5 — unreleased preview
- Delay first overlay submission until the playback identity is stable for 1.5 seconds, and re-read metadata immediately before submission. This covers actual movie playback entering fullscreen before its final stream URL.

## 0.2.4 — unreleased preview
- Preserve the left OSD group width while distributing its three cells across four buttons; remove inherited oversized text padding so captions remain readable. Restore old preview skin patches before upgrading.

## 0.2.3 — unreleased preview
- Fix Kodi plugin-to-stream provisional URL resolution before the first fullscreen overlay begins; preserve prior committed playback guards until the new overlay actually begins.
- Regression test for the actual observed Kodi startup sequence.

## 0.2.2 — unreleased preview
- Invalidate stale playback generations immediately, including same-URL episode changes and delayed metadata.
- Reject remote paths, contradictory episode numbers and known movie-year conflicts; avoid ambiguous movie matches.
- Distinguish filtered, no-match, empty and API-error states; bounded retry on API failure, no empty renderer allocation.
- Add localized service diagnostics, idle-only connection test, skin restore and reload actions.
- Require verified rollback before reapplying an existing OSD patch; restore even after switching skin or layout.
- Enforce total HTTP response deadline even for trickling header bytes; reject oversized JSON object structures before decoding and distinguish business/protocol failure from valid empty responses.
- Add deterministic packaging and regression tests; physical acceptance still pending.

## 0.2.1 — unreleased preview
- Portable endpoint configuration (numeric IPv4/IPv6, optional DNS name); no embedded deployment configuration.
- Generic skin font selection with verified profile retained for Arctic Zephyr Reloaded.
- Localized Chinese/English playback quick menu and optional native OSD integration.
- Freeze overlay on explicit pause/playback OSD; realign to current video time on dismissal, preserving the native subtitle track.
- Source distribution includes synthetic offline tests, third-party notices and installation/restore documentation.
- Platform and real-device acceptance remain pending; no public release yet.
