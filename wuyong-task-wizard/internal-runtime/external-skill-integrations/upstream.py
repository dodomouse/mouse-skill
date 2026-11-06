#!/usr/bin/env python3
"""Installed Wizard entrypoint for the canonical read-only upstream checker."""
import argparse
from importlib.machinery import SourceFileLoader
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILLS_ROOT = HERE.parents[2]
SOURCE = HERE / '_source_core.py.source'
loader = SourceFileLoader('_wuyong_integrated_upstream_core', str(SOURCE))
spec = importlib.util.spec_from_loader(loader.name, loader)
core = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = core
loader.exec_module(core)


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('inventory', 'verify', 'check-upstream'))
    parser.add_argument('--source', action='append', default=[])
    parser.add_argument('--candidates', help='explicit offline candidate evidence, not update permission')
    args = parser.parse_args(argv)
    try:
        catalog = core.load_catalog(HERE / 'current-source-lock.json')
        if args.source:
            known = {source['id'] for source in catalog['sources']}
            if set(args.source) - known:
                raise core.IntegrationError('unknown current source')
            catalog = {**catalog, 'sources': [source for source in catalog['sources'] if source['id'] in args.source]}
        if args.action == 'inventory':
            result = {'status': 'pass', **catalog}
        elif args.action == 'verify':
            result = core.verify(catalog, root=SKILLS_ROOT)
        else:
            candidates = json.loads(Path(args.candidates).read_text(encoding='utf-8')) if args.candidates else None
            result = core.check_updates(catalog, candidates=candidates)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['status'] == 'pass' else 1
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'blocked', 'error': str(error), 'active_lock_modified': False}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
