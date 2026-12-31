from helper import edit_history, espanso, store, system, hotkey, backup, git_sync, webdav_sync, dependencies, auto_sync, auto_backup, sync_events, trigger_io, trigger_stats, trigger_conflict, installer, config_token, packages, build_info, app_logging, updater, announcement
from typing import List, Dict, Any, Optional
from copy import deepcopy
import sys
import hashlib
import difflib
import os
import webbrowser
from pathlib import Path


class Api:
    """
    前后端通信API类
    这个类的方法可以通过pywebview的JavaScript桥接在前端调用
    例如: window.pywebview.api.get_triggers()
    """

    def __init__(self):
        self._documents = {}
        self._metadata_version = None

    def _clear_cache(self):
        self._metadata_version = None

    @staticmethod
    def _match_file(file_name: str, must_exist: bool = True):
        return espanso.resolve_match_file(file_name, must_exist=must_exist)

    def _on_data_changed(self):
        """数据变更后的统一处理：清除缓存 + 通知同步"""
        if edit_history.active():
            return
        self._clear_cache()
        store.clear_config_cache()
        sync_events.notify_change()

    @espanso.synchronized_yaml_access
    def list_edits(self):
        return edit_history.history()

    @espanso.synchronized_yaml_access
    def undo_edit(self, entry_id: str, discard: bool = False):
        try:
            with store._config_lock:
                edit_history.restore(entry_id, discard)
            if not discard:
                self._on_data_changed()
            return {'success': True}
        except Exception as error:
            return {'success': False, 'error': str(error)}

    def say_hello(self) -> str:
        """测试方法"""
        print("你好")
        return "Hello from Python!"

    def editor_draft(self, key: str, action: str = 'read', text: str = ''):
        """Drafts are local to this device, outside the synced Espanso directory."""
        try:
            path = store.get_amber_data_dir() / 'drafts' / (hashlib.sha256(key.encode()).hexdigest() + '.json')
            if action == 'read':
                return {'success': True, 'text': path.read_text(encoding='utf-8') if path.exists() else ''}
            if action == 'remove':
                path.unlink(missing_ok=True)
            elif action == 'write':
                espanso._atomic_write_text(path, text)
            else:
                raise ValueError('未知草稿操作')
            return {'success': True}
        except Exception as exc:
            return {'success': False, 'error': str(exc)}

    def get_app_info(self) -> Dict[str, Any]:
        """Return Amber version, build identity, and runtime platform."""
        try:
            return {"success": True, **build_info.get_app_info()}
        except Exception as error:
            return {"success": False, "error": str(error)}

    def get_app_log(self, max_lines: int = 500) -> Dict[str, Any]:
        try:
            return {
                "success": True,
                "content": app_logging.read_tail(max_lines),
                "path": str(app_logging.get_log_path()),
            }
        except Exception as error:
            return {"success": False, "error": str(error)}

    def open_app_log_directory(self) -> Dict[str, Any]:
        try:
            directory = app_logging.get_log_directory()
            directory.mkdir(parents=True, exist_ok=True)
            if system.open_directory(str(directory)):
                return {"success": True, "message": "已打开应用日志目录"}
            return {"success": False, "error": "打开应用日志目录失败"}
        except Exception as error:
            return {"success": False, "error": str(error)}

    def open_third_party_notices(self) -> Dict[str, Any]:
        try:
            if getattr(sys, "frozen", False):
                path = Path(sys.executable).resolve().parent / "THIRD_PARTY_NOTICES.txt"
            else:
                path = Path(__file__).resolve().parent / "build" / "generated" / "THIRD_PARTY_NOTICES.txt"
            if not path.is_file():
                return {"success": False, "error": "第三方依赖声明尚未生成"}
            if os.name == "nt":
                os.startfile(path)
            else:
                webbrowser.open(path.as_uri())
            return {"success": True}
        except Exception as error:
            return {"success": False, "error": str(error)}

    @espanso.synchronized_yaml_access
    def get_workspace(self, file_name: Optional[str] = None):
        """Reuse unchanged parsed documents, but always check the on-disk snapshot."""
        files = espanso.get_config_files()
        documents = {}
        errors = []
        for name in files:
            try:
                path = self._match_file(name)
                content = path.read_text(encoding='utf-8')
                revision = hashlib.sha256(content.encode()).hexdigest()
                doc = self._documents.get(name)
                if doc is None or doc['_revision'] != revision or doc['_file_path'] != str(path):
                    doc = espanso.parse_document(content)
                    doc.update(_file_path=str(path), _file_name=name, _revision=revision,
                               _lines=espanso.get_trigger_line_numbers(str(path), content))
                documents[name] = doc
            except (ValueError, OSError) as exc:
                errors.append({'file': name, 'message': str(exc)})
        self._documents = documents
        metadata = store.get_config_file()
        def version():
            try:
                info = metadata.stat()
                return (info.st_mtime_ns, info.st_size, info.st_ino)
            except FileNotFoundError:
                return None
        if self._metadata_version != version():
            store.clear_config_cache()
        rows = espanso.read_trigger_rows(list(documents.values()))
        self._metadata_version = version()
        tags = store.get_tag_statistics()
        counts = {}
        for row in rows:
            for tag in row['tag_ids']:
                counts[tag] = counts.get(tag, 0) + 1
        for tag in tags:
            tag['count'] = counts.get(tag['id'], 0)
        if file_name and file_name in files:
            rows = [r for r in rows if r['file_name'] == file_name]
        return {'triggers': rows, 'files': files, 'tags': tags, 'errors': errors}

    def get_triggers(self, file_name: Optional[str] = None) -> List[Dict[str, Any]]:
        snapshot = self.get_workspace(file_name)
        return snapshot['triggers'] if not file_name or file_name in snapshot['files'] else []

    def get_files(self) -> List[str]:
        """获取所有配置文件名"""
        try:
            return espanso.get_config_files()
        except Exception as e:
            print(f"获取文件列表失败: {e}")
            return []

    @espanso.synchronized_yaml_access
    @edit_history.record('新建文件')
    def create_config_file(self, file_name: str) -> Dict[str, Any]:
        """新建配置文件"""
        try:
            file_name = espanso.normalize_yaml_file_name(file_name, default_suffix=True)
            target = self._match_file(file_name, must_exist=False)
            if target.exists():
                return {'success': False, 'error': '文件已存在'}
            espanso.get_or_create_config_file(file_name)
            self._on_data_changed()
            return {'success': True, 'message': f'已创建 {file_name}', 'file_name': file_name}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_app_update_status(self) -> Dict[str, Any]:
        """Return the local updater state without performing network I/O."""
        try:
            return {'success': True, **updater.get_status()}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def check_app_update(self) -> Dict[str, Any]:
        """Queue an immediate GitHub Release feed check."""
        try:
            if updater.request_check():
                return {'success': True, 'message': '更新检查已开始'}
            return {'success': False, 'error': '当前构建未配置更新源'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def start_app_update_download(self) -> Dict[str, Any]:
        """Start downloading the currently advertised update."""
        try:
            if updater.start_download():
                return {'success': True, 'message': '更新下载已开始'}
            return {'success': False, 'error': '当前没有可下载的更新'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_announcement(self) -> Dict[str, Any]:
        """Return the cached announcement state without performing network I/O."""
        try:
            return {'success': True, **announcement.get_status()}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def refresh_announcement(self) -> Dict[str, Any]:
        """Fetch the announcement now through the mirror cascade."""
        try:
            return {'success': True, **announcement.refresh()}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def mark_announcement_seen(self, content_hash: str = None) -> Dict[str, Any]:
        """Mark the current announcement as read (frontend 2s dwell trigger)."""
        try:
            return {'success': True, **announcement.mark_seen(content_hash)}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def open_external_url(self, url: str) -> Dict[str, Any]:
        """Open an http/https link (e.g. from the announcement body) in the system browser."""
        try:
            candidate = str(url or '').strip()
            if not candidate.lower().startswith(('http://', 'https://')):
                return {'success': False, 'error': '仅支持 http/https 链接'}
            if not webbrowser.open(candidate):
                return {'success': False, 'error': '无法打开系统浏览器'}
            return {'success': True}
        except Exception as e:
            return {'success': False, 'error': str(e)}


    @espanso.synchronized_yaml_access
    @edit_history.record('删除文件')
    def delete_config_file(self, file_name: str) -> Dict[str, Any]:
        """删除配置文件"""
        try:
            file_name = espanso.normalize_yaml_file_name(file_name)
            if file_name.casefold() in ('base.yml', 'base.yaml'):
                return {'success': False, 'error': '不能删除 base.yml'}
            file_path = self._match_file(file_name)
            old_data = espanso.load_yaml_file(file_path) or {}
            old_ids = espanso._get_match_ids(file_path.name, old_data.get('matches', []))
            edit_history.track(file_path)
            file_path.unlink()
            if not espanso.update_match_file_references(file_path.name, None):
                espanso.save_yaml_file(file_path, old_data)
                return {'success': False, 'error': '删除引用更新失败，原文件已恢复'}
            store.remap_trigger_ids({}, removed_ids=list(old_ids.values()))
            self._on_data_changed()
            return {'success': True, 'message': f'已删除 {file_name}'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @espanso.synchronized_yaml_access
    @edit_history.record('重命名文件')
    def rename_config_file(self, old_name: str, new_name: str) -> Dict[str, Any]:
        """重命名配置文件"""
        try:
            old_name = espanso.normalize_yaml_file_name(old_name)
            if old_name.casefold() in ('base.yml', 'base.yaml'):
                return {'success': False, 'error': '不能重命名 base.yml'}
            new_name = espanso.normalize_yaml_file_name(new_name, default_suffix=True)
            old_path = self._match_file(old_name)
            new_path = self._match_file(new_name, must_exist=False)
            if old_path == new_path and old_name != new_name:
                return {'success': False, 'error': '不支持仅更改文件名大小写，请使用不同的名称'}
            if new_path.exists():
                return {'success': False, 'error': '目标文件名已存在'}
            data = espanso.load_yaml_file(old_path) or {}
            old_ids = espanso._get_match_ids(old_path.name, data.get('matches', []))
            edit_history.track(old_path)
            edit_history.track(new_path)
            old_path.rename(new_path)
            if not espanso.update_match_file_references(old_path.name, new_path.name):
                new_path.rename(old_path)
                return {'success': False, 'error': '引用更新失败，文件名已恢复'}
            new_ids = espanso._get_match_ids(new_path.name, data.get('matches', []))
            store.remap_trigger_ids({
                old_ids[index]: new_ids[index]
                for index in old_ids.keys() & new_ids.keys()
            })
            self._on_data_changed()
            return {'success': True, 'message': f'已重命名为 {new_name}'}
        except Exception as e:
            return {'success': False, 'error': str(e)}
            
    @espanso.synchronized_yaml_access
    def get_file_content(self, file_name: str) -> Dict[str, Any]:
        """获取文件内容"""
        try:
            content = espanso.read_config_file(file_name)
            if content is not None:
                return {'success': True, 'content': content, 'revision': hashlib.sha256(content.encode()).hexdigest()}
            return {'success': False, 'error': '文件不存在或无法读取'}
        except Exception as e:
            return {'success': False, 'error': str(e)}
            
    @espanso.synchronized_yaml_access
    @edit_history.record('编辑源码')
    def save_file_content(self, file_name: str, content: str, revision: str = None, create: bool = False) -> Dict[str, Any]:
        """保存文件内容"""
        try:
            espanso.parse_document(content)
            if create:
                file_name = espanso.normalize_yaml_file_name(file_name, default_suffix=True)
                path = espanso.resolve_match_file(file_name)
                if path.exists():
                    return {'success': False, 'error': '文件已存在，请使用新文件名'}
                edit_history.track(path)
                path.touch(exist_ok=False)
            elif revision is not None:
                current = self.get_file_content(file_name)
                if not current['success']:
                    return current
                if current['revision'] != revision:
                    diff = difflib.unified_diff(content.splitlines(), current['content'].splitlines(),
                                                '编辑中的草稿', '磁盘上的版本', lineterm='')
                    return {**current, 'success': False, 'error': '文件已变化，未覆盖磁盘内容',
                            'diff': '\n'.join(diff)}
            if espanso.save_config_file_content(file_name, content):
                # 清除缓存
                self._on_data_changed()
                return {'success': True, 'message': '保存成功'}
            if create and path.stat().st_size == 0:
                path.unlink()
            return {'success': False, 'error': '保存失败或YAML格式错误'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_tags(self) -> List[Dict[str, Any]]:
        return self.get_workspace()['tags']

    def refresh_data(self) -> Dict[str, Any]:
        """
        刷新缓存数据，重新读取配置文件
        返回: 刷新后的数据统计
        """
        try:
            # 仅清除缓存，不触发同步
            self._clear_cache()
            store.clear_config_cache()

            # 重新加载
            snapshot = self.get_workspace()
            triggers, tags = snapshot['triggers'], snapshot['tags']

            return {
                'success': True,
                'trigger_count': len(triggers),
                'tag_count': len(tags)
            }

        except Exception as e:
            print(f"刷新数据失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_espanso_info(self) -> Dict[str, Any]:
        """
        获取Espanso的基本信息
        返回: Espanso配置目录等信息
        """
        try:
            return {
                'config_dir': espanso.get_espanso_conf_dir(),
                'match_dir': str(espanso.get_espanso_match_dir()),
                'install_dir': espanso.get_espanso_dir(),
            }
        except Exception as e:
            print(f"获取Espanso信息失败: {e}")
            return {
                'error': str(e)
            }

    def is_dev_mode(self) -> Dict[str, Any]:
        """
        是否为开发模式。
        构建后的发布程序返回 false，用于隐藏右下角“打开开发者工具”等仅开发时需要的按钮。
        """
        try:
            is_dev = not getattr(sys, "frozen", False)
            return {'success': True, 'dev': is_dev}
        except Exception as e:
            return {'success': False, 'dev': False, 'error': str(e)}

    def search_triggers(self, keyword: str) -> List[Dict[str, Any]]:
        """
        搜索triggers
        参数: keyword - 搜索关键词
        返回: 匹配的triggers列表
        """
        try:
            triggers = self.get_triggers()

            if not keyword:
                return triggers

            # 搜索trigger或replace中包含关键词的项
            keyword_lower = keyword.lower()
            results = [
                t for t in triggers
                if any(keyword_lower in str(value or '').lower() for value in
                       [t.get('trigger'), t.get('replace'), t.get('label'), *(t.get('triggers') or [])])
            ]

            return results

        except Exception as e:
            print(f"搜索triggers失败: {e}")
            return []

    def filter_triggers_by_tag(self, tag_name: str) -> List[Dict[str, Any]]:
        """
        按标签筛选triggers
        参数: tag_name - 标签名称
        返回: 匹配的triggers列表
        """
        try:
            triggers = self.get_triggers()

            if not tag_name:
                return triggers

            # 筛选包含指定tag的triggers
            results = [
                t for t in triggers
                if tag_name in t.get('tags', [])
            ]

            return results

        except Exception as e:
            print(f"筛选triggers失败: {e}")
            return []

    def preview_trigger_yaml(self, data, editing_id=''):
        try:
            original = espanso.get_match_object(editing_id) if editing_id else {}
            match = {k: v for k, v in (original or {}).items() if k not in espanso.MANAGED_MATCH_KEYS}
            match.update(espanso._build_match_obj(data))
            espanso.validate_matches({'matches': [match]})
            return {'success': True, 'yaml': espanso.espanso_yaml.dump_preserving_style([match])}
        except Exception as error:
            return {'success': False, 'error': str(error)}

    @edit_history.record('新建触发词')
    def create_trigger(self, trigger_data: Dict[str, Any], file_name: str = "base.yml") -> Dict[str, Any]:
        """
        创建新的trigger
        参数:
            trigger_data - trigger数据
            file_name - 保存到的文件名
        返回: 操作结果
        """
        try:
            success = espanso.create_trigger(trigger_data, file_name)

            if success:
                # 清除缓存，强制重新加载
                self._on_data_changed()

                return {
                    'success': True,
                    'message': f"成功创建trigger: {trigger_data.get('trigger', 'N/A')}"
                }
            else:
                return {
                    'success': False,
                    'error': '创建trigger失败'
                }

        except Exception as e:
            print(f"创建trigger失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    @edit_history.record('编辑触发词')
    def update_trigger(self, trigger_id: str, new_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        更新现有trigger
        参数:
            trigger_id - trigger的ID
            new_data - 新的trigger数据
        返回: 操作结果
        """
        try:
            revision = new_data.get('revision')
            if revision and self.get_file_content(trigger_id.split(':', 1)[0]).get('revision') != revision:
                return {'success': False, 'error': '文件已变化，请保留草稿并重新打开最新条目后再编辑'}
            success = espanso.update_trigger(trigger_id, new_data)

            if success:
                # 清除缓存
                self._on_data_changed()

                return {
                    'success': True,
                    'message': f"成功更新trigger: {trigger_id}"
                }
            else:
                return {
                    'success': False,
                    'error': '更新trigger失败'
                }

        except Exception as e:
            print(f"更新trigger失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    @edit_history.record('删除触发词')
    def delete_trigger(self, trigger_id: str, revision=None) -> Dict[str, Any]:
        """
        删除trigger
        参数: trigger_id - trigger的ID
        返回: 操作结果
        """
        try:
            if revision and self.get_file_content(trigger_id.split(':', 1)[0]).get('revision') != revision:
                return {'success': False, 'error': '文件已变化，请刷新后重新选择'}
            success = espanso.delete_trigger(trigger_id)

            if success:
                # 清除缓存
                self._on_data_changed()

                return {
                    'success': True,
                    'message': f"成功删除trigger: {trigger_id}"
                }
            else:
                return {
                    'success': False,
                    'error': '删除trigger失败'
                }

        except Exception as e:
            print(f"删除trigger失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    @edit_history.record('移动触发词')
    def move_trigger(self, trigger_id: str, target_file: str, revision=None) -> Dict[str, Any]:
        """
        移动 trigger 到另一个配置文件
        """
        try:
            if revision and self.get_file_content(trigger_id.split(':', 1)[0]).get('revision') != revision:
                return {'success': False, 'error': '文件已变化，请刷新后重新选择'}
            success = espanso.move_trigger(trigger_id, target_file)
            if success:
                self._on_data_changed()
                return {'success': True, 'message': f'已移动到 {target_file}'}
            return {'success': False, 'error': '移动失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @edit_history.record('批量替换')
    def replace_outputs(self, trigger_ids, find, replacement, revisions):
        if not find or not isinstance(replacement, str) or not trigger_ids:
            raise ValueError('请选择条目并填写查找内容')
        remaining = set(trigger_ids)
        pending = []
        for name in sorted({item.split(':', 1)[0] for item in remaining}):
            current = self.get_file_content(name)
            if not current['success'] or revisions.get(name) != current['revision']:
                raise ValueError(f'{name} 已修改，请刷新后重新预览')
            doc = espanso.parse_document(current['content'])
            matches = doc['matches']
            ids = espanso._get_match_ids(name, matches)
            for i, key in ids.items():
                if key not in remaining:
                    continue
                node = matches[i]
                field = next((field for field in ('form', 'html', 'markdown', 'replace') if field in node), None)
                if not field or find not in (node[field] or ''):
                    raise ValueError('预览内容已变化，请刷新')
                output = node[field].replace(find, replacement)
                if not output:
                    raise ValueError('替换结果不能为空')
                matches[i] = {**node, field: output}  # YAML aliases may share a mapping.
                remaining.remove(key)
            pending.append((name, doc, ids))
        if remaining:
            raise ValueError('部分触发词已变化，请刷新')
        store.begin_batch()
        try:
            for name, doc, ids in pending:
                if not espanso.save_yaml_file(self._match_file(name), doc):
                    raise OSError(f'{name} 保存失败')
                updated = espanso._get_match_ids(name, doc['matches'])
                store.remap_trigger_ids({old: updated[i] for i, old in ids.items()})
                for i, old in ids.items():
                    if old in trigger_ids:
                        store.require_saved(store.touch_trigger_updated_at(updated[i]))
        finally:
            store.end_batch()
        return {'success': True, 'count': len(trigger_ids)}

    @edit_history.record('批量删除或移动')
    def batch_mutate_triggers(self, trigger_ids: List[str], target_file: str = None, revisions=None) -> Dict[str, Any]:
        for name, version in (revisions or {}).items():
            if self.get_file_content(name).get('revision') != version:
                return {'success': False, 'count': 0, 'error': f'{name} 已发生变化，请刷新后重新选择'}
        result = espanso.batch_mutate_triggers(trigger_ids, target_file)
        if result['count']:
            self._on_data_changed()
        return result

    # ==================== 文件级功能 ====================

    def get_global_vars(self, file_name: str) -> Dict[str, Any]:
        """获取文件的全局变量"""
        try:
            snapshot = self.get_file_content(file_name)
            if not snapshot['success']:
                return snapshot
            data = espanso.parse_document(snapshot['content'])
            return {'success': True, 'global_vars': data.get('global_vars') or [], 'revision': snapshot['revision']}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @espanso.synchronized_yaml_access
    @edit_history.record('全局变量')
    def save_global_vars(self, file_name: str, global_vars: List[Dict[str, Any]], revision=None) -> Dict[str, Any]:
        """保存文件的全局变量"""
        try:
            if revision and self.get_file_content(file_name).get('revision') != revision:
                return {'success': False, 'error': '文件已变化，未覆盖最新内容，请重新打开后核对'}
            file_path = self._match_file(file_name)
            data = espanso.load_yaml_file(file_path)
            if data is None:
                return {'success': False, 'error': '文件不存在'}
            # 清理变量数据（去掉 GUI 临时字段）
            clean_vars = []
            for v in global_vars:
                if not v.get('name') or not v.get('type'):
                    continue
                var_obj = {
                    key: value for key, value in v.items()
                    if not key.startswith('_') and key != 'params'
                }
                params = {k: val for k, val in (v.get('params') or {}).items() if not k.startswith('_')}
                if params:
                    var_obj['params'] = params
                clean_vars.append(var_obj)
            data['global_vars'] = clean_vars
            if espanso.save_yaml_file(file_path, data):
                self._on_data_changed()
                return {'success': True, 'message': '全局变量已保存'}
            return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_file_imports(self, file_name: str) -> Dict[str, Any]:
        """获取文件的 imports"""
        try:
            snapshot = self.get_file_content(file_name)
            if not snapshot['success']:
                return snapshot
            data = espanso.parse_document(snapshot['content'])
            return {'success': True, 'imports': data.get('imports') or [], 'revision': snapshot['revision']}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @espanso.synchronized_yaml_access
    @edit_history.record('导入管理')
    def save_file_imports(self, file_name: str, imports: List[str], revision=None) -> Dict[str, Any]:
        """保存文件的 imports"""
        try:
            if revision and self.get_file_content(file_name).get('revision') != revision:
                return {'success': False, 'error': '文件已变化，未覆盖最新内容，请重新打开后核对'}
            file_path = self._match_file(file_name)
            data = espanso.load_yaml_file(file_path)
            if data is None:
                return {'success': False, 'error': '文件不存在'}
            data['imports'] = [p for p in imports if p.strip()]
            if espanso.save_yaml_file(file_path, data):
                self._on_data_changed()
                return {'success': True, 'message': '导入配置已保存'}
            return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 标签管理方法 ====================

    def get_all_tags(self) -> List[Dict[str, Any]]:
        """
        获取所有标签（带统计信息）
        返回: List of tag objects with usage count
        """
        try:
            # 使用get_tags()方法，它已经调用了tags.get_tag_statistics()
            return self.get_tags()
        except Exception as e:
            print(f"获取所有标签失败: {e}")
            return []

    def create_tag(self, name: str, color: str = "#6366f1", description: str = "") -> Dict[str, Any]:
        """
        创建新标签
        参数:
            name - 标签名称
            color - 标签颜色（十六进制）
            description - 标签描述
        返回: 操作结果（包含创建的标签对象）
        """
        try:
            new_tag = store.create_tag(name, color, description)

            # 清除标签缓存
            self._clear_cache()

            return {
                'success': True,
                'message': f"成功创建标签: {name}",
                'tag': new_tag
            }
        except Exception as e:
            print(f"创建标签失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def update_tag(self, tag_id: str, name: Optional[str] = None,
                   color: Optional[str] = None, description: Optional[str] = None) -> Dict[str, Any]:
        """
        更新标签
        参数:
            tag_id - 标签ID
            name - 新的标签名称（可选）
            color - 新的标签颜色（可选）
            description - 新的标签描述（可选）
        返回: 操作结果
        """
        try:
            success = store.update_tag(tag_id, name, color, description)

            if success:
                self._on_data_changed()

                return {
                    'success': True,
                    'message': f"成功更新标签: {tag_id}"
                }
            else:
                return {
                    'success': False,
                    'error': '更新标签失败'
                }
        except Exception as e:
            print(f"更新标签失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def delete_tag(self, tag_id: str) -> Dict[str, Any]:
        """
        删除标签
        参数: tag_id - 标签ID
        返回: 操作结果
        """
        try:
            success = store.delete_tag(tag_id)

            if success:
                self._on_data_changed()

                return {
                    'success': True,
                    'message': f"成功删除标签: {tag_id}"
                }
            else:
                return {
                    'success': False,
                    'error': '删除标签失败'
                }
        except Exception as e:
            print(f"删除标签失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_tag_by_id(self, tag_id: str) -> Dict[str, Any]:
        """
        根据ID获取标签
        参数: tag_id - 标签ID
        返回: 标签对象或错误信息
        """
        try:
            tag = store.get_tag_by_id(tag_id)

            if tag:
                return {
                    'success': True,
                    'tag': tag
                }
            else:
                return {
                    'success': False,
                    'error': f"未找到标签: {tag_id}"
                }
        except Exception as e:
            print(f"获取标签失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def _selected_match(self, trigger_id, revision):
        name = trigger_id.split(':', 1)[0]
        current = self.get_file_content(name)
        if not current['success'] or (revision is not None and current['revision'] != revision):
            raise ValueError('文件已变化，请刷新列表后重新选择')
        matches = espanso.parse_document(current['content']).get('matches', [])
        for i, key in espanso._get_match_ids(name, matches).items():
            if key == trigger_id:
                return matches[i]
        raise ValueError('触发词不存在，请刷新列表')

    @espanso.synchronized_yaml_access
    def _change_trigger_tag(self, trigger_id, tag_id, revision, operation):
        try:
            self._selected_match(trigger_id, revision)
            with store._config_lock:
                store.clear_config_cache()
                if not store.get_tag_by_id(tag_id):
                    raise ValueError('标签不存在，请刷新列表')
                if not operation(trigger_id, tag_id):
                    raise OSError('标签保存失败')
            self._on_data_changed()
            return {'success': True, 'message': '标签已更新'}
        except Exception as error:
            return {'success': False, 'error': str(error)}

    def add_trigger_tag(self, trigger_id: str, tag_id: str, revision=None) -> Dict[str, Any]:
        return self._change_trigger_tag(trigger_id, tag_id, revision, store.add_trigger_tag)

    def remove_trigger_tag(self, trigger_id: str, tag_id: str, revision=None) -> Dict[str, Any]:
        return self._change_trigger_tag(trigger_id, tag_id, revision, store.remove_trigger_tag)

    def get_emmet_config(self) -> Dict[str, Any]:
        """获取 Emmet 配置"""
        try:
            return {
                'success': True,
                'config': store.get_emmet_config()
            }
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }

    def save_emmet_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """保存 Emmet 配置"""
        try:
            if store.save_emmet_config(config):
                return {'success': True, 'message': '保存成功'}
            else:
                return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_editor_theme(self) -> Dict[str, Any]:
        """获取编辑器主题"""
        try:
            return {
                'success': True,
                'theme': store.get_editor_theme()
            }
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }

    def save_editor_theme(self, theme: str) -> Dict[str, Any]:
        """保存编辑器主题"""
        try:
            if store.save_editor_theme(theme):
                return {'success': True, 'message': '保存成功'}
            else:
                return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 应用设置 ====================

    def get_app_settings(self) -> Dict[str, Any]:
        """获取所有应用设置"""
        try:
            return {
                'success': True,
                'settings': store.get_app_settings()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def update_app_settings(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        """更新应用设置"""
        try:
            if store.update_app_settings(settings):
                if 'auto_backup' in settings:
                    auto_backup.restart()
                return {'success': True, 'message': '设置已保存'}
            else:
                return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_editor_settings(self) -> Dict[str, Any]:
        """获取编辑器设置"""
        try:
            return {
                'success': True,
                'settings': store.get_editor_settings()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_editor_settings(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        """保存编辑器设置"""
        try:
            if store.save_editor_settings(settings):
                return {'success': True, 'message': '编辑器设置已保存'}
            else:
                return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 系统操作 ====================

    def open_config_directory(self) -> Dict[str, Any]:
        """在文件管理器中打开配置目录"""
        try:
            config_dir = espanso.get_espanso_conf_dir()
            if system.open_directory(config_dir):
                return {'success': True, 'message': '已打开配置目录'}
            else:
                return {'success': False, 'error': '打开目录失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def open_match_directory(self) -> Dict[str, Any]:
        """在文件管理器中打开Match目录"""
        try:
            match_dir = str(espanso.get_espanso_match_dir())
            if system.open_directory(match_dir):
                return {'success': True, 'message': '已打开Match目录'}
            else:
                return {'success': False, 'error': '打开目录失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def restart_espanso(self) -> Dict[str, Any]:
        """重启Espanso服务"""
        try:
            success, output = system.restart_espanso()
            if success:
                return {'success': True, 'message': 'Espanso已重启', 'output': output}
            else:
                return {'success': False, 'error': output}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_espanso_status(self) -> Dict[str, Any]:
        """获取Espanso运行状态"""
        try:
            success, output = system.get_espanso_status()
            return {
                'success': True,
                'running': success,
                'status': output
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_autostart_status(self) -> Dict[str, Any]:
        """获取开机自启动状态"""
        try:
            enabled = system.get_autostart_status()
            return {
                'success': True,
                'enabled': enabled
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def set_autostart(self, enable: bool) -> Dict[str, Any]:
        """设置开机自启动"""
        try:
            if system.set_autostart(enable):
                message = '已启用开机自启动' if enable else '已禁用开机自启动'
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': '设置失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 快捷键设置 ====================

    def get_hotkey_settings(self) -> Dict[str, Any]:
        """获取快捷键设置"""
        try:
            return {
                'success': True,
                'hotkeys': store.get_hotkey_settings()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_hotkey_settings(self, hotkeys: Dict[str, str]) -> Dict[str, Any]:
        """保存快捷键设置"""
        try:
            previous = dict(store.get_hotkey_settings())
            manager = hotkey.get_hotkey_manager()
            if not manager.update_hotkeys(hotkeys):
                return {'success': False, 'error': '快捷键注册失败'}
            try:
                saved = store.save_hotkey_settings(hotkeys)
            except Exception as error:
                restored = manager.update_hotkeys(previous)
                if not restored:
                    return {'success': False, 'error': f'{error}；恢复旧快捷键失败'}
                raise
            if not saved:
                restored = manager.update_hotkeys(previous)
                error = '保存失败' if restored else '保存失败，恢复旧快捷键失败'
                return {'success': False, 'error': error}
            return {'success': True, 'message': '快捷键设置已保存'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_hotkey_suppress(self) -> Dict[str, Any]:
        """获取快捷键全局优先设置"""
        try:
            return {'success': True, 'suppress': store.get_hotkey_suppress()}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_hotkey_suppress(self, suppress: bool) -> Dict[str, Any]:
        """保存快捷键全局优先设置并重新注册热键"""
        try:
            previous = store.get_hotkey_suppress()
            configured = store.get_hotkey_settings()
            manager = hotkey.get_hotkey_manager()
            if not manager.update_hotkeys(configured, suppress=suppress):
                return {'success': False, 'error': '快捷键注册失败'}
            try:
                saved = store.save_hotkey_suppress(suppress)
            except Exception as error:
                restored = manager.update_hotkeys(configured, suppress=previous)
                if not restored:
                    return {'success': False, 'error': f'{error}；恢复旧快捷键失败'}
                raise
            if not saved:
                restored = manager.update_hotkeys(configured, suppress=previous)
                error = '保存失败' if restored else '保存失败，恢复旧快捷键失败'
                return {'success': False, 'error': error}
            return {'success': True, 'message': '设置已保存'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 启动设置 ====================

    def get_show_on_startup(self) -> Dict[str, Any]:
        """获取启动时是否显示窗口"""
        try:
            return {
                'success': True,
                'show_on_startup': store.get_show_on_startup()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def set_show_on_startup(self, show: bool) -> Dict[str, Any]:
        """设置启动时是否显示窗口"""
        try:
            if store.set_show_on_startup(show):
                return {'success': True, 'message': '设置已保存'}
            else:
                return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== Espanso 检测和管理 ====================

    def check_core_engine(self) -> Dict[str, Any]:
        """检查核心引擎状态"""
        try:
            info = installer.get_engine_info()
            # pywebview 会把 Python bool 传成 null，用字符串标记
            return {
                'success': True,
                'installed': info['installed'],
                'installed_str': 'yes' if info['installed'] else 'no',
                'running': info['running'],
                'running_str': 'yes' if info['running'] else 'no',
                'version': info['version'],
                'paths': info['paths'],
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def start_core_install(self) -> Dict[str, Any]:
        """启动核心引擎安装"""
        try:
            if installer.start_install():
                return {'success': True, 'message': '安装已启动'}
            return {'success': False, 'error': '安装任务已在进行中'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_core_download_settings(self) -> Dict[str, Any]:
        """获取 Espanso 安装包下载源设置。"""
        try:
            return {
                'success': True,
                'mirrors': installer.get_download_mirrors(),
                'defaults': list(installer.DEFAULT_DOWNLOAD_MIRRORS),
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_core_download_settings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """保存 Espanso 安装包下载源设置。"""
        try:
            mirrors = payload.get('mirrors') if isinstance(payload, dict) else None
            ok, message = installer.save_download_mirrors(mirrors)
            if ok:
                return {
                    'success': True,
                    'message': message,
                    'mirrors': installer.get_download_mirrors(),
                }
            return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def export_sync_token(self) -> Dict[str, Any]:
        """导出同步配置令牌"""
        try:
            ok, result = config_token.encode_sync_config()
            if ok:
                return {'success': True, 'token': result}
            return {'success': False, 'error': result}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def import_sync_token(self, token: str) -> Dict[str, Any]:
        """导入同步配置令牌"""
        try:
            ok, config = config_token.decode_sync_config(token)
            if not ok:
                return {'success': False, 'error': config.get('error', '解码失败')}
            ok2, msg = config_token.apply_sync_config(config)
            if ok2:
                return {'success': True, 'message': msg, 'config': config}
            return {'success': False, 'error': msg}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def preview_sync_token(self, token: str) -> Dict[str, Any]:
        """预览令牌内容（不应用）"""
        try:
            ok, config = config_token.decode_sync_config(token)
            if ok:
                return {'success': True, 'config': config}
            return {'success': False, 'error': config.get('error', '解码失败')}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_install_progress(self) -> Dict[str, Any]:
        """获取安装进度"""
        try:
            state = installer.get_install_state()
            return {'success': True, **state}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def start_core_engine(self) -> Dict[str, Any]:
        """启动核心引擎（非阻塞，后台启动）"""
        try:
            import threading
            def _do_start():
                try:
                    installer.ensure_running()
                except Exception as e:
                    print(f"[API] 启动失败: {e}")
            threading.Thread(target=_do_start, daemon=True).start()
            return {'success': True, 'message': '正在启动...'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_espanso_system_info(self) -> Dict[str, Any]:
        """获取 Espanso 系统信息"""
        try:
            info = system.get_espanso_system_info()
            return {
                'success': True,
                **info
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def is_espanso_installed(self) -> Dict[str, Any]:
        """检查 Espanso 是否已安装"""
        try:
            return {
                'success': True,
                'installed': system.is_espanso_installed()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def is_espanso_running(self) -> Dict[str, Any]:
        """检查 Espanso 是否正在运行"""
        try:
            return {
                'success': True,
                'running': system.is_espanso_running()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_espanso_version(self) -> Dict[str, Any]:
        """获取 Espanso 版本"""
        try:
            version = system.get_espanso_version()
            return {
                'success': True,
                'version': version
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def start_espanso(self) -> Dict[str, Any]:
        """启动 Espanso 服务"""
        try:
            success, output = system.start_espanso()
            if success:
                return {'success': True, 'message': 'Espanso 已启动', 'output': output}
            else:
                return {'success': False, 'error': output}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def stop_espanso(self) -> Dict[str, Any]:
        """停止 Espanso 服务"""
        try:
            success, output = system.stop_espanso()
            if success:
                return {'success': True, 'message': 'Espanso 已停止', 'output': output}
            else:
                return {'success': False, 'error': output}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_espanso_install_instructions(self) -> Dict[str, Any]:
        """获取 Espanso 安装指南"""
        try:
            instructions = system.get_espanso_install_instructions()
            return {
                'success': True,
                'instructions': instructions
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 备份与恢复 ====================

    def export_config(self, output_path: Optional[str] = None) -> Dict[str, Any]:
        """导出配置到 ZIP 文件"""
        try:
            success, result = backup.export_config(output_path)
            if success:
                return {'success': True, 'path': result, 'message': '配置已导出'}
            else:
                return {'success': False, 'error': result}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def _after_local_restore(self):
        self._clear_cache()
        from helper import auto_backup, auto_sync
        auto_backup.restart()
        auto_sync.restart()

    def preview_restore(self, kind: str, source: str, overwrite: bool = True):
        if kind == 'upload':
            try:
                return {'success': True, **webdav_sync.preview_upload()}
            except Exception as error:
                return {'success': False, 'error': str(error)}
        if kind == 'git-changes':
            success, result = git_sync.preview_changes(source)
        elif kind == 'backup':
            success, result = backup.import_config(source, overwrite, preview=True)
        elif kind == 'webdav':
            success, result = webdav_sync.download_config(True, source, preview=True)
        elif kind == 'git':
            success, result = git_sync.restore_to_commit(source, preview=True)
        else:
            return {'success': False, 'error': '未知来源'}
        return {'success': True, **result} if success else {'success': False, 'error': result}

    def import_config(self, zip_path: str, overwrite: bool = False, revision=None) -> Dict[str, Any]:
        """从 ZIP 文件导入配置"""
        try:
            success, message = sync_events.restore_locally(backup.import_config, zip_path, overwrite, revision=revision)
            if success:
                self._after_local_restore()
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def list_backups(self) -> Dict[str, Any]:
        """列出所有备份文件"""
        try:
            backups = backup.list_backups()
            return {'success': True, 'backups': backups}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def delete_backup(self, backup_path: str) -> Dict[str, Any]:
        """删除备份文件"""
        try:
            success, message = backup.delete_backup(backup_path)
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_backup_info(self, zip_path: str) -> Dict[str, Any]:
        """获取备份文件信息"""
        try:
            return backup.get_backup_info(zip_path)
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== Git 远程同步 ====================

    def is_git_available(self) -> Dict[str, Any]:
        """检查 Git 是否可用"""
        try:
            return {
                'success': True,
                'available': git_sync.is_git_available()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_git_repo_status(self) -> Dict[str, Any]:
        """获取 Git 仓库状态"""
        try:
            return git_sync.get_repo_status()
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def init_git_repo(self, remote_url: Optional[str] = None) -> Dict[str, Any]:
        """初始化 Git 仓库"""
        try:
            success, message = git_sync.init_repo(remote_url)
            if success:
                self._clear_cache()
                store.clear_config_cache()
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def set_git_remote(self, remote_url: str) -> Dict[str, Any]:
        """设置远程仓库地址"""
        try:
            success, message = git_sync.set_remote(remote_url)
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def git_commit(self, message: Optional[str] = None) -> Dict[str, Any]:
        """提交更改"""
        try:
            success, msg = git_sync.commit_changes(message)
            if success:
                return {'success': True, 'message': msg}
            else:
                return {'success': False, 'error': msg}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def git_push(self) -> Dict[str, Any]:
        """推送到远程仓库"""
        try:
            success, message = git_sync.push_changes()
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def git_pull(self) -> Dict[str, Any]:
        """从远程仓库拉取"""
        try:
            success, message = sync_events.restore_locally(git_sync.pull_changes, baselines=('git',))
            if success:
                # 清除缓存，因为配置可能已更新
                self._after_local_restore()
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def git_sync_with_remote(self) -> Dict[str, Any]:
        """完整同步（提交+拉取+推送）"""
        try:
            success, message = sync_events.restore_locally(git_sync.sync_with_remote, baselines=('git',))
            if success:
                # 清除缓存
                self._after_local_restore()
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_git_settings(self) -> Dict[str, Any]:
        """获取 Git 同步设置"""
        try:
            return {
                'success': True,
                'settings': git_sync.get_git_settings()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_git_settings(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        """保存 Git 同步设置"""
        try:
            if git_sync.save_git_settings(settings):
                return {'success': True, 'message': 'Git 同步设置已保存'}
            else:
                return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== WebDAV 远程同步 ====================

    def is_webdav_available(self) -> Dict[str, Any]:
        """检查 WebDAV 是否可用"""
        try:
            available = webdav_sync.is_webdav_available()
            print(f"[API] is_webdav_available: {available}")
            return {
                'success': True,
                'available': available
            }
        except Exception as e:
            print(f"[API] is_webdav_available 异常: {e}")
            return {'success': False, 'error': str(e)}

    def test_webdav_connection(self, settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """测试 WebDAV 连接"""
        try:
            success, message = webdav_sync.test_connection(settings)
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def webdav_upload(self, revision=None) -> Dict[str, Any]:
        """上传配置到 WebDAV"""
        try:
            success, message = webdav_sync.upload_config(revision)
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def webdav_download(self, overwrite: bool = False) -> Dict[str, Any]:
        """从 WebDAV 下载配置"""
        try:
            success, message = sync_events.restore_locally(webdav_sync.download_config, overwrite)
            if success:
                self._after_local_restore()
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def list_webdav_backups(self) -> Dict[str, Any]:
        """列出远程备份"""
        try:
            success, result = webdav_sync.list_remote_backups()
            if success:
                return {'success': True, 'backups': result}
            else:
                return {'success': False, 'error': result}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def delete_webdav_backup(self, remote_path: str) -> Dict[str, Any]:
        """删除远程备份"""
        try:
            success, message = webdav_sync.delete_remote_backup(remote_path)
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_webdav_settings(self) -> Dict[str, Any]:
        """获取 WebDAV 同步设置"""
        try:
            return {
                'success': True,
                'settings': webdav_sync.get_webdav_settings()
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_webdav_settings(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        """保存 WebDAV 同步设置"""
        try:
            if webdav_sync.save_webdav_settings(settings):
                return {'success': True, 'message': 'WebDAV 同步设置已保存'}
            else:
                return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def webdav_sync(self) -> Dict[str, Any]:
        """WebDAV 同步"""
        try:
            success, message = webdav_sync.sync_with_webdav()
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def sync_all(self, force: bool = True) -> Dict[str, Any]:
        """手动触发所有已启用的同步（默认强制，不检测变更）"""
        try:
            results = sync_events.sync_all(force=force)
            formatted = {}
            for method, (success, msg) in results.items():
                formatted[method] = {'success': success, 'message': msg}
            all_success = all(r[0] for r in results.values()) if results else True
            return {'success': all_success, 'results': formatted}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_sync_settings(self) -> Dict[str, Any]:
        """获取统一同步设置"""
        try:
            config = store.load_config()
            sync_config = config.get("app_settings", {}).get("sync", {
                "auto_sync": False,
                "sync_interval": 30,
                "sync_on_change": True,
            })
            return {'success': True, 'settings': sync_config}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_sync_settings(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        """保存统一同步设置"""
        try:
            if store.set_app_setting("sync", settings):
                auto_sync.restart()
                return {'success': True, 'message': '同步设置已保存'}
            return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def check_config_changed(self) -> Dict[str, Any]:
        """检查配置是否有变更"""
        try:
            from helper.sync_common import compute_config_hash, get_last_sync_hash
            from pathlib import Path
            current_hash = compute_config_hash(Path(store.get_espanso_config_dir()))
            has_changes = False

            git_s = git_sync.get_git_settings()
            if git_s.get("enabled"):
                if get_last_sync_hash('git') != current_hash:
                    has_changes = True

            webdav_s = webdav_sync.get_webdav_settings()
            if webdav_s.get("enabled"):
                if get_last_sync_hash('webdav') != current_hash:
                    has_changes = True

            if not git_s.get("enabled") and not webdav_s.get("enabled"):
                has_changes = False

            return {'success': True, 'has_changes': has_changes}
        except Exception as e:
            return {'success': False, 'has_changes': False, 'error': str(e)}

    def get_unified_sync_history(self) -> Dict[str, Any]:
        """获取统一同步历史（Git 提交 + WebDAV 版本）"""
        from datetime import datetime as dt
        try:
            history = []

            def _format_time(iso_str: str) -> str:
                """统一时间格式为 YYYY-MM-DD HH:mm:ss"""
                try:
                    d = dt.fromisoformat(iso_str)
                    return d.strftime('%Y-%m-%d %H:%M:%S')
                except Exception:
                    return iso_str

            # Git 提交记录
            git_s = git_sync.get_git_settings()
            if git_s.get("enabled", False):
                try:
                    if git_sync.is_git_available() and git_sync.is_repo_initialized():
                        commits = git_sync.get_commit_history(20)
                        for c in commits:
                            history.append({
                                'time': _format_time(c.get('date', '')),
                                'type': 'git',
                                'message': c.get('message', ''),
                                'restore_id': c.get('sha', ''),
                                'restorable': True,
                            })
                except Exception as e:
                    print(f"[同步历史] Git 记录获取失败: {e}")

            # WebDAV 版本列表
            webdav_s = webdav_sync.get_webdav_settings()
            if webdav_s.get("server_url") and webdav_s.get("username"):
                try:
                    if webdav_sync.is_webdav_available():
                        success, backups = webdav_sync.list_remote_backups()
                        print(f"[同步历史] WebDAV list: success={success}, count={len(backups) if isinstance(backups, list) else 'N/A'}")
                        if success and isinstance(backups, list):
                            for b in backups:
                                name = b.get('name', '').rstrip('/')
                                if not name or not name.startswith('amber_config_'):
                                    continue
                                ts = name.replace('amber_config_', '')
                                time_str = name
                                if len(ts) >= 15:
                                    try:
                                        time_str = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]} {ts[9:11]}:{ts[11:13]}:{ts[13:15]}"
                                    except Exception:
                                        pass
                                history.append({
                                    'time': time_str,
                                    'type': 'webdav',
                                    'message': name,
                                    'restore_id': name,
                                    'restorable': True,
                                })
                except Exception as e:
                    print(f"[同步历史] WebDAV 记录获取失败: {e}")

            history.sort(key=lambda x: x.get('time', ''), reverse=True)
            return {'success': True, 'history': history}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def restore_from_sync(self, sync_type: str, restore_id: str, revision=None) -> Dict[str, Any]:
        """从同步历史恢复"""
        try:
            print(f"[恢复] 开始恢复: type={sync_type}, id={restore_id}")
            if sync_type == 'git':
                success, msg = sync_events.restore_locally(git_sync.restore_to_commit, restore_id, revision=revision)
            elif sync_type == 'webdav':
                success, msg = sync_events.restore_locally(webdav_sync.download_config, overwrite=True, version=restore_id, revision=revision)
            else:
                return {'success': False, 'error': f'未知同步类型: {sync_type}'}
            print(f"[恢复] 结果: success={success}, msg={msg}")
            if success:
                self._after_local_restore()
                return {'success': True, 'message': msg}
            return {'success': False, 'error': msg}
        except Exception as e:
            print(f"[恢复] 异常: {e}")
            return {'success': False, 'error': str(e)}

    # ==================== 触发词导入导出 ====================

    def get_trigger_stats(self) -> Dict[str, Any]:
        """获取触发词使用统计"""
        try:
            return {'success': True, 'stats': trigger_stats.get_all_stats()}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def detect_trigger_conflicts(self) -> Dict[str, Any]:
        """检测触发词冲突"""
        try:
            conflicts = trigger_conflict.detect_conflicts()
            return {'success': True, 'conflicts': conflicts, 'count': len(conflicts)}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def resolve_git_conflict(self, strategy: str) -> Dict[str, Any]:
        """解决 Git 合并冲突"""
        try:
            success, msg = sync_events.restore_locally(git_sync.resolve_conflict, strategy, baselines=('git',))
            if success:
                self._after_local_restore()
            return {'success': success, 'message': msg} if success else {'success': False, 'error': msg}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def check_webdav_conflict(self) -> Dict[str, Any]:
        """检查 WebDAV 远程冲突"""
        try:
            has_conflict, info = webdav_sync.check_remote_conflict()
            return {'success': True, 'has_conflict': has_conflict, **info}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def scan_trigger_log(self) -> Dict[str, Any]:
        """获取统计概要"""
        try:
            summary = trigger_stats.get_stats_summary()
            return {'success': True, **summary}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @espanso.synchronized_yaml_access
    def toggle_trigger_star(self, trigger_id: str, revision=None) -> Dict[str, Any]:
        try:
            match = self._selected_match(trigger_id, revision)
            text = espanso.trigger_text(match)
            with store._config_lock:
                store.clear_config_cache()
                starred = not store.get_trigger_star(trigger_id, text)
                if not store.set_trigger_star(trigger_id, starred):
                    return {'success': False, 'error': '保存失败'}
            self._on_data_changed()
            return {'success': True, 'starred': starred}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def export_triggers(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """导出触发词"""
        try:
            trigger_ids = data.get('trigger_ids', [])
            fmt = data.get('format', 'json')
            success, result = trigger_io.export_triggers(trigger_ids, fmt, data.get('revisions'))
            if success:
                return {'success': True, **result}
            return {'success': False, 'error': result.get('error', '导出失败')}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def parse_import_file(self, file_path: str) -> Dict[str, Any]:
        """解析本地导入文件"""
        try:
            success, result = trigger_io.parse_import_file(file_path)
            if success:
                return {'success': True, **result}
            return {'success': False, 'error': result.get('error', '解析失败')}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def parse_import_url(self, url: str) -> Dict[str, Any]:
        """从 URL 解析导入"""
        try:
            success, result = trigger_io.parse_import_url(url)
            if success:
                return {'success': True, **result}
            return {'success': False, 'error': result.get('error', '解析失败')}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @edit_history.record('导入触发词')
    def import_triggers(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """执行导入触发词"""
        try:
            triggers = data.get('triggers', [])
            target_file = data.get('target_file', 'base.yml')
            conflict_mode = data.get('conflict_mode', 'skip')
            success, result = trigger_io.import_triggers(triggers, target_file, conflict_mode, data.get('revision'))
            if result.get('imported', 0) or result.get('overwritten', 0):
                self._on_data_changed()
            if success:
                return {'success': True, **result}
            return {'success': False, **result, 'error': result.get('error', result.get('message', '导入失败'))}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 依赖管理 ====================

    def get_dependencies_status(self) -> Dict[str, Any]:
        """获取所有可选依赖的状态"""
        try:
            deps = dependencies.get_optional_dependencies()
            return {
                'success': True,
                'dependencies': deps
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def install_dependency(self, dep_name: str) -> Dict[str, Any]:
        """安装指定的依赖"""
        try:
            success, message = dependencies.install_dependency(dep_name)
            if success:
                return {'success': True, 'message': message}
            else:
                return {'success': False, 'error': message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def install_all_dependencies(self) -> Dict[str, Any]:
        """安装所有缺失的依赖"""
        try:
            results = dependencies.install_all_missing()
            # 统计成功和失败的数量
            success_count = sum(1 for success, _ in results.values() if success)
            total_count = len(results)
            all_succeeded = success_count == total_count

            return {
                'success': all_succeeded,
                'results': results,
                'summary': f"成功安装 {success_count}/{total_count} 个依赖",
                **({} if all_succeeded else {'error': '部分依赖安装失败'}),
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 应用配置管理 ====================

    def get_app_configs(self) -> Dict[str, Any]:
        """获取所有应用配置文件列表"""
        try:
            configs = espanso.get_app_configs()
            return {'success': True, 'configs': configs}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_app_config(self, file_name: str) -> Dict[str, Any]:
        """获取单个应用配置内容"""
        try:
            config = espanso.get_app_config(file_name)
            if config is not None:
                return {'success': True, 'config': config}
            return {'success': False, 'error': '文件不存在'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_app_config(self, file_name: str, config: Dict[str, Any]) -> Dict[str, Any]:
        """保存应用配置"""
        try:
            if espanso.save_app_config(file_name, config):
                self._on_data_changed()
                return {'success': True, 'message': '应用配置已保存'}
            return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def create_app_config(self, file_name: str) -> Dict[str, Any]:
        """新建应用配置"""
        try:
            file_name = espanso.normalize_yaml_file_name(file_name, default_suffix=True)
            if espanso.create_app_config(file_name):
                self._on_data_changed()
                return {'success': True, 'message': f'已创建 {file_name}', 'file_name': file_name}
            return {'success': False, 'error': '文件已存在或创建失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def delete_app_config(self, file_name: str) -> Dict[str, Any]:
        """删除应用配置"""
        try:
            file_name = espanso.normalize_yaml_file_name(file_name)
            if file_name.casefold() in ('default.yml', 'default.yaml'):
                return {'success': False, 'error': '不能删除默认配置'}
            if espanso.delete_app_config(file_name):
                self._on_data_changed()
                return {'success': True, 'message': f'已删除 {file_name}'}
            return {'success': False, 'error': '文件不存在或删除失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_match_files(self) -> Dict[str, Any]:
        """获取 match 目录下的所有文件（用于 extra_includes 选择器）"""
        try:
            files = espanso.get_match_files()
            return {'success': True, 'files': files}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def preview_scope(self, file_name=''):
        try:
            return {'success': True, 'files': espanso.preview_scope(file_name)}
        except Exception as exc:
            return {'success': False, 'error': str(exc)}

    def get_match_file_list(self) -> Dict[str, Any]:
        """获取 match 文件列表（含自动加载标志）"""
        try:
            files = espanso.get_match_file_list()
            return {'success': True, 'files': files}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 包管理 ====================

    def get_installed_packages(self) -> Dict[str, Any]:
        """获取已安装的 espanso 包列表"""
        try:
            return {'success': True, 'packages': packages.list_packages()}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def install_package(self, data: dict) -> Dict[str, Any]:
        """安装 espanso 包（Hub 或外部 git 仓库）"""
        try:
            name = (data.get('name') or '').strip()
            if not name:
                return {'success': False, 'error': '包名不能为空'}
            success, message = packages.install_package(
                name,
                version=(data.get('version') or '').strip() or None,
                force=bool(data.get('force')),
                external=bool(data.get('external')),
                git_url=(data.get('git_url') or '').strip() or None,
                git_branch=(data.get('git_branch') or '').strip() or None,
                use_native_git=bool(data.get('use_native_git')),
            )
            if success:
                self._on_data_changed()
            return {'success': success, 'message': message if success else None,
                    'error': None if success else message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def uninstall_package(self, name: Optional[str]) -> Dict[str, Any]:
        """卸载 espanso 包"""
        try:
            success, message = packages.uninstall_package(name)
            if success:
                self._on_data_changed()
            return {'success': success, 'message': message if success else None,
                    'error': None if success else message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def update_package(self, name: Optional[str]) -> Dict[str, Any]:
        """更新 espanso 包（name 可为 all）"""
        try:
            success, message = packages.update_package(name)
            if success:
                self._on_data_changed()
            return {'success': success, 'message': message if success else None,
                    'error': None if success else message}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_hub_packages(self, force_refresh: bool = False) -> Dict[str, Any]:
        """获取 Espanso Hub 包索引（与 espanso CLI 共享缓存）"""
        try:
            success, result = packages.get_hub_packages(force_refresh)
            if success:
                return {'success': True, 'packages': result}
            return {'success': False, 'error': result}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def open_packages_directory(self) -> Dict[str, Any]:
        """在文件管理器中打开包目录"""
        try:
            if system.open_directory(packages.get_packages_dir()):
                return {'success': True, 'message': '已打开包目录'}
            return {'success': False, 'error': '打开目录失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    # ==================== 日志查看 ====================

    def get_espanso_log(self, max_lines: int = 500) -> Dict[str, Any]:
        """读取 espanso 运行日志（runtime/espanso.log 末尾若干行）"""
        try:
            success, content, log_path = system.get_espanso_log(max_lines=max_lines)
            return {'success': success,
                    'content': content if success else None,
                    'path': log_path,
                    'error': None if success else content}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def open_log_directory(self) -> Dict[str, Any]:
        """打开日志所在目录"""
        try:
            runtime_dir = system.get_espanso_runtime_dir()
            if runtime_dir and system.open_directory(runtime_dir):
                return {'success': True, 'message': '已打开日志目录'}
            return {'success': False, 'error': '打开目录失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def detect_previous_window(self) -> Dict[str, Any]:
        """检测 Amber 之前的活动窗口（标题/窗口类/可执行文件），用于填写应用过滤。

        这是 espanso 文档中 #detect# 的 GUI 等价物。仅支持 Windows。
        """
        try:
            return system.get_previous_window_info()
        except Exception as e:
            return {'success': False, 'error': str(e)}



    def restart_auto_sync(self) -> Dict[str, Any]:
        """重启自动同步定时器（设置变更后调用）"""
        try:
            auto_sync.restart()
            return {'success': True, 'message': '自动同步已更新'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_espanso_option(self, key: str) -> Dict[str, Any]:
        """获取 espanso default.yml 中的选项"""
        try:
            # stats_enabled 是嵌套的: stats: { enabled: true }
            if key == 'stats_enabled':
                stats = espanso.get_espanso_option('stats')
                value = stats.get('enabled', False) if isinstance(stats, dict) else False
            else:
                value = espanso.get_espanso_option(key)
            print(f"[API] get_espanso_option: key={key}, value={value!r}, type={type(value).__name__}")
            return {'success': True, 'value': value}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def set_espanso_option(self, data: dict) -> Dict[str, Any]:
        """设置 espanso default.yml 中的选项"""
        try:
            key = data.get('key')
            value = data.get('value')
            if not isinstance(key, str) or not key.strip():
                return {'success': False, 'error': '配置键不能为空'}
            key = key.strip()
            print(f"[API] set_espanso_option: key={key}, value={value!r}, type={type(value).__name__}")
            if espanso.set_espanso_option(key, value):
                self._on_data_changed()
                return {'success': True, 'message': '设置已保存'}
            return {'success': False, 'error': '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def set_stats_enabled(self, enabled) -> Dict[str, Any]:
        """专用接口：设置 espanso 统计开关（避免 pywebview 传 dict 的问题）"""
        try:
            # pywebview 会把 JS 布尔值序列化为 None，前端改传 'yes'/'no' 字符串；
            # 同时兼容直接传入的 Python bool
            if isinstance(enabled, str):
                enabled = enabled.strip().lower() in ('yes', 'true', '1', 'on')
            if enabled is None:
                enabled = False
            with espanso._yaml_access_lock:
                stats = espanso.get_espanso_option('stats') or {}
                if not isinstance(stats, dict):
                    raise ValueError('stats 配置应为对象')
                result = espanso.set_espanso_option('stats', {**stats, 'enabled': bool(enabled)})
            if result:
                self._on_data_changed()
            print(f"[API] set_stats_enabled: enabled={enabled}, result={result}")
            return {'success': result, 'message': '设置已保存' if result else '保存失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_sync_history(self) -> Dict[str, Any]:
        """获取同步历史记录"""
        try:
            history = sync_events.get_sync_history()
            return {'success': True, 'history': history}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def get_git_commit_history(self, max_count: int = 30) -> Dict[str, Any]:
        """获取 Git 提交历史"""
        try:
            commits = git_sync.get_commit_history(max_count)
            return {'success': True, 'commits': commits}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def restore_git_commit(self, sha: str) -> Dict[str, Any]:
        """恢复到指定的 Git 提交"""
        try:
            success, msg = sync_events.restore_locally(git_sync.restore_to_commit, sha)
            if success:
                self._after_local_restore()
                return {'success': True, 'message': msg}
            return {'success': False, 'error': msg}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def open_backup_folder(self) -> Dict[str, Any]:
        """打开备份文件所在目录"""
        try:
            backup_dir = str(backup.get_backup_dir())
            if system.open_directory(backup_dir):
                return {'success': True, 'message': '已打开备份目录'}
            return {'success': False, 'error': '打开目录失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}
