"""Build deterministic, allowlisted preview artifacts; never publish anything."""
import argparse
import hashlib
from pathlib import Path
import re
import runpy
import xml.etree.ElementTree as ET
import zipfile

ROOT=Path(__file__).resolve().parents[1]
ADDON="service.danmu.overlay"
TOP=(".gitignore","README.md","README.zh-CN.md","CHANGELOG.md","CONTRIBUTING.md",
     "CONTRIBUTING.zh-CN.md","THIRD_PARTY_NOTICES.md","RELEASE_CHECKLIST.md",
     "FORMAT_COMPATIBILITY_AUDIT.md","LICENSE")
RUNTIME=("addon.xml","LICENSE","service.py","demo.py","install_osd.py","quick_menu.py","status_tools.py","install_emoji_font.py",
         "resources/settings.xml","resources/skins/Default/1080i/DanmuQuickMenu.xml",
         "resources/skins/Default/media/solid.png",
         "resources/language/resource.language.en_gb/strings.po",
         "resources/language/resource.language.zh_cn/strings.po")
LIBS=("__init__","cache","cancellation","client","controller","driver","matching","pipeline",
      "renderer","resolver","schedule","service_support","skin_fonts","skin_patch","skin_patch_legacy","worker","font_maintenance","emoji_bmp","emote_tags")

def write_zip(path, files):
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for name in sorted(files):
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            info.compress_type=zipfile.ZIP_DEFLATED
            source=ROOT/name
            if not source.is_file() or source.is_symlink() or ROOT not in source.resolve().parents:
                raise ValueError("missing or unsafe input: "+name)
            archive.writestr(info,source.read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"dist")
    parser.add_argument("--emoji-font",type=Path,help="optional independently built, hash-verified OFL font")
    args=parser.parse_args()
    version=ET.parse(ROOT/ADDON/"addon.xml").getroot().get("version")
    if not version or not re.fullmatch(r"\d+\.\d+\.\d+",version):
        raise ValueError("invalid version")
    addon={ADDON+"/"+name for name in RUNTIME}
    addon.update(ADDON+"/resources/lib/"+name+".py" for name in LIBS)
    source=set(addon)|set(TOP)
    source.update(str(p.relative_to(ROOT)) for pattern in ("docs/*.md","tests/test_*.py","tests/benchmark*.py",
                 "tests/fixtures/skin_*.xml",".github/workflows/*.yml",".github/ISSUE_TEMPLATE/*.yml")
                  for p in ROOT.glob(pattern))
    source.update(("scripts/build_release.py","scripts/build_emoji_font.py","docs/font-licenses/OFL-NotoCJK.txt","docs/font-licenses/OFL-NotoEmoji.txt","examples/logvar/compose.yaml",
                   "examples/logvar/.env.example",".github/PULL_REQUEST_TEMPLATE.md"))
    out=args.out
    out.mkdir(parents=True,exist_ok=True)
    outputs=[(out/f"{ADDON}-{version}.zip",addon),(out/f"kodi-danmu-overlay-{version}-source.zip",source)]
    for path,files in outputs:
        write_zip(path,files)
    with zipfile.ZipFile(outputs[0][0]) as a,zipfile.ZipFile(outputs[1][0]) as b:
        assert all(a.read(n)==b.read(n) for n in a.namelist())
    if args.emoji_font:
        expected=runpy.run_path(str(ROOT/ADDON/"resources/lib/skin_fonts.py"))["EMOJI_SHA256"]
        font=args.emoji_font
        if font.is_symlink() or not font.is_file() or font.stat().st_size>32*1024*1024:
            raise ValueError("unsafe optional font")
        raw=font.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError("optional font SHA-256 mismatch")
        pack=out/"danmu-overlay-emoji-font.zip"
        files={"DanmuOverlayEmojiBMP.ttf":raw,"README.md":(ROOT/"docs/EMOJI_FONT.md").read_bytes(),
               "OFL-NotoCJK.txt":(ROOT/"docs/font-licenses/OFL-NotoCJK.txt").read_bytes(),
               "OFL-NotoEmoji.txt":(ROOT/"docs/font-licenses/OFL-NotoEmoji.txt").read_bytes()}
        with zipfile.ZipFile(pack,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
            for name,data in sorted(files.items()):
                info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.create_system=3;info.external_attr=0o100644<<16;info.compress_type=zipfile.ZIP_DEFLATED
                archive.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        outputs.append((pack,set(files)))
    checks=[]
    for path,_ in outputs:
        checks.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.name)
    (out/"SHA256SUMS").write_text("\n".join(checks)+"\n",encoding="utf-8")
    print("\n".join(checks))

if __name__=="__main__":
    main()
