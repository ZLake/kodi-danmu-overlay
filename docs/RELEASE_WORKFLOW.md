# Release workflow / 发布流程

Private candidate first. No GitHub publication or tag until the owner reviews the exact archive, real-device acceptance is complete, and publication is explicitly approved.

1. Use `main` for reviewed source. Changes go on short-lived branches, with focused commits and a pull request. Use the issue/PR templates for reproduction, environment, validation and known limitations.
2. Run offline tests and deterministic packaging locally; CI repeats checks across Python versions. Document device tests separately; CI does not simulate hardware decoding or real Kodi GUI.
3. Bump the semantic version in `addon.xml`, update the bilingual release notes and changelog, and verify privacy and license notices. Confirm the maintainer name and public repository identity with the owner.
4. Build with `python scripts/build_release.py` and verify `dist/SHA256SUMS`. Install precisely that candidate on the test device; keep the previous installer and original skin backup. Do not silently replace an artifact for an existing version.
5. After approval, merge the reviewed commit; require successful checks. Create an annotated version tag matching the manifest and publish GitHub Release notes, installable ZIP and hashes. Source must correspond to that commit. Label unverified compatibility and preview status.
6. Triage issues, request sanitized reproduction evidence, and fix regressions with new commits/versioned releases. Add a regression test for the defect. Do not force-push protected history or merge unreviewed contributions.

发布前先完成私有候选版、独立代码评审、实机验收，再由项目所有者确认公开。主分支保留审核后的代码，功能或修复通过独立分支和 PR；语义化版本、双语变更记录、CI、可复现 ZIP、SHA256、对应源码的版本标签缺一不可。已发布版本不原地替换；有修复则提交新版本。没有绝对证明兼容的环境，必须标为待验证。
