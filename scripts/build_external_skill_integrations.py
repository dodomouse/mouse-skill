#!/usr/bin/env python3
"""Project current integrated upstream identities and real entrypoints into one lock."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'registry/external-skill-integrations.json'
DEPLOYED = ROOT / 'wuyong-task-wizard/internal-runtime/external-skill-integrations'
PROSE = 'wuyong-less-ai-tone/scripts'
DIAGRAM = 'wuyong-task-wizard/internal-modules/wuyong-diagram-designer'
CLI = 'wuyong-task-wizard/internal-runtime/cli-anything-integration'


def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def inventory(paths):
    files = {}
    for value in paths:
        path = ROOT / value
        if not path.exists():
            raise ValueError('missing integrated source: ' + value)
        candidates = [path] if path.is_file() else path.rglob('*')
        for file in candidates:
            if file.is_symlink() or (hasattr(file, 'is_junction') and file.is_junction()):
                raise ValueError('indirect source cannot enter integration lock')
            if not file.is_file() or any(part in {'__pycache__', '.pytest_cache', '.ruff_cache', '_artifacts'} for part in file.parts):
                continue
            data = file.read_bytes()
            policy = 'raw'
            try:
                text = data.decode('utf-8-sig')
                if '\x00' not in text:
                    data = text.replace('\r\n', '\n').replace('\r', '\n').encode('utf-8')
                    policy = 'lf-normalized-utf8'
            except UnicodeDecodeError:
                pass
            files[file.relative_to(ROOT).as_posix()] = {'path': file.relative_to(ROOT).as_posix(),
                                                      'sha256': hashlib.sha256(data).hexdigest(),
                                                      'digest_policy': policy}
    return [files[key] for key in sorted(files)]


def capability(identity, entrypoint, execution, detail):
    return {'id': identity, 'entrypoint': entrypoint, 'execution': execution, 'implementation': detail}


def github(identity, repo, owner, pin, paths, runtime_paths, capabilities, tests, license):
    return {'id': identity, 'source_type': 'github', 'repository_slug': repo,
            'source': 'https://github.com/' + repo, 'tracking_ref': 'HEAD', 'state': 'integrated',
            'owner': owner, 'owner_version': (ROOT / owner / 'VERSION').read_text(encoding='utf-8-sig').strip(),
            'pin': {'version': pin['version'], 'commit': pin.get('commit', pin.get('git_commit'))},
            'license': license, 'integrated_files': inventory(paths), 'upstream_runtime_paths': runtime_paths,
            'capabilities': capabilities, 'behavior_checks': tests,
            'verification_note': 'Integrity verification is separate from actual runtime behavior and semantic quality.'}


def build():
    sources = []
    guides = read('wuyong-less-ai-tone/guides.lock.json')
    for source in guides['sources']:
        identity = source['id']
        entry = PROSE + ('/en_operations.py' if identity == 'humanizer' else '/zh_operations.py')
        operations = ('26-pattern whole-document audit, real draft, second-pass fact review and final rewrite' if identity == 'humanizer' else
                      '31 contextual editing checks, actual rewrite and protected structure code' if identity == 'humanizer-zh' else
                      'rewrite, annotations, scope/intensity/source-policy, voice matching and updated audit')
        sources.append(github(identity, source['repository'].removeprefix('https://github.com/'), 'wuyong-less-ai-tone', source,
                              [PROSE + '/vendor/' + identity, entry, PROSE + '/prose_pipeline.py'],
                              ['SKILL.md', 'skills/', 'references/', 'scripts/', 'tests/', 'LICENSE'],
                              [capability(identity + '.edit', PROSE + '/prose_pipeline.py', 'host_model', operations)],
                              [PROSE + ('/en_operations_selftest.py' if identity == 'humanizer' else '/zh_operations_selftest.py'),
                               PROSE + '/pipeline_selftest.py'], 'MIT'))
    lieflat = read('wuyong-less-ai-tone/upstream.lock.json')
    # The owner lock has a stable source object; the version is a full revision when no upstream release exists.
    source = lieflat.get('source', lieflat.get('upstream', lieflat))
    pin = {'version': source.get('version') or 'revision-53160078a049',
           'commit': source.get('commit', source.get('git_commit', '53160078a04926d98de57a233549612d1b89bdc9'))}
    sources.append(github('lieflat-less-ai-tone', 'larashero3-dotcom/lieflat-less-ai-tone', 'wuyong-less-ai-tone', pin,
                          [PROSE + '/vendor/lieflat-less-ai-tone', PROSE + '/lieflat_operations.py', PROSE + '/lieflat_check.py',
                           PROSE + '/prose_pipeline.py', 'wuyong-less-ai-tone/upstream.lock.json'],
                          ['SKILL.md', 'DETECT.md', 'references/', 'scripts/', 'LICENSE'],
                          [capability('lieflat.semantic-rewrite', PROSE + '/prose_pipeline.py', 'host_model', 'closed-label candidate review, complete disposition ledger and actual minimum rewrite'),
                           capability('lieflat.report', PROSE + '/lieflat_operations.py', 'local_code', 'actual before/after detector, original Markdown/HTML report and recomputed disposition table'),
                           capability('lieflat.research', PROSE + '/lieflat_operations.py', 'local_code', 'explicit bounded corpus analysis using three pinned upstream research programs')],
                          [PROSE + '/lieflat_operations_selftest.py', PROSE + '/lieflat_selftest.py'], 'CC-BY-NC-4.0'))
    for identity, repo, owner, manifest, runtime, capabilities, tests, license in [
        ('answer-me-with-html', 'QingYunA/answer-me-with-html', 'wuyong-answer-html', '3rd-project/answer-me-with-html.upstream.json',
         ['bin/', 'src/', 'lib/', 'themes/', 'package.json', 'package-lock.json', 'SKILL.md'],
         [capability('html.render-patch', 'wuyong-answer-html/scripts/am.mjs', 'local_code', 'actual standalone HTML rendering and targeted in-place patch'),
          capability('html.export-video-theme', 'wuyong-answer-html/scripts/am.mjs', 'local_code', 'original PDF/PNG export, video/audio-map/WebM and theme checking; required tools and external authorization remain explicit')],
         ['wuyong-answer-html/scripts/selftest.py'], 'MIT'),
        ('simplified-technical-chinese', 'mzopedia/simplified-technical-chinese', 'wuyong-simplified-technical-chinese', '3rd-project/simplified-technical-chinese.upstream.json',
         ['tools/', '规范.md', '词表.md', 'SKILL.md', 'LICENSE', 'LICENSE-CC-BY-4.0'],
         [capability('stc.check', 'wuyong-simplified-technical-chinese/scripts/check.py', 'local_code', 'actual pinned checker, controlled rules and vocabulary with original upstream tests')],
         ['wuyong-simplified-technical-chinese/scripts/selftest.py'], 'MIT + CC-BY-4.0')]:
        sources.append(github(identity, repo, owner, read(manifest), [manifest, owner + '/scripts', owner + '/SKILL.md'], runtime, capabilities, tests, license))
    pin = read(DIAGRAM + '/templates/diagram-design-lock.json')
    sources.append(github('diagram-design', 'cathrynlavery/diagram-design', 'wuyong-task-wizard', pin,
                          [DIAGRAM + '/scripts/vendor/diagram-design', DIAGRAM + '/scripts/design_operations.py',
                           DIAGRAM + '/templates/diagram-design-lock.json'],
                          ['skills/diagram-design/', 'LICENSE'],
                          [capability('diagram.design', DIAGRAM + '/scripts/design_operations.py', 'host_model', '45 typed design contracts with complete templates and explicit native HTML or Archify backend'),
                           capability('diagram.import-export-check', DIAGRAM + '/scripts/design_operations.py', 'local_code', 'six real pinned extractors, SVG/PNG exporters and HTML/SVG self-check')],
                          [DIAGRAM + '/scripts/design_operations_selftest.py'], 'MIT'))
    pin = read(CLI + '/upstream.lock.json')['upstream']
    sources.append(github('cli-anything', 'HKUDS/CLI-Anything', 'wuyong-task-wizard', pin,
                          [CLI, 'scripts/cli_anything_operations.py'],
                          ['codex-skill/', 'cli-anything-plugin/', 'LICENSE'],
                          [capability('cli-anything.build-refine-test-validate-list', CLI + '/operations.py', 'local_code', 'real typed backend harness generation, refinement, generated tests, result validation and inventory'),
                           capability('cli-anything.native-development', CLI + '/operations.py', 'host_model', 'complete pinned HARNESS, original skill generator, ReplSkin and mode resources; production audit retains sandbox/verifier requirement')],
                          ['scripts/run_cli_anything_operations_selftest.py'], 'Apache-2.0'))
    image = read('wuyong-image/upstream.lock.json')['upstream']
    sources.append({'id': 'blog-image-claw-skill', 'source_type': 'clawhub', 'clawhub_slug': 'blog-image-claw-skill',
                    'source': image['source'], 'state': 'implemented_equivalent', 'owner': 'wuyong-image',
                    'owner_version': (ROOT / 'wuyong-image/VERSION').read_text().strip(),
                    'pin': {'version': image['version'], 'commit': None}, 'license': 'unresolved MIT/MIT-0; upstream code not copied',
                    'license_status': 'license_conflict', 'integrated_files': inventory(['wuyong-image/scripts/image_runtime.py', 'wuyong-image/upstream.lock.json']),
                    'upstream_runtime_paths': ['SKILL.md', 'blogimageclaw.js', 'blogimg.js', 'package.json'],
                    'capabilities': [capability('image.generate-edit', 'wuyong-image/scripts/image_runtime.py', 'host_image_backend',
                                                'original real generation/edit bridge, image decoding, literal path/size/transparency checks and exclusive artifact receipts')],
                    'behavior_checks': ['wuyong-image/scripts/selftest.py'],
                    'verification_note': 'Native host generation/edit actually exercised. Standard API requires same-process Policy authorization; API transport mocks do not prove live API execution.'})
    return {'schema_version': 'wuyong-external-skill-integrations/v1', 'scope': 'current_adopted_sources_only',
            'owner': 'scripts/build_external_skill_integrations.py', 'source_count': len(sources),
            'history_included': False, 'activation_policy': 'explicit_owner_sync_and_behavior_verification',
            'sources': sources}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        catalog = build()
        payload = json.dumps(catalog, ensure_ascii=False, indent=2) + '\n'
        deployed = deepcopy(catalog)
        deployed['catalog_scope'] = 'installed_runtime_files'
        for source in deployed['sources']:
            source['integrated_files'] = [file for file in source['integrated_files'] if file['path'].startswith('wuyong-')]
            source['behavior_checks'] = [file for file in source['behavior_checks'] if file.startswith('wuyong-')]
        deployed_payload = json.dumps(deployed, ensure_ascii=False, indent=2) + '\n'
        source_core = (ROOT / 'scripts/external_skill_integrations.py').read_bytes()
        if args.check:
            if (not TARGET.is_file() or TARGET.read_text(encoding='utf-8') != payload or
                not (DEPLOYED / 'current-source-lock.json').is_file() or
                (DEPLOYED / 'current-source-lock.json').read_text(encoding='utf-8') != deployed_payload or
                not (DEPLOYED / '_source_core.py.source').is_file() or
                (DEPLOYED / '_source_core.py.source').read_bytes() != source_core):
                print('external integration lock projection drift')
                return 1
        else:
            TARGET.write_text(payload, encoding='utf-8')
            DEPLOYED.mkdir(exist_ok=True, parents=True)
            (DEPLOYED / 'current-source-lock.json').write_text(deployed_payload, encoding='utf-8')
            (DEPLOYED / '_source_core.py.source').write_bytes(source_core)
        print('PASS: 9 current external Skill integrations; historical sources excluded')
        return 0
    except (OSError, ValueError, KeyError) as error:
        print('BLOCKED: ' + str(error))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
