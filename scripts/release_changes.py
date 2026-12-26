"""Prepare the files the next release's list of changes is checked against.

``baseline VERSION`` records the module SDK and API names of the checkout, right
after publishing it. ``texts VERSION OLD.zip NEW.zip`` lists in the changes file
of VERSION the interface texts the newer Translator package adds.
"""
import argparse
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gravewright.administration import release_changes

CONTRACTS = ROOT / 'gravewright/modules/contracts'


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def baseline(version, contract=CONTRACTS / 'frontend.json'):
    source = json.loads(Path(contract).read_text(encoding='utf-8'))
    return {'version': version, 'sdk': source['version'], 'api': sorted(release_changes.api_names(source))}


def package_texts(path):
    """Every source text translated by a language package."""
    with zipfile.ZipFile(path) as archive:
        catalogs = json.loads(archive.read('manifest.json'))['locales']
        names = catalogs.values() if isinstance(catalogs, dict) else catalogs
        texts = set()
        for name in names:
            value = json.loads(archive.read(name if isinstance(name, str) else name['path']))
            texts.update(value.get('messages', value))
        return texts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('baseline')
    command.add_argument('version')
    command.add_argument('--contract', type=Path, default=CONTRACTS / 'frontend.json')
    command = commands.add_parser('texts')
    command.add_argument('version')
    command.add_argument('old', type=Path)
    command.add_argument('new', type=Path)
    args = parser.parse_args()
    if args.command == 'baseline':
        write(CONTRACTS / 'released.json', baseline(args.version, args.contract))
        return
    path = ROOT / f'docs/releases/{args.version}.changes.json'
    value = json.loads(path.read_text(encoding='utf-8'))
    value['texts'] = sorted(package_texts(args.new) - package_texts(args.old))
    release_changes.parse(json.dumps(value).encode(), args.version)
    write(path, value)
    print(f"{len(value['texts'])} texts, {path.stat().st_size} bytes")


if __name__ == '__main__':
    main()
