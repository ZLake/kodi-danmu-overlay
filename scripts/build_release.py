"""Build deterministic, allowlisted preview artifacts; never publish anything."""
import argparse
import hashlib
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

ROOT=Path(__file__).resolve().parents[1]
ADDON="service.danmu.overlay"
TOP=(".gitignore","README.md","README.zh-CN.md","CHANGELOG.md","CONTRIBUTING.md",
     "CONTRIBUTING.zh-CN.md","THIRD_PARTY_NOTICES.md","RELEASE_CHECKLIST.md",
     "FORMAT_COMPATIBILITY_AUDIT.md","LICENSE")
RUNTIME=("addon.xml","LICENSE","service.py","demo.py","install_osd.py","quick_menu.py","status_tools.py",
         "resources/settings.xml","resources/skins/Default/1080i/DanmuQuickMenu.xml",
         "resources/skins/Default/media/solid.png",
         "resources/language/resource.language.en_gb/strings.po",
         "resources/language/resource.language.zh_cn/strings.po")
LIBS=("__init__","cache","cancellation","client","controller","driver","matching","pipeline",
      "renderer","resolver","schedule","service_support","skin_fonts","skin_patch","skin_patch_legacy","worker")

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
    source.update(("scripts/build_release.py","examples/logvar/compose.yaml",
                   "examples/logvar/.env.example",".github/PULL_REQUEST_TEMPLATE.md"))
    out=args.out
    out.mkdir(parents=True,exist_ok=True)
    outputs=[(out/f"{ADDON}-{version}.zip",addon),(out/f"kodi-danmu-overlay-{version}-source.zip",source)]
    for path,files in outputs:
        write_zip(path,files)
    with zipfile.ZipFile(outputs[0][0]) as a,zipfile.ZipFile(outputs[1][0]) as b:
        assert all(a.read(n)==b.read(n) for n in a.namelist())
    checks=[]
    for path,_ in outputs:
        checks.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.name)
    (out/"SHA256SUMS").write_text("\n".join(checks)+"\n",encoding="utf-8")
    print("\n".join(checks))

if __name__=="__main__":
    main()
