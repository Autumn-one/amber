"""Local undo for Amber edits. Only changed YAML and trigger metadata are retained."""
from copy import deepcopy
from datetime import datetime
from functools import wraps
import hashlib
import json
from pathlib import Path
import threading
import uuid

from helper import store

_local = threading.local()
_LIMIT = 20


def _journal():
    return store.get_amber_data_dir() / 'edits.json'


def _entries():
    path = _journal()
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []


def _save(entries):
    from helper import espanso
    espanso._atomic_write_text(_journal(), json.dumps(entries[:_LIMIT], ensure_ascii=False))


def _read(path):
    return path.read_bytes().decode('utf-8') if path.exists() else None


def _digest(content):
    return hashlib.sha256(content.encode()).hexdigest() if content is not None else None


def _resolve(relative):
    root = store.get_espanso_config_dir().resolve()
    path = (root / relative).resolve()
    if path.suffix.lower() not in ('.yaml', '.yml') or not any(
        path.is_relative_to(root / sub) for sub in ('match', 'config')
    ):
        raise ValueError('撤销路径无效')
    return path


def active():
    return getattr(_local, 'originals', None) is not None


def track(path):
    if active() and path.suffix.lower() in ('.yml', '.yaml'):
        name = path.resolve().relative_to(store.get_espanso_config_dir().resolve()).as_posix()
        if name not in _local.originals:
            _local.originals[name] = _read(_resolve(name))


def _write(name, content):
    from helper import espanso
    path = _resolve(name)
    if content is None:
        path.unlink(missing_ok=True)
    else:
        espanso._atomic_write_text(path, content)


def _rollback(originals, config):
    errors = []
    for name, content in originals.items():
        try:
            if _read(_resolve(name)) != content:
                _write(name, content)
        except OSError:
            errors.append(name)
    store.clear_config_cache()
    if store.load_config()['extensions'] != config['extensions'] and not store.save_config(config):
        errors.append('元数据')
    if errors:
        raise OSError('回滚未完成，请检查 ' + '、'.join(errors))


def _record(label, originals, before):
    files = {}
    for name, old in originals.items():
        new = _read(_resolve(name))
        if old != new:
            files[name] = {'before': old, 'after': _digest(new)}
    if not files:
        return
    after = store.load_config()['extensions']['triggers']
    changes = {key: [before.get(key), after.get(key)] for key in before.keys() | after.keys()
               if before.get(key) != after.get(key)}
    entry = {'id': uuid.uuid4().hex, 'label': label, 'files': files, 'metadata': changes,
             'time': datetime.now().isoformat(timespec='seconds')}
    _save([entry, *_entries()])


def record(label):
    def decorate(func):
        @wraps(func)
        def wrapped(api, *args, **kwargs):
            from helper import espanso
            with espanso._yaml_access_lock, store._config_lock:
                originals = {}
                try:
                    # An external sync can replace metadata without changing YAML.
                    # Capture the same disk snapshot for validation and rollback.
                    store.clear_config_cache()
                    config = deepcopy(store.load_config())
                    _local.originals = originals
                    try:
                        result = func(api, *args, **kwargs)
                        if result.get('failed'):
                            result.update(success=False, error='部分条目无效或写入失败，本次导入已取消')
                        if not result.get('success'):
                            if originals:
                                _rollback(originals, config)
                            if 'count' in result:
                                result['count'] = 0
                            return result
                        title = label
                        if func.__name__ == 'batch_mutate_triggers':
                            title = '批量移动' if (args[1] if len(args) > 1 else kwargs.get('target_file')) else '批量删除'
                        _record(title, originals, config['extensions']['triggers'])
                    except Exception:
                        _rollback(originals, config)
                        raise
                    finally:
                        _local.originals = None
                except Exception as exc:
                    return {'success': False, 'count': 0, 'error': str(exc)}
                api._on_data_changed()
                return result
        return wrapped
    return decorate


def history():
    return [dict(id=e['id'], time=e['time'], label=e['label'], files=list(e['files'])) for e in _entries()]


def restore(entry_id, discard=False):
    entries = _entries()
    item = next((e for e in entries if e['id'] == entry_id), None)
    if not item:
        raise ValueError('记录已变化，请重新打开操作历史')
    entries.remove(item)
    if discard:
        _save(entries)
        return
    current = {}
    for name, change in item['files'].items():
        current[name] = _read(_resolve(name))
        if _digest(current[name]) != change['after']:
            raise ValueError(f'{name} 已有后续修改，请先撤销更新的操作')
    store.clear_config_cache()
    config = deepcopy(store.load_config())
    updated = deepcopy(config)
    metadata = updated['extensions']['triggers']
    for key, (old, expected) in item['metadata'].items():
        actual = metadata.get(key)
        if actual != expected and (actual is None or expected is None or
                                   'starred' in actual and 'starred' not in expected or
                                   any(actual.get(k) != v for k, v in expected.items())):
            raise ValueError('标签或星标已发生变化，为保护后续修改已取消撤销')
        if old is None:
            metadata.pop(key, None)
        else:
            metadata[key] = old
    try:
        for name, change in item['files'].items():
            _write(name, change['before'])
        if not store.save_config(updated):
            raise OSError('撤销时无法保存元数据')
        _save(entries)
    except Exception:
        _rollback(current, config)
        raise
