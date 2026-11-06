#!/usr/bin/env python3
"""Verify integrated Skill code and assess upstream changes without activating them."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'registry/external-skill-integrations.json'
MAX_HTTP_BYTES = 4 * 1024 * 1024
MAX_CATALOG_BYTES = 4 * 1024 * 1024
COMMIT = re.compile(r'[0-9a-f]{40}')
SOURCE_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,79}')


class IntegrationError(ValueError):
    pass


def relative_file(root: Path, value: str) -> Path:
    if not isinstance(value, str) or '\\' in value or ':' in value:
        raise IntegrationError('integration paths must be repository-relative POSIX paths')
    path = PurePosixPath(value)
    if not value or path.is_absolute() or path.as_posix() != value or any(p in {'.', '..', '.git'} for p in path.parts):
        raise IntegrationError(f'unsafe integration path: {value!r}')
    result = root.joinpath(*path.parts)
    resolved_root = root.resolve(strict=True)
    for part in [result, *result.parents]:
        if part == root.parent:
            break
        if part.is_symlink() or (hasattr(part, 'is_junction') and part.is_junction()):
            raise IntegrationError(f'indirect integration file: {value}')
        if part == root:
            break
    if not result.resolve().is_relative_to(resolved_root):
        raise IntegrationError(f'integration path escapes repository: {value}')
    return result


def file_digest(path: Path, policy: str = 'raw') -> str:
    data = path.read_bytes()
    if policy == 'lf-normalized-utf8':
        data = data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').encode('utf-8')
    elif policy != 'raw':
        raise IntegrationError('unknown digest policy')
    return hashlib.sha256(data).hexdigest()


def load_catalog(path: Path = CATALOG) -> dict:
    data = path.read_bytes()
    if len(data) > MAX_CATALOG_BYTES:
        raise IntegrationError('integration catalog exceeds budget')
    catalog = json.loads(data.decode('utf-8'))
    if catalog.get('schema_version') != 'wuyong-external-skill-integrations/v1':
        raise IntegrationError('unsupported integration catalog schema')
    sources = catalog.get('sources')
    if not isinstance(sources, list) or not sources or len(sources) > 64:
        raise IntegrationError('catalog needs one to 64 current integrations')
    ids = []
    for source in sources:
        source_id = source.get('id', '')
        if not SOURCE_ID.fullmatch(source_id) or source_id in ids:
            raise IntegrationError('invalid or duplicate integration id')
        ids.append(source_id)
        if source.get('state') not in {'integrated', 'implemented_equivalent'}:
            raise IntegrationError('current capability catalog cannot advertise reference-only entries')
        pin = source.get('pin', {})
        if not isinstance(pin.get('version'), str) or not pin['version']:
            raise IntegrationError(f'{source_id}: missing fixed upstream version')
        if source.get('source_type') == 'github' and not COMMIT.fullmatch(pin.get('commit', '')):
            raise IntegrationError(f'{source_id}: full upstream commit required')
        if not source.get('capabilities') or not source.get('integrated_files'):
            raise IntegrationError(f'{source_id}: implemented capabilities and code/resource hashes required')
    return catalog


def verify(catalog: dict, root: Path = ROOT) -> dict:
    results, errors = [], []
    for source in catalog['sources']:
        problems = []
        for file in source['integrated_files']:
            try:
                path = relative_file(root, file['path'])
                if not path.is_file() or file_digest(path, file.get('digest_policy', 'raw')) != file['sha256']:
                    problems.append('missing_or_changed:' + file['path'])
            except (OSError, ValueError, KeyError) as error:
                problems.append(str(error))
        for capability in source['capabilities']:
            try:
                entry = relative_file(root, capability['entrypoint'])
                if not entry.is_file():
                    problems.append('missing_entrypoint:' + capability['entrypoint'])
                if capability.get('execution') not in {'local_code', 'host_model', 'host_image_backend', 'managed_provider'}:
                    problems.append('invalid_execution:' + capability['id'])
            except (OSError, ValueError, KeyError) as error:
                problems.append(str(error))
        results.append({'id': source['id'], 'owner': source['owner'], 'pin': source['pin'],
                        'status': 'pass' if not problems else 'blocked',
                        'capabilities': len(source['capabilities']), 'problems': problems})
        errors.extend(f'{source["id"]}:{p}' for p in problems)
    return {'status': 'blocked' if errors else 'pass', 'sources': results, 'errors': errors,
            'verification_scope': 'pinned_local_code_resources_and_entrypoints_only',
            'runtime_execution': 'not_performed_by_integrity_verify', 'network_access': False}


def _matches(path: str, pattern: str) -> bool:
    return path == pattern or (pattern.endswith('/') and path.startswith(pattern))


def classify_update(source: dict, candidate: dict) -> dict:
    """Separate new versions from concrete runtime/license changes; never update the lock."""
    pin = source['pin']
    changed = candidate.get('changed_files')
    current = candidate.get('commit') == pin.get('commit') if pin.get('commit') else candidate.get('version') == pin['version']
    base = {'id': source['id'], 'owner': source['owner'], 'integrated_version': pin['version'],
            'integrated_commit': pin.get('commit'), 'upstream_version': candidate.get('version'),
            'upstream_commit': candidate.get('commit'), 'active_pin_modified': False,
            'evidence_origin': candidate.get('evidence_origin', 'offline_candidate_not_remote_verified')}
    valid_identity = (isinstance(candidate.get('commit'), str) and bool(COMMIT.fullmatch(candidate['commit']))
                      if source.get('source_type') == 'github' else
                      isinstance(candidate.get('version'), str) and bool(candidate['version'].strip()))
    if not valid_identity:
        return {**base, 'assessment': 'unverified', 'needs_reintegration': None,
                'reason': 'upstream identity is missing or invalid; a filename list is not version evidence'}
    if current:
        return {**base, 'assessment': 'up_to_date', 'needs_reintegration': False, 'changed_files': []}
    if not isinstance(changed, list) or candidate.get('diff_truncated'):
        return {**base, 'assessment': 'review_required', 'needs_reintegration': True,
                'reason': 'new identity without complete changed-file evidence'}
    if any(not isinstance(p, str) or not p or p.startswith('/') or '..' in PurePosixPath(p).parts for p in changed):
        raise IntegrationError('unsafe upstream changed-file evidence')
    license_files = [p for p in changed if re.search(r'(?i)(?:^|/)(?:licen[cs]e|copying|notice|copyright)(?:[./_-]|$)', p)]
    patterns = source.get('upstream_runtime_paths', [])
    runtime = [p for p in changed if any(_matches(p, pattern) for pattern in patterns)]
    if license_files:
        assessment, reason = 'license_review_required', 'upstream licensing changed'
    elif runtime:
        assessment, reason = 'reintegration_required', 'integrated runtime, instructions, rules or resources changed'
    elif not changed:
        assessment, reason = 'review_required', 'new identity but no file diff; do not assume equivalent capability'
    elif all(re.search(r'(?i)(?:^|/)(?:readme|changelog|contributing|\.github)(?:[./_-]|$)', p) for p in changed):
        assessment, reason = 'documentation_only', 'complete diff only changes non-runtime maintenance documentation'
    else:
        assessment, reason = 'review_required', 'changed files need owner review before ruling out behavior changes'
    return {**base, 'assessment': assessment, 'needs_reintegration': assessment != 'documentation_only',
            'reason': reason, 'changed_files': changed, 'runtime_changes': runtime, 'license_changes': license_files,
            'next_action': 'review_then_run_owner_sync_and_behavior_tests' if assessment != 'documentation_only' else 'retain_active_code'}


def _fetch_json(url: str, opener=urlopen) -> object:
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in {'api.github.com', 'clawhub.ai'} or parsed.username or parsed.password or parsed.port:
        raise IntegrationError('upstream checks use fixed HTTPS source APIs only')
    request = Request(url, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'mouse-skill-upstream-check/1'})
    with opener(request, timeout=15) as response:
        target = urlsplit(response.geturl())
        if target.scheme != 'https' or target.hostname != parsed.hostname:
            raise IntegrationError('cross-host upstream API redirect is not accepted')
        data = response.read(MAX_HTTP_BYTES + 1)
    if len(data) > MAX_HTTP_BYTES:
        raise IntegrationError('upstream response exceeds budget')
    return json.loads(data.decode('utf-8'))


def fetch_candidate(source: dict, fetch=_fetch_json) -> dict:
    if source['source_type'] == 'github':
        repo = source.get('repository_slug', '')
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo):
            raise IntegrationError('unsafe GitHub repository slug')
        base = 'https://api.github.com/repos/' + repo
        latest = fetch(base + '/commits/' + quote(source.get('tracking_ref', 'HEAD'), safe=''))
        commit = latest.get('sha', '')
        if not COMMIT.fullmatch(commit):
            raise IntegrationError('upstream did not return a full commit identity')
        result = {'commit': commit, 'version': None, 'evidence_origin': 'official_source_api'}
        if commit == source['pin']['commit']:
            result['changed_files'] = []
        else:
            comparison = fetch(base + '/compare/' + source['pin']['commit'] + '...' + commit)
            files = comparison.get('files')
            if not isinstance(files, list):
                raise IntegrationError('upstream comparison has no complete file evidence')
            names = []
            for file in files:
                names.append(file['filename'])
                if file.get('previous_filename'):
                    names.append(file['previous_filename'])
            result.update(changed_files=sorted(set(names)), diff_truncated=len(files) >= 300)
        return result
    if source['source_type'] == 'clawhub':
        slug = source['clawhub_slug']
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,100}', slug):
            raise IntegrationError('unsafe ClawHub slug')
        response = fetch('https://clawhub.ai/api/v1/skills/' + slug)
        version = (response.get('latestVersion') or {}).get('version') or (response.get('skill') or {}).get('tags', {}).get('latest')
        if not isinstance(version, str) or not version:
            raise IntegrationError('upstream version is unavailable')
        return {'version': version, 'changed_files': [] if version == source['pin']['version'] else None,
                'evidence_origin': 'official_source_api'}
    raise IntegrationError('unsupported current source type')


def check_updates(catalog: dict, candidates=None, fetch=fetch_candidate) -> dict:
    if candidates is not None and not isinstance(candidates, dict):
        raise IntegrationError('offline candidates must be an object keyed by current source id')
    results = []
    for source in catalog['sources']:
        try:
            candidate = candidates.get(source['id']) if candidates is not None else fetch(source)
            if not isinstance(candidate, dict):
                raise IntegrationError('candidate evidence unavailable')
            results.append(classify_update(source, candidate))
        except (OSError, ValueError, KeyError, TypeError) as error:
            results.append({'id': source['id'], 'assessment': 'unverified', 'needs_reintegration': None,
                            'error': str(error), 'active_pin_modified': False})
    return {'status': 'partial' if any(r['assessment'] == 'unverified' for r in results) else 'pass',
            'sources': results, 'active_lock_modified': False, 'upstream_code_executed': False,
            'network_access': candidates is None, 'scope': 'current_integrations_only'}


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('inventory', 'verify', 'check-upstream'))
    parser.add_argument('--source', action='append', default=[])
    parser.add_argument('--candidates', help='offline candidate JSON keyed by source id; never grants update authority')
    args = parser.parse_args(argv)
    try:
        catalog = load_catalog()
        if args.source:
            selected = set(args.source)
            if selected - {s['id'] for s in catalog['sources']}:
                raise IntegrationError('unknown current source id')
            catalog = {**catalog, 'sources': [s for s in catalog['sources'] if s['id'] in selected]}
        if args.action == 'inventory':
            result = {'status': 'pass', **catalog}
        elif args.action == 'verify':
            result = verify(catalog)
        else:
            candidates = json.loads(Path(args.candidates).read_text(encoding='utf-8')) if args.candidates else None
            result = check_updates(catalog, candidates=candidates)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['status'] == 'pass' else 1
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'blocked', 'error': str(error), 'active_lock_modified': False}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
