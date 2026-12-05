"""将CAA源码复制到新的隔离构建目录，生成物不写回源码目录。"""
import argparse
import shutil
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,required=True)
    args=parser.parse_args()
    source=Path(__file__).resolve().parent
    target=args.workspace.resolve()
    if target==source or source.is_relative_to(target) or target.is_relative_to(source):
        raise ValueError('Build outside the plugin source directory')
    target.mkdir(parents=True,exist_ok=False)
    shutil.copytree(source/'AICADClient',target/'AICADClient')
    shutil.copytree(source.parents[1]/'src/ai_cad/cad_native/AICADNative',target/'AICADNative')
    shutil.copyfile(source/'CATIAV5Level.lvl',target/'CATIAV5Level.lvl')
    print(str(target))


if __name__=='__main__':main()
