"""按文件、版本侧和语言选择固定快照保存的静态规则结果。"""
import json

from . import candidate


def file_entry(path, side, reason, analyzer_version, rule_version, language, status):
    return dict(path=path, side=side, reason=reason,
                analyzerVersion=analyzer_version, ruleVersion=rule_version,
                status=status, language=language)


def rule_sets(files):
    seen, result = set(), []
    for entry in files:
        version = entry.get('analyzerVersion')
        if version == candidate.COVERAGE_ANALYZER_VERSION:
            continue
        key = (version, entry.get('ruleVersion'), entry.get('language'))
        if key in seen:
            continue
        seen.add(key)
        result.append({
            'analyzerVersion': version,
            'ruleVersion': entry.get('ruleVersion'),
            'status': entry.get('status') or 'current',
            'language': entry.get('language'),
        })
    return result


def file_coverage(coverage, analyzer_version):
    files = coverage.get('files')
    language = (
        'python' if analyzer_version.startswith('python-ast-')
        else 'java' if analyzer_version.startswith('java-rules-')
        else None
    )
    if files is None:
        side = coverage.get('side') or 'head'
        rule_version = coverage.get('ruleVersion') or candidate.rule_version_for(analyzer_version)
        status = 'legacy' if analyzer_version in candidate.LEGACY_RULE_VERSIONS else 'current'
        files = [
            dict(path=path, side=side, reason=None, analyzerVersion=analyzer_version,
                 ruleVersion=rule_version, status=status, language=language)
            for path in coverage.get('analyzed') or []
        ]
        files.extend(
            dict(path=item.get('path'), side=side, reason=item.get('reason'),
                 analyzerVersion=analyzer_version, ruleVersion=rule_version,
                 status=status, language=language)
            for item in coverage.get('skipped') or []
        )
    result = {}
    for item in files:
        entry = dict(item)
        entry.setdefault('analyzerVersion', analyzer_version)
        if analyzer_version == candidate.COVERAGE_ANALYZER_VERSION:
            entry['ruleVersion'] = None
        else:
            entry.setdefault('ruleVersion', candidate.rule_version_for(analyzer_version))
        entry['language'] = language
        entry.setdefault(
            'status',
            'legacy' if analyzer_version in candidate.LEGACY_RULE_VERSIONS else 'current',
        )
        result[(entry['path'], entry.get('side') or 'head')] = entry
    return result


def select_files(runs):
    """同一文件与版本侧仅返回一套结果，优先使用匹配语言的当前版本。"""
    entries = {}
    for run in runs:
        version = run['analyzer_version']
        for entry in file_coverage(
                json.loads(run['coverage_json']), version).values():
            # 旧 Python 检查曾把 Java 文件记为不支持，不能当成 Java 已检查。
            analyzer = candidate.analyzer_for(entry['path'])
            if analyzer and entry['language'] != analyzer['language']:
                continue
            if not analyzer:
                entry.update(analyzerVersion=candidate.COVERAGE_ANALYZER_VERSION,
                             language=None, ruleVersion=None)
            entries.setdefault((entry['path'], entry.get('side') or 'head'), []).append(
                (version, entry))
    chosen = {}
    for key, options in entries.items():
        analyzer = candidate.analyzer_for(key[0])
        preferred = (
            analyzer['analyzerVersion'] if analyzer
            else candidate.COVERAGE_ANALYZER_VERSION
        )
        pick = next((option for option in options if option[0] == preferred), None)
        if pick is None:
            pick = next((option for option in options if option[1].get('status') == 'current'), None)
        if pick is None:
            pick = next(
                (option for option in options
                 if option[0] in candidate.CURRENT_ANALYZER_VERSIONS),
                None,
            )
        chosen[key] = pick or options[0]
    return chosen
