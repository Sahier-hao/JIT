"""从当前提交构建测试站点包，或核对已有包中的文件摘要。"""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'deployment-manifest.json'
BACKEND = ('backend/jit_baseline', 'backend/pyproject.toml', 'backend/README.md',
           'backend/requirements.txt', 'backend/model-packages', 'backend/data/datasets')
CONFIG = {'Caddyfile': ROOT / 'scripts/staging/Caddyfile',
          'DEPLOYMENT.md': ROOT / 'docs/测试站点部署.md'}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT).decode('utf-8').strip()


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def add_file(archive, name, data):
    info = ZipInfo(name)
    info.compress_type = ZIP_DEFLATED
    archive.writestr(info, data)


def pack(target):
    git('diff', '--exit-code', 'HEAD', '--', 'frontend', *BACKEND)
    revision = git('rev-parse', 'HEAD')
    npm = shutil.which('npm.cmd') or shutil.which('npm')
    subprocess.run([npm, 'run', 'build'], cwd=ROOT / 'frontend', check=True)
    source = {name: ROOT / name for name in git('ls-files', '-z', '--', *BACKEND).split('\0') if name}
    source.update({path.relative_to(ROOT).as_posix(): path for path in (ROOT / 'frontend/dist').rglob('*')
                   if path.is_file()})
    if 'frontend/dist/index.html' not in source:
        raise ValueError('生产构建缺少入口文件')
    source.update(CONFIG)
    manifest = {'format': 'jit-staging-package-v1', 'sourceRevision': revision, 'files': {}}
    with ZipFile(target, 'x') as archive:
        for name, path in sorted(source.items()):
            data = path.read_bytes()
            manifest['files'][name] = hash_bytes(data)
            add_file(archive, name, data)
        add_file(archive, MANIFEST, (json.dumps(manifest, indent=2) + '\n').encode())
    return verify(target)


def verify(target):
    with ZipFile(target) as archive:
        manifest = json.loads(archive.read(MANIFEST))
        files = manifest['files']
        if (manifest['format'] != 'jit-staging-package-v1'
                or sorted(archive.namelist()) != sorted([MANIFEST, *files])):
            raise ValueError('站点包清单与文件列表不一致')
        for name, expected in files.items():
            if hash_bytes(archive.read(name)) != expected:
                raise ValueError(f'站点包文件摘要不符：{name}')
    return {'sourceRevision': manifest['sourceRevision'], 'files': len(files),
            'sha256': hash_bytes(target.read_bytes())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('pack', 'verify'))
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    target = args.archive.resolve()
    print(json.dumps(pack(target) if args.action == 'pack' else verify(target)))


if __name__ == '__main__':
    main()
