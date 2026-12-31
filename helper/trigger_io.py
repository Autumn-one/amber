"""
触发词导入导出模块
支持 espanso yml 和 Amber JSON 格式
"""
import hashlib
import json
import yaml
import urllib.request
from copy import deepcopy
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Tuple
from urllib.parse import urlsplit
from . import edit_history, espanso, espanso_yaml, http_client, store


MAX_IMPORT_SIZE = 5 * 1024 * 1024


@espanso.synchronized_yaml_access
def export_triggers(trigger_ids: List[str], fmt: str = 'json', revisions=None) -> Tuple[bool, Dict[str, Any]]:
    """
    导出指定触发词
    trigger_ids: 触发词 ID 列表
    fmt: 'yml' | 'json'
    返回: (success, { content, filename, format })
    """
    try:
        ids = set(trigger_ids)
        selected = [row for row in _rows_with_matches() if row['id'] in ids]
        if not selected or len(selected) != len(ids):
            return False, {'error': '部分触发词不存在，请刷新列表后重新选择'}
        if revisions is not None and any(revisions.get(row['file_name']) != row['revision'] for row in selected):
            return False, {'error': '文件已变化，请刷新列表后重新选择'}

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

        if fmt in ('yml', 'yaml'):
            return _export_yml(selected, timestamp)
        if fmt == 'json':
            return _export_json(selected, timestamp)
        return False, {'error': f'不支持的导出格式: {fmt}'}
    except Exception as e:
        return False, {'error': str(e)}


def _export_yml(triggers: List[Dict], timestamp: str) -> Tuple[bool, Dict]:
    """导出为 espanso yml 格式"""
    data = {'matches': [row['_raw_match'] for row in triggers]}
    content = yaml.safe_dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False)
    filename = f'triggers_export_{timestamp}.yml'
    return True, {'content': content, 'filename': filename, 'format': 'yml'}


def _export_json(triggers: List[Dict], timestamp: str) -> Tuple[bool, Dict]:
    """导出为 Amber JSON 格式（带标签等元数据）"""
    export_data = {
        'format': 'amber-triggers',
        'version': '1.0',
        'exported_at': datetime.now().isoformat(),
        'triggers': triggers,
    }
    content = json.dumps(export_data, ensure_ascii=False, indent=2)
    filename = f'triggers_export_{timestamp}.json'
    return True, {'content': content, 'filename': filename, 'format': 'json'}


def parse_import_content(content: str, source_name: str = '') -> Tuple[bool, Dict[str, Any]]:
    """
    解析导入内容（自动检测 yml/json 格式）
    返回: (success, { triggers: [...], format, conflicts: [...] })
    """
    try:
        triggers = []
        fmt = 'unknown'

        # 尝试 JSON
        content_stripped = content.strip()
        if content_stripped.startswith('{'):
            try:
                data = json.loads(content)
                if isinstance(data, dict) and data.get('format') == 'amber-triggers':
                    triggers = data.get('triggers', [])
                    if not isinstance(triggers, list):
                        return False, {'error': 'Amber JSON 的 triggers 必须是数组'}
                    fmt = 'amber-json'
                else:
                    return False, {'error': '不支持的 JSON 格式'}
            except json.JSONDecodeError:
                pass

        if fmt == 'amber-json' and not triggers:
            return False, {'error': 'Amber JSON 中没有任何触发词'}

        # 尝试 YAML
        if not triggers:
            try:
                data = espanso_yaml.load(content)
                if isinstance(data, dict) and 'matches' in data:
                    triggers = _parse_yml_matches(data['matches'])
                    if triggers:
                        espanso.validate_matches(data)
                    elif not isinstance(data['matches'], list):
                        espanso.validate_matches(data)
                    fmt = 'espanso-yml'
                else:
                    return False, {'error': '无效的 espanso yml 文件（缺少 matches 字段）'}
            except yaml.YAMLError as e:
                return False, {'error': f'YAML 解析失败: {e}'}

        if not triggers:
            return False, {'error': '未找到任何触发词'}

        existing = _rows_with_matches()
        conflicts, affected, revision = _impact(_plan_import(triggers, existing, 'overwrite'), existing)
        return True, {
            'triggers': triggers,
            'format': fmt,
            'source': source_name,
            'conflicts': conflicts, 'affected': affected, 'revision': revision,
        }
    except Exception as e:
        return False, {'error': str(e)}


def _parse_yml_matches(matches: list) -> List[Dict]:
    """将 espanso yml matches 转换为 Amber 触发词格式"""
    if not isinstance(matches, list):
        return []
    triggers = []
    for m in matches:
        if not _has_valid_trigger_source(m):
            continue
        t: Dict[str, Any] = {'_raw_match': deepcopy(m)}

        # 触发方式
        if 'triggers' in m:
            t['triggerMode'] = 'multiple'
            t['triggers'] = m['triggers']
            t['trigger'] = m['triggers'][0] if m['triggers'] else ''
        elif 'regex' in m:
            t['triggerMode'] = 'regex'
            t['regex'] = m['regex']
            t['trigger'] = m['regex']
        elif 'trigger' in m:
            t['triggerMode'] = 'single'
            t['trigger'] = m['trigger']

        # 输出
        if 'replace' in m:
            t['outputType'] = 'replace'
            t['replace'] = m['replace']
        elif 'html' in m:
            t['outputType'] = 'html'
            t['html'] = m['html']
        elif 'markdown' in m:
            t['outputType'] = 'markdown'
            t['markdown'] = m['markdown']
        elif 'image_path' in m:
            t['outputType'] = 'image'
            t['image_path'] = m['image_path']
        elif 'form' in m:
            t['outputType'] = 'form'
            t['form_layout'] = m['form']
            t['form_fields'] = m.get('form_fields', {})

        # 变量
        if 'vars' in m:
            t['vars'] = m['vars']

        # 高级选项
        for key in [
            'label', 'word', 'left_word', 'right_word', 'propagate_case',
            'uppercase_style', 'force_mode', 'paragraph', 'search_terms', 'comment',
            'filter_title', 'filter_exec', 'filter_class',
        ]:
            if key in m:
                t[key] = m[key]

        if t.get('trigger') or t.get('regex'):
            triggers.append(t)

    return triggers


def parse_import_file(file_path: str) -> Tuple[bool, Dict[str, Any]]:
    """从本地文件解析"""
    try:
        path = Path(file_path)
        if not path.is_file():
            return False, {'error': '文件不存在'}
        if path.stat().st_size > MAX_IMPORT_SIZE:
            return False, {'error': '导入文件超过 5 MB 限制'}
        content = path.read_text(encoding='utf-8-sig')
        return parse_import_content(content, path.name)
    except Exception as e:
        return False, {'error': str(e)}


def parse_import_url(url: str) -> Tuple[bool, Dict[str, Any]]:
    """从 URL 下载并解析"""
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            return False, {'error': '仅支持 http 或 https URL'}
        req = urllib.request.Request(url, headers={'User-Agent': 'Amber/1.0'})
        open_kwargs = {"timeout": 15}
        if parsed.scheme == 'https':
            open_kwargs["context"] = http_client.get_ssl_context()
        with urllib.request.urlopen(req, **open_kwargs) as resp:  # nosec B310 - schemes are checked before and after redirects
            final_url = urlsplit(resp.geturl())
            if final_url.scheme not in ('http', 'https'):
                return False, {'error': '下载重定向到了不安全协议'}
            content_length = int(resp.headers.get('Content-Length', 0) or 0)
            if content_length > MAX_IMPORT_SIZE:
                return False, {'error': '远程文件超过 5 MB 限制'}
            raw = resp.read(MAX_IMPORT_SIZE + 1)
            if len(raw) > MAX_IMPORT_SIZE:
                return False, {'error': '远程文件超过 5 MB 限制'}
            content = raw.decode('utf-8-sig')
        source = Path(final_url.path).name or final_url.geturl()
        return parse_import_content(content, source)
    except Exception as e:
        return False, {'error': f'下载失败: {e}'}


@espanso.synchronized_yaml_access
def _rows_with_matches():
    if not edit_history.active():
        store.clear_config_cache()
    configs = espanso.get_espanso_conf()
    rows = espanso.read_trigger_rows(configs)
    nodes = (node for doc in configs for node in doc.get('matches', []))
    for row, node in zip(rows, nodes, strict=True):
        row['_raw_match'] = node
    return rows


def _plan_import(triggers, existing, mode):
    """Preview and apply the same first-wins alias policy."""
    existing_map = {}
    for row in existing:
        for key in _trigger_keys(row):
            existing_map.setdefault(key, set()).add(row['id'])
    accepted, incoming, removed = [], set(), set()
    skipped = failed = 0
    for row in triggers:
        if not isinstance(row, dict):
            failed += 1
            continue
        try:
            match = espanso._build_match_obj(row)
            espanso.validate_matches({'matches': [match]})
        except ValueError:
            failed += 1
            continue
        keys = _trigger_keys(match)
        if (not keys or not _has_valid_trigger_source(match)
                or not any(k in match for k in ('replace', 'html', 'markdown', 'image_path', 'form'))):
            failed += 1
            continue
        conflicts = set().union(*(existing_map.get(key, ()) for key in keys))
        if keys & incoming or (conflicts and mode == 'skip'):
            skipped += 1
            continue
        accepted.append(row)
        incoming.update(keys)
        removed.update(conflicts)
    return accepted, incoming, removed, skipped, failed


def _impact(plan, existing):
    _, incoming, removed, _, _ = plan
    metadata = store.load_config()['extensions']['triggers']
    versions = []
    affected, conflicts = [], set()
    for row in existing:
        matched = _trigger_keys(row) & incoming
        if row['id'] in removed:
            versions.append([row['id'], row['_raw_match'], metadata.get(row['id'])])
            conflicts.update(value if kind == 'trigger' else f'正则: {value}' for kind, value in matched)
            affected.append({
                'file': row['file_name'], 'line': row['line_number'],
                'aliases': row['triggers'] or [row['trigger']],
                'content': row['replace'] or row['markdown'] or row['html'] or row['form_layout'] or row['image_path'],
            })
    revision = hashlib.sha256(json.dumps(versions, sort_keys=True).encode()).hexdigest()
    return sorted(conflicts), affected, revision


@espanso.synchronized_yaml_access
def import_triggers(
    triggers: List[Dict[str, Any]],
    target_file: str = 'base.yml',
    conflict_mode: str = 'skip', revision: str | None = None
) -> Tuple[bool, Dict[str, Any]]:
    """
    执行导入
    conflict_mode: 'skip' | 'overwrite'
    """
    try:
        if conflict_mode not in ('skip', 'overwrite'):
            return False, {'error': '无效的冲突处理模式'}
        if not isinstance(triggers, list):
            return False, {'error': '触发词数据必须是数组'}
        if not triggers:
            return False, {'error': '没有可导入的触发词'}

        existing = _rows_with_matches()
        plan = _plan_import(triggers, existing, 'overwrite')
        if revision is not None and _impact(plan, existing)[2] != revision:
            return False, {'error': '已有规则发生变化，请重新解析后核对覆盖范围'}
        if conflict_mode == 'skip':
            plan = _plan_import(triggers, existing, 'skip')
        accepted, _, to_remove, skipped, failed = plan
        imported = overwritten = 0
        if accepted and not failed:
            if espanso.create_trigger(accepted[0], target_file, additional=accepted[1:], overwrite_ids=to_remove):
                imported = len(accepted)
                overwritten = len(to_remove)
            else:
                failed = len(accepted)

        return imported > 0 or failed == 0, {
            'imported': imported,
            'skipped': skipped,
            'overwritten': overwritten,
            'failed': failed,
            'message': f'导入完成：{imported} 个导入，{skipped} 个跳过，{overwritten} 个覆盖，{failed} 个失败'
        }
    except Exception as e:
        return False, {'error': str(e)}


def _trigger_keys(trigger: Dict[str, Any]) -> set[Tuple[str, str]]:
    keys: set[Tuple[str, str]] = set()
    if trigger.get('regex'):
        keys.add(('regex', str(trigger['regex'])))
    else:
        if trigger.get('trigger'):
            keys.add(('trigger', str(trigger['trigger'])))
        values = trigger.get('triggers', [])
        if isinstance(values, list):
            for value in values:
                if isinstance(value, str) and value:
                    keys.add(('trigger', value))
    return keys


def _has_valid_trigger_source(match: Any) -> bool:
    if not isinstance(match, dict):
        return False
    if 'triggers' in match:
        values = match['triggers']
        return (
            isinstance(values, list)
            and bool(values)
            and all(isinstance(value, str) and bool(value) for value in values)
        )
    if 'regex' in match:
        return isinstance(match['regex'], str) and bool(match['regex'])
    if 'trigger' in match:
        return isinstance(match['trigger'], str) and bool(match['trigger'])
    return False
