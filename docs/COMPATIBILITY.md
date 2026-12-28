# Compatibility and performance

The unreleased v0.2.7 candidate was tested on the same Android TV configuration: playback OSD and the Danmu quick menu both remained visible with moving comments and advancing playback time. With the quick menu open, actual pause froze 12 visible comments; two upper-third screen captures were pixel-identical. Resuming restored motion without dismissing the menu, and closing it caused no additional freeze. The original add-on settings, skin patch and test episode viewing record were restored/verified. This is a targeted short real-device test, not a new HDR or cross-platform benchmark.

[中文完整测试报告](BENCHMARKS.zh-CN.md) · [格式兼容性](COMPATIBILITY.zh-CN.md)

v0.2.6 is a public preview; offline CI has passed on Python 3.8, 3.10, 3.12 and 3.13, and limited hardware acceptance has passed. Earlier core v0.1.3, v0.2.5 and current v0.2.6 were tested on Sony BRAVIA 9 / XR90 Android TV with 32-bit ARM KodiNerds Maven Kodi 22 RC2, Arctic Zephyr Reloaded, Jellyfin HTTP Direct Play, and a user-hosted LogVar API on a UGREEN DXP4800 Plus. NAS hardware: Pentium Gold 8505, single 8 TB CMR HDD, Btrfs; actual RAM/firmware/API and container versions still need verification. TV linked by 5 GHz Wi-Fi. Verified configuration: Android 14 ARMv7, Kodi 22 RC2 revision 20261226-2e4c284b6f-dirty, Arctic Zephyr Reloaded 3.0.3, Jellyfin 12.4.0, Jellyfin for Kodi 2.2.0+py3. No broad platform compatibility is claimed.

An older v0.0.2 native-rendering probe had zero sampled dropped/skipped frames or buffering during a short 48-second A/B/A Dolby Vision test (3840×2160, 23.976 fps, peak instantaneous bitrate 104.4 Mbps). It is not a v0.2.5 result or proof of long-term stability. Host benchmarks use mocked GUI controls and synthetic data, not real decoding or GPU. The planner intentionally limits density and skips overload.

A v0.2.5 actual-comment 4K Dolby Vision test (1,830 scheduled comments; 10/15/10 one-second samples plus capture overhead) recorded 0 dropped and 0 skipped frames at all three off/on/off checkpoints; video queue minimum 97%; Chinese subtitle enabled and original audio retained. Short sequential samples, no controlled long-run CPU measurements. The original skin was restored byte for byte, and the adapter was reapplied.

v0.2.6 real-device retest (1,830 scheduled comments, cached, 8/12/8 planned one-second samples) also recorded 0 accumulated dropped/skipped frames at all three off/on/off checkpoints. Video queue minima were 97%, 98%, 97%; snapshot video rates 80.56, 89.43, 70.54 Mb/s; original Atmos audio, Chinese subtitles, and Dolby Vision hardware decoding. Native OSD1 and hash-manifest exact restore/reapply verified; OSD2 and other devices remain unverified.

Currently supports ordinary scrolling and top fixed comments; bottom fixed is off by default to protect subtitles. API color is parsed but displayed in white; user-wide size and font apply. Reverse, advanced positioning and individual special styles are not implemented. No code/BAS comments are executed. Unicode coverage depends on installed fonts.

Community testing should report actual Kodi/addon/API/skin versions, platform and hardware, encoded media specifications, direct play/transcode, cold/cache loading, dropped/skipped frames, buffering and CPU using the same authorized video with overlay off/on/off. See [contributing](../CONTRIBUTING.md).
