import os
import os.path
import hashlib
import tempfile
import threading
from copy import deepcopy
from functools import wraps
from pathlib import Path
import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode
from typing import List, Dict, Any, Optional
from helper import store  # 导入新的存储模块
from helper import espanso_yaml, edit_history


from datetime import datetime

YAML_SUFFIXES = {'.yml', '.yaml'}
_yaml_access_lock = threading.RLock()
MANAGED_MATCH_KEYS = {
    'trigger', 'triggers', 'regex',
    'replace', 'html', 'markdown', 'image_path', 'form', 'form_fields', 'paragraph',
    'vars', 'label', 'comment', 'word', 'left_word', 'right_word',
    'propagate_case', 'uppercase_style', 'force_mode', 'search_terms',
    'filter_title', 'filter_exec', 'filter_class',
}
MANAGED_APP_CONFIG_KEYS = {
    'filter_title', 'filter_exec', 'filter_class', 'enable',
    'extra_includes', 'extra_excludes', 'backend', 'paste_shortcut',
    'inject_delay', 'key_delay', 'clipboard_threshold', 'pre_paste_delay',
}


def synchronized_yaml_access(func):
    """Serialize in-process YAML read-modify-write transactions."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        with _yaml_access_lock:
            return func(*args, **kwargs)

    return wrapper


def get_espanso_dir() -> Optional[str]:
    """获取 espanso 的安装目录"""
    # 在Windows上，Espanso通常安装在用户目录下
    # 或者通过环境变量可以找到
    possible_paths = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Espanso"),
        os.path.expandvars(r"%LOCALAPPDATA%\espanso"),
        os.path.expandvars(r"%PROGRAMFILES%\espanso"),
        os.path.expandvars(r"%APPDATA%\espanso"),
    ]

    for path in possible_paths:
        if os.path.exists(path):
            return path

    # 如果找不到，返回None
    return None


def get_espanso_conf_dir() -> str:
    """获取espanso 的配置目录"""
    return os.path.expandvars(r"%APPDATA%\espanso")


def get_espanso_match_dir() -> Path:
    """获取espanso的match配置目录"""
    return Path(get_espanso_conf_dir()) / "match"


def normalize_yaml_file_name(file_name: str, default_suffix: bool = False) -> str:
    """校验顶层 Espanso YAML 文件名并返回规范化名称。"""
    if not isinstance(file_name, str) or not file_name.strip():
        raise ValueError("文件名不能为空")
    name = file_name.strip()
    if default_suffix and Path(name).suffix.lower() not in YAML_SUFFIXES:
        name += '.yml'

    path = Path(name)
    if path.is_absolute() or path.drive or path.name != name or name in ('.', '..'):
        raise ValueError("文件名不合法")
    if path.suffix.lower() not in YAML_SUFFIXES:
        raise ValueError("仅支持 .yml 或 .yaml 文件")
    if any(ord(char) < 32 or char in '<>:"/\\|?*' for char in name):
        raise ValueError("文件名包含非法字符")
    reserved = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
    if path.stem.rstrip(' .').upper() in reserved or name.endswith((' ', '.')):
        raise ValueError("文件名是 Windows 保留名称")
    return name


def resolve_match_file(file_name: str, must_exist: bool = False) -> Path:
    """将顶层 match 文件限制在 Espanso match 目录内。"""
    name = normalize_yaml_file_name(file_name)
    root = get_espanso_match_dir().resolve()
    candidate = (root / name).resolve()
    if candidate.parent != root:
        raise ValueError("文件路径超出 match 目录")
    if must_exist and not candidate.is_file():
        raise FileNotFoundError("文件不存在")
    return candidate


def resolve_app_config_file(file_name: str, must_exist: bool = False) -> Path:
    """将应用配置文件限制在 Espanso config 目录内。"""
    name = normalize_yaml_file_name(file_name)
    root = get_espanso_config_subdir().resolve()
    candidate = (root / name).resolve()
    if candidate.parent != root:
        raise ValueError("文件路径超出 config 目录")
    if must_exist and not candidate.is_file():
        raise FileNotFoundError("文件不存在")
    return candidate


def _iter_yaml_files(directory: Path, recursive: bool = False):
    iterator = directory.rglob('*') if recursive else directory.iterdir()
    return sorted(
        (path for path in iterator if path.is_file() and path.suffix.lower() in YAML_SUFFIXES),
        key=lambda path: str(path).casefold(),
    )


def _atomic_write_text(file_path: Path, content: str) -> None:
    edit_history.track(file_path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', newline='', delete=False,
            dir=file_path.parent, prefix=f'.{file_path.name}.', suffix='.tmp',
        ) as temp_file:
            temp_file.write(content)
            temp_file.flush()
            os.fsync(temp_file.fileno())
            temp_name = temp_file.name
        os.replace(temp_name, file_path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def _generate_unique_trigger_id(file_name: str, match_obj: Dict[str, Any], seen_ids_map: Dict[str, int]) -> str:
    """
    根据文件名和match对象生成唯一Trigger ID。
    如果Trigger关键词重复，会添加后缀。
    """
    trigger_keyword = ''
    if 'trigger' in match_obj: # 对于 text trigger
        trigger_keyword = match_obj['trigger']
    elif 'regex' in match_obj: # 对于 regex trigger
        trigger_keyword = match_obj['regex']
    elif 'form' in match_obj: # 对于 form trigger，使用 form 字段或 label
        trigger_keyword = match_obj.get('form', match_obj.get('label', 'FORM_TRIGGER'))
    elif 'vars' in match_obj: # 对于 dynamic/script trigger
        vars_list = match_obj.get('vars', [])
        if vars_list and isinstance(vars_list, list):
            first_var = vars_list[0]
            if isinstance(first_var, dict) and first_var.get('type') == 'shell':
                params = first_var.get('params') or {}
                trigger_keyword = params.get('cmd', 'SHELL_TRIGGER') if isinstance(params, dict) else 'SHELL_TRIGGER'
            elif isinstance(first_var, dict) and first_var.get('type') == 'form':
                 params = first_var.get('params') or {}
                 trigger_keyword = params.get('layout', 'FORM_VAR_TRIGGER') if isinstance(params, dict) else 'FORM_VAR_TRIGGER'
            else:
                trigger_keyword = match_obj.get('replace', 'DYNAMIC_TRIGGER')
        else:
             trigger_keyword = match_obj.get('replace', 'DYNAMIC_TRIGGER')
    else:
        trigger_keyword = match_obj.get('replace', 'UNKNOWN_TRIGGER')

    # 清理并截断关键词，避免过长或非法字符影响ID
    trigger_keyword = str(trigger_keyword).strip()
    if not trigger_keyword:
        trigger_keyword = 'EMPTY_KEYWORD'
    # 替换可能导致路径问题的字符，并限制长度
    trigger_keyword = trigger_keyword.replace(':', '_').replace('/', '_').replace('\\', '_')
    if len(trigger_keyword) > 100: # 限制ID长度，避免文件系统或UI显示问题
        trigger_keyword = trigger_keyword[:97] + '...'

    base_id = f"{file_name}:{trigger_keyword}"

    # 处理同一文件内重复关键词的情况
    candidate = base_id
    suffix = 1
    while candidate in seen_ids_map:
        suffix += 1
        candidate = f"{base_id}_{suffix}"
    seen_ids_map[candidate] = 1
    return candidate


def validate_matches(data):
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError('YAML 顶层必须是对象')
    if 'matches' in data and data['matches'] is None:
        data['matches'] = []
    matches = data.get('matches', [])
    if not isinstance(matches, list):
        raise ValueError('matches 必须是数组')
    for i, match in enumerate(matches):
        field = f'matches[{i}]'
        if not isinstance(match, dict):
            raise ValueError(f'{field} 必须是对象')
        for key in ('trigger', 'regex', 'replace', 'markdown', 'html', 'image_path', 'form', 'label'):
            if match.get(key) is not None and not isinstance(match[key], str):
                raise ValueError(f'{field}.{key} 必须是文本')
        for key in ('triggers', 'search_terms', 'vars'):
            values = match.get(key)
            expected = dict if key == 'vars' else str
            if values is not None and (not isinstance(values, list) or any(not isinstance(v, expected) for v in values)):
                raise ValueError(f'{field}.{key} 必须是{"对象" if key == "vars" else "文本"}数组')
        if match.get('form_fields') is not None and not isinstance(match['form_fields'], dict):
            raise ValueError(f'{field}.form_fields 必须是对象')
    return data


def parse_document(content: str):
    try:
        return validate_matches(espanso_yaml.load(content))
    except yaml.YAMLError as error:
        mark = getattr(error, 'problem_mark', None)
        location = f'第 {mark.line + 1} 行，第 {mark.column + 1} 列' if mark else ''
        raise ValueError(f'YAML 语法错误 {location} {getattr(error, "problem", "")}') from error
    except ValueError as error:
        root = yaml.compose(content)
        if isinstance(root, MappingNode):
            for key, value in root.value:
                if key.value == 'matches':
                    if isinstance(value, SequenceNode) and str(error).startswith('matches['):
                        value = value.value[int(str(error).split('[')[1].split(']')[0])]
                    raise ValueError(f'第 {value.start_mark.line + 1} 行 {error}') from error
        raise


def load_yaml_file(file_path: Path) -> Optional[Dict[str, Any]]:
    try:
        return parse_document(file_path.read_text(encoding='utf-8'))
    except Exception as e:
        print(f"加载文件失败 {file_path}: {e}")
        return None


def get_config_files() -> List[str]:
    """获取所有配置文件名"""
    match_dir = get_espanso_match_dir()
    if not match_dir.exists():
        return []
    
    return [f.name for f in _iter_yaml_files(match_dir)]


def read_config_file(file_name: str) -> Optional[str]:
    """读取配置文件原始内容"""
    try:
        file_path = resolve_match_file(file_name, must_exist=True)
    except (ValueError, FileNotFoundError):
        return None
    
    if not file_path.exists():
        return None
        
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        print(f"读取文件失败 {file_name}: {e}")
        return None


def trigger_text(match):
    if 'regex' in match:
        return match['regex'] or ''
    if 'triggers' in match:
        return (match['triggers'] or [''])[0]
    return match.get('trigger') or ''


def _preserve_legacy_star(key, before, after):
    # Resolve a name-based star only when a rename would change its value.
    old, new = trigger_text(before), trigger_text(after)
    if old != new:
        starred = store.get_trigger_star(key, old)
        if starred != store.get_trigger_star(key, new):
            store.require_saved(store.set_trigger_star(key, starred))


@synchronized_yaml_access
def save_config_file_content(file_name: str, content: str) -> bool:
    """保存配置文件原始内容"""
    try:
        file_path = resolve_match_file(file_name, must_exist=True)
        # 验证YAML格式
        new_matches = parse_document(content).get('matches', [])
        previous = load_yaml_file(file_path) or {}
        old_matches = previous.get('matches') or []
        old_ids = _get_match_ids(file_name, old_matches)
        new_ids = _get_match_ids(file_name, new_matches)
        index_map = {}
        used = set()
        # First preserve exact nodes across reordering, then unambiguous edits.
        for old_index in old_ids:
            candidate = next((i for i in new_ids if i not in used and old_matches[old_index] == new_matches[i]), None)
            if candidate is not None:
                index_map[old_index] = candidate
                used.add(candidate)
        for old_index in old_ids.keys() - index_map.keys():
            candidates = [i for i in new_ids if i not in used
                          and espanso_yaml._identity(old_matches[old_index]) is not None
                          and espanso_yaml._identity(old_matches[old_index]) == espanso_yaml._identity(new_matches[i])]
            if len(candidates) == 1:
                index_map[old_index] = candidates[0]
                used.add(candidates[0])
        for old_index in old_ids.keys() - index_map.keys():
            old_content = {k: v for k, v in old_matches[old_index].items() if k not in ('trigger', 'triggers', 'regex')}
            candidates = [i for i in new_ids if i not in used and old_content ==
                          {k: v for k, v in new_matches[i].items() if k not in ('trigger', 'triggers', 'regex')}]
            if old_content and len(candidates) == 1:
                index_map[old_index] = candidates[0]
                used.add(candidates[0])
        old_remaining = old_ids.keys() - index_map.keys()
        new_remaining = new_ids.keys() - used
        if len(old_remaining) == len(new_remaining) == 1 and old_remaining == new_remaining:
            index = next(iter(old_remaining))
            index_map[index] = index
        _atomic_write_text(file_path, content)
        # Capture new metadata in the same undo entry, before a workspace refresh.
        store.begin_batch()
        try:
            for old_index, new_index in index_map.items():
                _preserve_legacy_star(old_ids[old_index], old_matches[old_index], new_matches[new_index])
            store.remap_trigger_ids(_metadata_remap_for_survivors(old_ids, new_ids, index_map),
                                    removed_ids=[old_ids[i] for i in old_ids.keys() - index_map.keys()])
            for index in new_ids.keys() - set(index_map.values()):
                _init_metadata(new_ids[index], {})
        finally:
            store.end_batch()
        return True
    except yaml.YAMLError as e:
        print(f"YAML格式错误: {e}")
        return False
    except Exception as e:
        print(f"保存文件失败 {file_name}: {e}")
        return False


def get_espanso_conf(recursive: bool = False) -> List[Dict[str, Any]]:
    """获取espanso 的所有配置文件"""
    match_dir = get_espanso_match_dir()

    if not match_dir.exists():
        print(f"Match目录不存在: {match_dir}")
        return []

    configs = []
    for file_path in _iter_yaml_files(match_dir, recursive=recursive):
        try:
            content = file_path.read_text(encoding='utf-8')
            data = parse_document(content)
        except (OSError, ValueError) as error:
            print(f"加载文件失败 {file_path}: {error}")
            continue
        if data:
            data['_revision'] = hashlib.sha256(content.encode()).hexdigest()
            data['_lines'] = get_trigger_line_numbers(str(file_path), content)
            # 添加文件路径信息，方便后续编辑
            data['_file_path'] = str(file_path)
            data['_file_name'] = file_path.relative_to(match_dir).as_posix()
            configs.append(data)

    return configs


def get_trigger_line_numbers(file_path: str, content: str = None) -> Dict[int, int]:
    """
    获取YAML文件中每个match的起始行号
    返回: {match_index: line_number}
    """
    try:
        document = yaml.compose(content if content is not None else Path(file_path).read_text(encoding='utf-8'))

        if not isinstance(document, MappingNode):
            return {}

        matches_node = None
        for key_node, value_node in document.value:
            if isinstance(key_node, ScalarNode) and key_node.value == 'matches':
                matches_node = value_node

        if not isinstance(matches_node, SequenceNode):
            return {}

        return {
            index: match_node.start_mark.line + 1
            for index, match_node in enumerate(matches_node.value)
        }
    except Exception as e:
        print(f"获取行号失败 {file_path}: {e}")
        return {}


def parse_triggers(configs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    从配置文件中解析所有的triggers
    返回格式: [
        {
            'id': 'unique_id',
            'trigger': '触发词',
            'replace': '替换文本',
            'type': 'text|regex|script',
            'tags': ['tag1', 'tag2'],  # 从标签配置读取
            'file_path': '来源文件路径',
            'file_name': '来源文件名',
            'line_number': 123  # YAML文件中的行号
        },
        ...
    ]
    """
    triggers = []
    # 用于跟踪每个文件内触发词的出现次数，以处理重复ID
    file_trigger_counts: Dict[str, Dict[str, int]] = {}

    for config in configs:
        file_path = config.get('_file_path', '')
        file_name = config.get('_file_name', 'unknown.yml')

        if file_name not in file_trigger_counts:
            file_trigger_counts[file_name] = {}

        # 获取这个文件的行号映射
        line_numbers = config.get('_lines')
        if line_numbers is None:
            line_numbers = get_trigger_line_numbers(file_path) if file_path else {}

        # 解析matches
        matches = config.get('matches', [])
        if not matches:
            continue

        for match_index, match in enumerate(matches):
            if not isinstance(match, dict):
                continue

            # 生成trigger ID
            current_trigger_id = _generate_unique_trigger_id(file_name, match, file_trigger_counts[file_name])

            # 判断触发方式
            trigger_mode = 'single'
            trigger_value = ''
            triggers_list = []
            regex_value = ''

            if 'regex' in match:
                trigger_mode = 'regex'
                regex_value = match['regex']
                trigger_value = regex_value  # 用于列表显示
            elif 'triggers' in match:
                trigger_mode = 'multiple'
                triggers_list = match['triggers'] or []
                trigger_value = triggers_list[0] if triggers_list else ''
            elif 'trigger' in match:
                trigger_mode = 'single'
                trigger_value = match['trigger']

            # 判断输出类型
            output_type = 'replace'
            if 'form' in match and isinstance(match['form'], str):
                output_type = 'form'
            elif 'html' in match:
                output_type = 'html'
            elif 'markdown' in match:
                output_type = 'markdown'
            elif 'image_path' in match:
                output_type = 'image'

            # 获取输出内容
            replace_content = match.get('replace') or ''
            html_content = match.get('html') or ''
            markdown_content = match.get('markdown') or ''
            image_path = match.get('image_path') or ''
            form_layout = match.get('form', '') if output_type == 'form' else ''
            form_fields = match.get('form_fields', {})

            # 获取变量列表（原样保留）
            raw_vars = match.get('vars') or []

            # 简化类型标签（用于列表展示）
            display_type = output_type
            if output_type == 'replace':
                if raw_vars:
                    var_types = [v.get('type', '') for v in raw_vars if isinstance(v, dict)]
                    if 'shell' in var_types:
                        display_type = 'shell'
                    elif 'date' in var_types or 'random' in var_types or 'choice' in var_types:
                        display_type = 'dynamic'
                    else:
                        display_type = 'dynamic' if var_types else 'text'
                else:
                    display_type = 'text'

            # 构建 trigger 数据
            trigger_data = {
                'id': current_trigger_id,
                'revision': config.get('_revision', ''),
                'starred': store.get_trigger_star(current_trigger_id, trigger_value),
                # 触发方式
                'trigger': trigger_value,
                'triggers': triggers_list,
                'regex': regex_value,
                'triggerMode': trigger_mode,
                # 输出类型
                'outputType': output_type,
                'replace': replace_content,
                'html': html_content,
                'markdown': markdown_content,
                'image_path': image_path,
                'form_layout': form_layout,
                'form_fields': form_fields,
                'paragraph': match.get('paragraph', False),
                # 变量
                'vars': raw_vars,
                # 高级选项
                'label': match.get('label', ''),
                'word': match.get('word', False),
                'left_word': match.get('left_word', False),
                'right_word': match.get('right_word', False),
                'propagate_case': match.get('propagate_case', False),
                'uppercase_style': match.get('uppercase_style', ''),
                'force_mode': match.get('force_mode', ''),
                'search_terms': match.get('search_terms', []),
                'comment': match.get('comment', ''),
                # 应用过滤字段
                'filter_title': match.get('filter_title', ''),
                'filter_exec': match.get('filter_exec', ''),
                'filter_class': match.get('filter_class', ''),
                # 简化类型标签
                'type': display_type,
                # 元信息
                'tags': [],
                'file_path': file_path,
                'file_name': file_name,
                'line_number': line_numbers.get(match_index, 0),
                'editor_mode': store.get_trigger_editor_mode(current_trigger_id),
            }

            # 从存储配置中读取该trigger的标签
            tag_objects = store.get_trigger_tag_objects(current_trigger_id)
            trigger_data['tags'] = [tag['name'] for tag in tag_objects]
            trigger_data['tag_ids'] = [tag['id'] for tag in tag_objects]

            # 从存储配置中读取该trigger的时间信息（没有则自动补上）
            times = store.get_trigger_times(current_trigger_id)
            if not times.get('created_at'):
                now = datetime.now().isoformat()
                store.set_trigger_times(current_trigger_id, created_at=now, updated_at=now)
                times = {'created_at': now, 'updated_at': now}
            trigger_data['created_at'] = times['created_at']
            trigger_data['updated_at'] = times['updated_at']

            triggers.append(trigger_data)

    return triggers


def get_all_triggers() -> List[Dict[str, Any]]:
    """获取所有的triggers（便捷方法）"""
    return read_trigger_rows(get_espanso_conf())


def read_trigger_rows(configs):
    # 批量模式：解析过程中的多次 store 写入合并为一次
    store.begin_batch()
    try:
        triggers = parse_triggers(configs)
        migrate_triggers_without_tags(triggers)
    finally:
        store.end_batch()

    return triggers


def migrate_triggers_without_tags(triggers: List[Dict[str, Any]]) -> None:
    """
    为没有标签的触发词自动添加默认标签
    这是一个迁移函数，用于处理旧数据
    """
    default_tag_id = store.get_default_tag_id()
    default_tag = store.get_tag_by_id(default_tag_id)
    migrated_count = 0

    for trigger in triggers:
        # 如果触发词没有标签，添加默认标签
        if not store.has_trigger_tags(trigger['id']):
            trigger_id = trigger['id']
            store.set_trigger_tags(trigger_id, [default_tag_id])

            # 同时更新内存中的trigger对象
            trigger['tag_ids'] = [default_tag_id]
            trigger['tags'] = [default_tag['name']] if default_tag else ['默认']

            migrated_count += 1

    if migrated_count > 0:
        print(f"自动为 {migrated_count} 个触发词添加了默认标签")


def extract_tags_from_triggers(triggers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    从标签配置中获取所有标签（带统计信息）
    不再从triggers中提取，而是从独立的标签配置文件读取
    """
    return store.get_tag_statistics()


def assign_color_to_tag(tag_name: str) -> str:
    """为tag分配颜色"""
    # 简单的颜色分配策略
    colors = ['red', 'green', 'blue', 'yellow', 'purple', 'cyan', 'pink', 'orange']
    # 使用tag名称的哈希值来确定颜色
    color_index = hash(tag_name) % len(colors)
    return colors[color_index]


# ==================== YAML写入功能 ====================

@synchronized_yaml_access
def save_yaml_file(file_path: Path, data: Dict[str, Any]) -> bool:
    """保存数据到YAML文件"""
    try:
        original = file_path.read_text(encoding='utf-8') if file_path.exists() else ''
        content = espanso_yaml.dump_preserving_style(data, original)
        if parse_document(content) != data:
            raise ValueError('写入后 YAML 内容与预期不符，请检查锚点、别名或字段类型')
        _atomic_write_text(file_path, content)
        return True
    except Exception as e:
        print(f"保存文件失败 {file_path}: {e}")
        return False


@synchronized_yaml_access
def get_or_create_config_file(file_name: str = "base.yml") -> Path:
    """
    获取或创建配置文件
    如果文件不存在，创建一个基础结构
    """
    file_name = normalize_yaml_file_name(file_name, default_suffix=True)
    match_dir = get_espanso_match_dir()

    # 确保match目录存在
    if not match_dir.exists():
        match_dir.mkdir(parents=True, exist_ok=True)

    file_path = resolve_match_file(file_name)

    # 如果文件不存在，创建基础结构
    if not file_path.exists():
        basic_structure = {
            'matches': []
        }
        if not save_yaml_file(file_path, basic_structure):
            raise OSError('无法创建配置文件')

    return file_path


@synchronized_yaml_access
def create_trigger(trigger_data: Dict[str, Any], file_name: str = "base.yml", *, additional=(), overwrite_ids=()) -> bool:
    """
    创建新的trigger（支持完整的 espanso 数据结构）

    trigger_data 格式:
        triggerMode: 'single' | 'multiple' | 'regex'
        trigger: str            # 单触发词
        triggers: list[str]     # 多触发词
        regex: str              # 正则
        outputType: 'replace' | 'html' | 'markdown' | 'form' | 'image'
        replace: str
        html: str
        markdown: str
        image_path: str
        form_layout: str
        form_fields: dict
        paragraph: bool
        vars: list[dict]        # 变量列表
        label: str
        word: bool
        left_word: bool
        right_word: bool
        propagate_case: bool
        uppercase_style: str
        force_mode: str
        search_terms: list[str]
        comment: str
        tag_ids: list[str]
        editor_mode: str
    """
    try:
        target = normalize_yaml_file_name(file_name, default_suffix=True)
        _rewrite_matches(set(overwrite_ids), target, [trigger_data, *additional])
        return True
    except Exception as exc:
        print(f'创建触发词失败: {exc}')
        return False


def _init_metadata(new_id, trigger_data):
    tag_ids = [tag_id for tag_id in trigger_data.get('tag_ids', []) if store.get_tag_by_id(tag_id)]
    if not tag_ids:
        for tag_name in trigger_data.get('tags', []) or []:
            if isinstance(tag_name, str) and tag_name.strip():
                tag_ids.append(store.create_tag(tag_name.strip())['id'])
    store.require_saved(store.set_trigger_tags(new_id, tag_ids or [store.get_default_tag_id()]))
    if 'editor_mode' in trigger_data:
        store.require_saved(store.set_trigger_editor_mode(new_id, trigger_data['editor_mode']))
    store.require_saved(store.set_trigger_star(new_id, bool(trigger_data.get('starred'))))
    now = datetime.now().isoformat()
    store.require_saved(store.set_trigger_times(new_id, created_at=now, updated_at=now))


def _build_match_obj(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    从前端数据构建 espanso YAML match 对象
    """
    raw_match = data.get('_raw_match')
    if isinstance(raw_match, dict):
        return deepcopy(raw_match)
    match_obj = {}

    # === 触发方式 ===
    trigger_mode = data.get('triggerMode', 'single')
    if trigger_mode == 'multiple' and data.get('triggers'):
        match_obj['triggers'] = data['triggers']
    elif trigger_mode == 'regex' and data.get('regex'):
        match_obj['regex'] = data['regex']
    elif data.get('trigger'):
        match_obj['trigger'] = data['trigger']

    # === 输出类型 ===
    output_type = data.get('outputType', 'replace')
    if output_type == 'form':
        if data.get('form_layout'):
            match_obj['form'] = data['form_layout']
        if data.get('form_fields'):
            # 清理 GUI 临时字段
            clean_fields = {}
            for fname, fdef in data['form_fields'].items():
                if isinstance(fdef, dict):
                    clean_fields[fname] = {k: v for k, v in fdef.items() if not k.startswith('_')}
                else:
                    clean_fields[fname] = fdef
            if clean_fields:
                match_obj['form_fields'] = clean_fields
    elif output_type == 'html':
        match_obj['html'] = data.get('html', '')
    elif output_type == 'markdown':
        match_obj['markdown'] = data.get('markdown', '')
        if data.get('paragraph'):
            match_obj['paragraph'] = True
    elif output_type == 'image':
        match_obj['image_path'] = data.get('image_path', '')
    else:
        # replace（默认）
        match_obj['replace'] = data.get('replace', '')

    # === 变量 ===
    raw_vars = data.get('vars', [])
    if raw_vars:
        clean_vars = []
        for v in raw_vars:
            if not isinstance(v, dict) or not v.get('name') or not v.get('type'):
                continue
            var_obj = {
                key: deepcopy(value)
                for key, value in v.items()
                if not key.startswith('_') and key != 'params'
            }
            params = {
                key: deepcopy(value)
                for key, value in (v.get('params') or {}).items()
                if not key.startswith('_')
            }
            if params:
                var_obj['params'] = params
            clean_vars.append(var_obj)
        if clean_vars:
            match_obj['vars'] = clean_vars

    # === 高级选项（只写入非默认值）===
    if data.get('label'):
        match_obj['label'] = data['label']
    if data.get('comment'):
        match_obj['comment'] = data['comment']
    if data.get('word'):
        match_obj['word'] = True
    if data.get('left_word'):
        match_obj['left_word'] = True
    if data.get('right_word'):
        match_obj['right_word'] = True
    if data.get('propagate_case'):
        match_obj['propagate_case'] = True
        if data.get('uppercase_style'):
            match_obj['uppercase_style'] = data['uppercase_style']
    if data.get('force_mode'):
        match_obj['force_mode'] = data['force_mode']
    if data.get('search_terms'):
        match_obj['search_terms'] = data['search_terms']

    if any(data.get(key) for key in ('filter_title', 'filter_exec', 'filter_class')):
        raise ValueError('Espanso 不支持触发词级应用过滤，请改用应用配置并清除无效字段')

    return match_obj


def _get_match_ids(file_name: str, matches: List[Any]) -> Dict[int, str]:
    """返回 match 索引到稳定展示 ID 的映射。"""
    counts: Dict[str, int] = {}
    result: Dict[int, str] = {}
    for index, match_obj in enumerate(matches):
        if isinstance(match_obj, dict):
            result[index] = _generate_unique_trigger_id(file_name, match_obj, counts)
    return result


def get_match_object(trigger_full_id: str) -> Optional[Dict[str, Any]]:
    """按 Amber ID 获取原始 Espanso match 节点的副本。"""
    try:
        file_name = normalize_yaml_file_name(trigger_full_id.split(':', 1)[0])
        data = load_yaml_file(resolve_match_file(file_name, must_exist=True))
        if not data or not isinstance(data.get('matches'), list):
            return None
        ids = _get_match_ids(file_name, data['matches'])
        for index, current_id in ids.items():
            if current_id == trigger_full_id:
                return deepcopy(data['matches'][index])
    except (ValueError, FileNotFoundError):
        return None
    return None


def _metadata_remap_for_survivors(
    old_ids: Dict[int, str], new_ids: Dict[int, str], index_map: Dict[int, int]
) -> Dict[str, str]:
    return {
        old_ids[old_index]: new_ids[new_index]
        for old_index, new_index in index_map.items()
        if old_index in old_ids and new_index in new_ids
    }


@synchronized_yaml_access
def batch_mutate_triggers(trigger_ids: List[str], target_file: Optional[str] = None) -> Dict[str, Any]:
    """Resolve IDs against one snapshot, preserving source order and alias metadata."""
    try:
        if target_file is not None:
            target_file = normalize_yaml_file_name(target_file, default_suffix=True)
        count = _rewrite_matches(set(trigger_ids), target_file)
        return {'success': True, 'count': count, 'error': ''}
    except Exception as exc:
        return {'success': False, 'count': 0, 'error': str(exc)}


def _rewrite_matches(selected, target=None, incoming=None):
    """Compute the complete plan before writing. API edit_history guards rollback."""
    # Resolve the on-disk spelling before keying the plan and its metadata.
    if target is not None:
        target = resolve_match_file(target).name
    moving = incoming is None and target is not None
    files = {}
    retained = {}
    removed = {}
    pending = set(selected)
    for name in sorted({key.split(':', 1)[0] for key in selected}):
        source = resolve_match_file(name, must_exist=True)
        if source.name != name:
            raise ValueError('源文件名已变化，请刷新后重新选择')
        doc = load_yaml_file(source)
        if doc is None or 'matches' not in doc:
            raise ValueError(f'配置文件无效: {name}')
        previous = doc['matches']
        ids = _get_match_ids(name, previous)
        keep = []
        for i, key in ids.items():
            if key in pending:
                pending.remove(key)
                if not moving or name != target:
                    removed[key] = previous[i]
                    continue
            keep.append(i)
        if len(keep) != len(previous):
            files[name] = doc
            doc['matches'] = [previous[i] for i in keep]
            retained[name] = [ids[i] for i in keep]
    if pending:
        raise ValueError('部分触发词已变化，请刷新列表后重试')
    if not removed and not incoming:
        return 0
    if target is not None:
        if target not in files:
            path = resolve_match_file(target)
            doc = load_yaml_file(path) if path.exists() else {}
            if doc is None:
                raise ValueError('目标文件无效')
            files[target] = doc
            retained[target] = list(_get_match_ids(target, doc.setdefault('matches', [])).values())
        if moving:
            files[target]['matches'].extend(removed.values())
            retained[target].extend(removed)
        else:
            files[target]['matches'].extend(_build_match_obj(row) for row in incoming)
    remap = {}
    appended = []
    for name, doc in files.items():
        validate_matches(doc)
        ids = list(_get_match_ids(name, doc['matches']).values())
        remap.update(zip(retained[name], ids))
        if name == target:
            appended = ids[len(retained[name]):]
    # Destination first, so source data cannot be lost on destination write failure.
    for name in sorted(files, key=lambda item: item != target):
        if not save_yaml_file(resolve_match_file(name), files[name]):
            raise OSError(f'{name} 保存失败')
    store.begin_batch()
    try:
        store.remap_trigger_ids(remap, removed_ids=[] if moving else list(removed))
        for key, row in zip(appended, incoming or []):
            _init_metadata(key, row)
    finally:
        store.end_batch()
    return len(removed)


@synchronized_yaml_access
def update_trigger(old_trigger_full_id: str, new_data: Dict[str, Any]) -> bool:
    """
    更新现有trigger

    参数:
        old_trigger_full_id: trigger的完整ID（格式：文件名:触发词_计数器）
        new_data: 新的trigger数据（可包含 tag_ids, editor_mode, trigger, replace等）

    返回: 是否成功
    """
    try:
        # 1. 从旧ID解析文件名
        parts = old_trigger_full_id.split(':', 1) # 分割文件名和关键词部分
        if len(parts) < 1:
            print(f"无效的Trigger ID格式: {old_trigger_full_id}")
            return False
        file_name = normalize_yaml_file_name(parts[0])

        # 2. 读取文件
        file_path = resolve_match_file(file_name, must_exist=True)

        if not file_path.exists():
            print(f"文件不存在: {file_path}")
            return False

        config = load_yaml_file(file_path)
        if not config or 'matches' not in config:
            print(f"配置文件格式错误: {file_name}")
            return False

        # 3. 遍历matches，找到对应的match_obj和其索引
        target_index = -1
        old_match_obj = None
        
        temp_file_trigger_counts: Dict[str, int] = {} # 用于在遍历时动态生成 ID
        for idx, match_candidate in enumerate(config['matches']):
            candidate_id = _generate_unique_trigger_id(file_name, match_candidate, temp_file_trigger_counts)
            if candidate_id == old_trigger_full_id:
                target_index = idx
                old_match_obj = match_candidate.copy() # 复制一份旧的match_obj
                break

        if target_index == -1 or old_match_obj is None:
            print(f"未找到Trigger ID: {old_trigger_full_id} 在文件 {file_name} 中")
            return False

        old_ids = _get_match_ids(file_name, config['matches'])

        # 4. 重建 GUI 管理字段，同时保留当前 GUI 尚未支持的 Espanso 字段
        new_match_obj = {k: v for k, v in old_match_obj.items() if k not in MANAGED_MATCH_KEYS}
        new_match_obj.update(_build_match_obj(new_data))
        config['matches'][target_index] = new_match_obj

        # 5. 保存文件
        success = save_yaml_file(file_path, config)

        if success:
            print(f"成功更新YAML文件中的Trigger: {old_trigger_full_id}")

            _preserve_legacy_star(old_trigger_full_id, old_match_obj, new_match_obj)
            new_ids = _get_match_ids(file_name, config['matches'])
            store.remap_trigger_ids(_metadata_remap_for_survivors(
                old_ids, new_ids, {index: index for index in old_ids}
            ))
            new_generated_id = new_ids[target_index]

            # 处理标签关联 (使用最终的ID)
            if 'tag_ids' in new_data:
                store.require_saved(store.set_trigger_tags(new_generated_id, new_data['tag_ids']))
            
            # 保存编辑器模式 (使用最终的ID)
            if 'editor_mode' in new_data:
                store.require_saved(store.set_trigger_editor_mode(new_generated_id, new_data['editor_mode']))

            # 更新时间信息
            store.require_saved(store.touch_trigger_updated_at(new_generated_id))
        
        return success

    except Exception as e:
        print(f"更新trigger失败: {e}")
        import traceback
        traceback.print_exc()
        return False


@synchronized_yaml_access
def delete_trigger(trigger_full_id: str) -> bool:
    """
    删除trigger（同时删除标签关联和编辑器模式）

    参数:
        trigger_full_id: trigger的完整ID（格式：文件名:触发词_计数器）

    返回: 是否成功
    """
    try:
        # 1. 从ID解析文件名
        parts = trigger_full_id.split(':', 1)
        if len(parts) < 1:
            print(f"无效的Trigger ID格式: {trigger_full_id}")
            return False
        file_name = normalize_yaml_file_name(parts[0])

        # 2. 读取文件
        file_path = resolve_match_file(file_name, must_exist=True)

        if not file_path.exists():
            print(f"文件不存在: {file_path}")
            return False

        config = load_yaml_file(file_path)
        if not config or 'matches' not in config:
            print("配置文件格式错误")
            return False

        # 3. 遍历matches，找到对应的match_obj和其索引
        target_index = -1
        deleted_match_obj = None
        
        temp_file_trigger_counts: Dict[str, int] = {} # 用于在遍历时动态生成 ID
        for idx, match_candidate in enumerate(config['matches']):
            candidate_id = _generate_unique_trigger_id(file_name, match_candidate, temp_file_trigger_counts)
            if candidate_id == trigger_full_id:
                target_index = idx
                deleted_match_obj = match_candidate.copy() # 复制一份待删除的match_obj
                break

        if target_index == -1 or deleted_match_obj is None:
            print(f"未找到Trigger ID: {trigger_full_id} 在文件 {file_name} 中")
            return False

        old_ids = _get_match_ids(file_name, config['matches'])

        # 4. 删除match
        config['matches'].pop(target_index)

        # 5. 保存文件
        success = save_yaml_file(file_path, config)

        if success:
            print(f"成功删除YAML文件中的Trigger: {trigger_full_id} ({deleted_match_obj.get('trigger', 'N/A')})")

            new_ids = _get_match_ids(file_name, config['matches'])
            index_map = {
                old_index: old_index if old_index < target_index else old_index - 1
                for old_index in old_ids
                if old_index != target_index
            }
            store.remap_trigger_ids(
                _metadata_remap_for_survivors(old_ids, new_ids, index_map),
                removed_ids=[old_ids[target_index]],
            )

        return success

    except Exception as e:
        print(f"删除trigger失败: {e}")
        import traceback
        traceback.print_exc()
        return False


@synchronized_yaml_access
def move_trigger(trigger_full_id: str, target_file_name: str) -> bool:
    """
    移动 trigger 到另一个配置文件
    1. 从源文件读取 match 对象
    2. 添加到目标文件
    3. 从源文件删除
    4. 迁移 store 中的元数据（标签、时间等）
    """
    try:
        # 解析源文件名
        parts = trigger_full_id.split(':', 1)
        if len(parts) < 1:
            return False
        source_file_name = normalize_yaml_file_name(parts[0])
        target_file_name = normalize_yaml_file_name(target_file_name, default_suffix=True)

        source_path = resolve_match_file(source_file_name, must_exist=True)
        destination = resolve_match_file(target_file_name)
        if source_path == destination:
            return True
        if source_path.name != source_file_name:
            return False
        target_file_name = destination.name

        source_config = load_yaml_file(source_path)
        if not source_config or 'matches' not in source_config:
            return False

        # 找到源 match
        target_index = -1
        match_obj = None
        temp_counts: Dict[str, int] = {}
        for idx, m in enumerate(source_config['matches']):
            cid = _generate_unique_trigger_id(source_file_name, m, temp_counts)
            if cid == trigger_full_id:
                target_index = idx
                match_obj = m.copy()
                break

        if target_index == -1 or match_obj is None:
            return False

        source_old_ids = _get_match_ids(source_file_name, source_config['matches'])

        # 添加到目标文件
        target_path = get_or_create_config_file(target_file_name)
        target_config = load_yaml_file(target_path)
        if target_config is None:
            return False
        if 'matches' not in target_config:
            target_config['matches'] = []

        target_config['matches'].append(match_obj)
        if not save_yaml_file(target_path, target_config):
            return False

        # 从源文件删除
        source_config['matches'].pop(target_index)
        if not save_yaml_file(source_path, source_config):
            target_config['matches'].pop()
            save_yaml_file(target_path, target_config)
            return False

        # 计算新 ID 并迁移元数据（显式取最后添加的）
        target_ids = _get_match_ids(target_file_name, target_config['matches'])
        new_id = target_ids[len(target_config['matches']) - 1]
        source_new_ids = _get_match_ids(source_file_name, source_config['matches'])
        source_index_map = {
            old_index: old_index if old_index < target_index else old_index - 1
            for old_index in source_old_ids
            if old_index != target_index
        }
        id_map = _metadata_remap_for_survivors(source_old_ids, source_new_ids, source_index_map)
        id_map[trigger_full_id] = new_id
        store.remap_trigger_ids(id_map)
        print(f"成功移动 Trigger: {trigger_full_id} -> {target_file_name} (新ID: {new_id})")
        return True

    except Exception as e:
        print(f"移动trigger失败: {e}")
        import traceback
        traceback.print_exc()
        return False


# ==================== 应用配置管理（config/ 目录）====================

def get_espanso_config_subdir() -> Path:
    """获取 espanso 的 config/ 子目录（存放应用专属配置）"""
    return Path(get_espanso_conf_dir()) / "config"


def get_app_configs() -> List[Dict[str, Any]]:
    """
    获取所有应用配置文件列表（config/*.yml，排除 default.yml）
    返回: [{ file_name, filter_type, filter_value, enable, ... }, ...]
    """
    config_dir = get_espanso_config_subdir()
    if not config_dir.exists():
        return []

    configs = []
    for file_path in _iter_yaml_files(config_dir):
        if file_path.name.lower() in ("default.yml", "default.yaml"):
            continue
        data = load_yaml_file(file_path)
        if data is None:
            data = {}

        # 判断 filter 类型
        filter_type = ''
        filter_value = ''
        if 'filter_title' in data:
            filter_type = 'title'
            filter_value = data['filter_title']
        elif 'filter_exec' in data:
            filter_type = 'exec'
            filter_value = data['filter_exec']
        elif 'filter_class' in data:
            filter_type = 'class'
            filter_value = data['filter_class']

        configs.append({
            'file_name': file_path.name,
            'filter_type': filter_type,
            'filter_value': filter_value,
            'filter_os': data.get('filter_os', ''),
            'enable': data.get('enable', True),
            'extra_includes_count': len(data.get('extra_includes') or []),
            'extra_excludes_count': len(data.get('extra_excludes') or []),
        })

    return configs


@synchronized_yaml_access
def get_app_config(file_name: str) -> Optional[Dict[str, Any]]:
    """获取单个应用配置的完整内容"""
    try:
        file_path = resolve_app_config_file(file_name, must_exist=True)
    except (ValueError, FileNotFoundError):
        return None

    content = file_path.read_bytes()
    data = parse_document(content.decode('utf-8'))

    # 判断 filter 类型
    filter_type = ''
    filter_value = ''
    if 'filter_title' in data:
        filter_type = 'title'
        filter_value = data['filter_title']
    elif 'filter_exec' in data:
        filter_type = 'exec'
        filter_value = data['filter_exec']
    elif 'filter_class' in data:
        filter_type = 'class'
        filter_value = data['filter_class']

    filter_os = data.get('filter_os', '')
    if filter_os and filter_os not in ('windows', 'linux', 'macos'):
        filter_os = ''

    return {
        'file_name': file_name,
        'revision': hashlib.sha256(content).hexdigest(),
        'filter_type': filter_type,
        'filter_value': filter_value,
        'filter_os': filter_os,
        'enable': data.get('enable', True),
        'extra_includes': data.get('extra_includes') or [],
        'extra_excludes': data.get('extra_excludes') or [],
        'use_standard_includes': data.get('use_standard_includes', None),
        'includes': data.get('includes') or [],
        'excludes': data.get('excludes') or [],
        'backend': data.get('backend', ''),
        'paste_shortcut': data.get('paste_shortcut', ''),
        'inject_delay': data.get('inject_delay', None),
        'key_delay': data.get('key_delay', None),
        'clipboard_threshold': data.get('clipboard_threshold', None),
        'pre_paste_delay': data.get('pre_paste_delay', None),
    }


def _app_edit_path(file_name: str) -> Path:
    path = resolve_app_config_file(file_name)
    if path.name.casefold() in ('default.yml', 'default.yaml'):
        raise ValueError('默认配置不能用作应用配置，请更换名称')
    return path


@synchronized_yaml_access
def save_app_config(file_name: str, config: Dict[str, Any]) -> bool:
    """保存应用配置"""
    file_path = _app_edit_path(file_name)
    content = file_path.read_bytes() if file_path.exists() else None
    revision = config.get('revision')
    if revision is not None and (content is None or hashlib.sha256(content).hexdigest() != revision):
        raise ValueError('应用配置已更改或删除，请重新打开后核对')
    existing = parse_document(content.decode('utf-8')) if content is not None else {}
    data: Dict[str, Any] = dict(existing)

    # filter
    if 'filter_type' in config or 'filter_value' in config:
        # The single-filter editor edits the displayed first filter only.
        # Preserve additional conditions already present in handwritten YAML.
        previous = next((key for key in ('filter_title', 'filter_exec', 'filter_class') if key in existing), None)
        if previous:
            data.pop(previous, None)
        filter_type = config.get('filter_type', '')
        filter_value = config.get('filter_value', '')
        if filter_type == 'title' and filter_value:
            data['filter_title'] = filter_value
        elif filter_type == 'exec' and filter_value:
            data['filter_exec'] = filter_value
        elif filter_type == 'class' and filter_value:
            data['filter_class'] = filter_value

    # filter_os（跨平台共享配置时区分操作系统，可与其他 filter 组合）
    if 'filter_os' in config:
        filter_os = str(config.get('filter_os') or '').strip().lower()
        if filter_os in ('windows', 'linux', 'macos'):
            data['filter_os'] = filter_os
        else:
            data.pop('filter_os', None)

    # enable（只在禁用时写入）
    if 'enable' in config:
        if config.get('enable', True):
            data.pop('enable', None)
        else:
            data['enable'] = False

    # extra_includes / extra_excludes
    for key in ('extra_includes', 'extra_excludes'):
        if key in config:
            values = [p for p in (config.get(key) or []) if isinstance(p, str) and p.strip()]
            if values:
                data[key] = values
            else:
                data.pop(key, None)

    # use_standard_includes（None 表示未设置，保持 espanso 默认 true）
    if 'use_standard_includes' in config:
        value = config.get('use_standard_includes')
        if isinstance(value, bool):
            data['use_standard_includes'] = value
        else:
            data.pop('use_standard_includes', None)

    # includes / excludes（与标准加载及 extra_* 规则聚合）
    for key in ('includes', 'excludes'):
        if key in config:
            values = [p for p in (config.get(key) or []) if isinstance(p, str) and p.strip()]
            if values:
                data[key] = values
            else:
                data.pop(key, None)

    # 高级选项（只写入非空值）
    for key in ['backend', 'paste_shortcut']:
        if key in config:
            val = config.get(key, '')
            if val:
                data[key] = val
            else:
                data.pop(key, None)
    for key in ['inject_delay', 'key_delay', 'clipboard_threshold', 'pre_paste_delay']:
        if key in config:
            val = config.get(key)
            if val is not None and val != '':
                number = int(val)
                if isinstance(val, bool) or number < 0 or number > 2147483647 or str(val).strip() != str(number):
                    raise ValueError(f'{key} 必须是 0 到 2147483647 的整数')
                data[key] = number
            else:
                data.pop(key, None)

    return save_yaml_file(file_path, data)


@synchronized_yaml_access
def create_app_config(file_name: str) -> bool:
    """新建应用配置文件"""
    file_name = normalize_yaml_file_name(file_name, default_suffix=True)
    config_dir = get_espanso_config_subdir()
    config_dir.mkdir(parents=True, exist_ok=True)
    file_path = _app_edit_path(file_name)
    if file_path.exists():
        return False
    # 空文件：espanso 中无 filter 的应用配置不生效（is_match 返回 false）；
    # 若写入 filter_title: ''，空正则会匹配所有窗口，导致配置全局生效
    return save_yaml_file(file_path, {})


@synchronized_yaml_access
def delete_app_config(file_name: str) -> bool:
    """删除应用配置文件"""
    try:
        file_path = resolve_app_config_file(file_name, must_exist=True)
    except (ValueError, FileNotFoundError):
        return False
    try:
        file_path.unlink()
        return True
    except Exception as e:
        print(f"删除应用配置失败: {e}")
        return False


def get_match_files() -> List[str]:
    """获取 match/ 目录下的所有文件（用于 extra_includes 选择器）"""
    match_dir = get_espanso_match_dir()
    if not match_dir.exists():
        return []
    results = []
    for f in _iter_yaml_files(match_dir, recursive=True):
        rel = f.relative_to(match_dir)
        results.append(str(rel).replace('\\', '/'))
    return results


@synchronized_yaml_access
def preview_scope(file_name=''):
    """Preview this configuration assuming its window filter matches."""
    default = _default_config_path()
    data = load_yaml_file(default) if default.exists() else {}
    if data is None:
        raise ValueError('默认配置无法读取')
    if file_name:
        app = load_yaml_file(resolve_app_config_file(file_name, must_exist=True))
        if app is None:
            raise ValueError('应用配置无法读取')
        data.update({k: v for k, v in app.items() if v is not None})
    root = get_espanso_match_dir().resolve()
    base = get_espanso_config_subdir()
    paths = [p.resolve() for p in _iter_yaml_files(root, recursive=True) if p.resolve().is_relative_to(root)]
    def matches(path, pattern, parent):
        return path.full_match(os.path.normpath(parent / pattern))
    def rules(path, key):
        return any(matches(path, pattern, base) for field in (key, 'extra_' + key)
                   for pattern in data.get(field) or [])
    reasons = {}
    for path in paths:
        if rules(path, 'excludes'):
            reasons[path] = '显式排除'
        elif rules(path, 'includes'):
            reasons[path] = '显式包含'
        elif data.get('use_standard_includes', True) and not path.name.startswith('_'):
            reasons[path] = '标准加载'
    pending = [path for path in reasons if reasons[path] != '显式排除']
    while pending:
        path = pending.pop()
        document = load_yaml_file(path)
        if document is None:
            reasons[path] = '配置损坏，请检查'
            continue
        for pattern in document.get('imports') or []:
            for candidate in paths:
                if candidate not in reasons and matches(candidate, pattern, path.parent):
                    reasons[candidate] = '由 ' + path.name + ' 导入'
                    pending.append(candidate)
    return {p.relative_to(root).as_posix(): reasons.get(p, '未加载') if data.get('enable', True)
            else '已禁用' for p in paths}


def get_match_file_list() -> List[Dict[str, Any]]:
    """获取 match/ 目录下所有 .yml 文件列表，含自动加载标志"""
    match_dir = get_espanso_match_dir()
    if not match_dir.exists():
        return []
    results = []
    for f in _iter_yaml_files(match_dir, recursive=True):
        rel = str(f.relative_to(match_dir)).replace('\\', '/')
        results.append({
            'file_name': rel,
            'auto_loaded': not f.name.startswith('_'),
        })
    return results


@synchronized_yaml_access
def update_match_file_references(old_name: str, new_name: Optional[str]) -> bool:
    """重命名或删除 match 文件时同步 imports 与应用绑定，失败则回滚。"""
    old_name = normalize_yaml_file_name(old_name)
    if new_name is not None:
        new_name = normalize_yaml_file_name(new_name)
    old_path = resolve_match_file(old_name)

    updates: List[tuple[Path, Dict[str, Any], Dict[str, Any]]] = []
    roots_and_fields = (
        (get_espanso_match_dir(), ('imports',)),
        (get_espanso_config_subdir(), ('includes', 'excludes', 'extra_includes', 'extra_excludes')),
    )
    for root, fields in roots_and_fields:
        if not root.exists():
            continue
        resolved_root = root.resolve()
        for path in _iter_yaml_files(root, recursive=True):
            if not path.resolve().is_relative_to(resolved_root):
                continue
            original = load_yaml_file(path)
            if original is None:
                continue
            changed = deepcopy(original)
            did_change = False
            for field in fields:
                values = changed.get(field)
                if not isinstance(values, list):
                    continue
                rewritten = []
                for value in values:
                    if not isinstance(value, str) or not _reference_targets_file(
                        value, path, old_path
                    ):
                        rewritten.append(value)
                        continue
                    did_change = True
                    if new_name is not None:
                        rewritten.append(_replace_reference_file_name(value, new_name))
                if rewritten:
                    changed[field] = rewritten
                else:
                    changed.pop(field, None)
            if did_change:
                updates.append((path, original, changed))

    saved: List[tuple[Path, Dict[str, Any]]] = []
    for path, original, changed in updates:
        if save_yaml_file(path, changed):
            saved.append((path, original))
            continue
        for saved_path, saved_original in reversed(saved):
            save_yaml_file(saved_path, saved_original)
        return False
    return True


def _reference_targets_file(
    reference: str, declaring_file: Path, target_file: Path
) -> bool:
    if '://' in reference:
        return False
    try:
        reference_path = Path(reference.replace('\\', os.sep))
        if not reference_path.is_absolute():
            reference_path = declaring_file.parent / reference_path
        resolved_reference = reference_path.resolve(strict=False)
        resolved_target = target_file.resolve(strict=False)
        return os.path.normcase(str(resolved_reference)) == os.path.normcase(
            str(resolved_target)
        )
    except (OSError, RuntimeError, ValueError):
        return False


def _replace_reference_file_name(reference: str, new_name: str) -> str:
    separator = max(reference.rfind('/'), reference.rfind('\\'))
    return reference[:separator + 1] + new_name


if __name__ == "__main__":
    print("=== Espanso配置目录 ===")
    print(f"配置目录: {get_espanso_conf_dir()}")
    print(f"Match目录: {get_espanso_match_dir()}")
    print(f"安装目录: {get_espanso_dir()}")

    print("\n=== 所有配置文件 ===")
    configs = get_espanso_conf()
    print(f"找到 {len(configs)} 个配置文件")

    print("\n=== 所有Triggers ===")
    triggers = get_all_triggers()
    print(f"找到 {len(triggers)} 个triggers")
    for trigger in triggers[:5]:  # 只打印前5个
        print(f"  - {trigger['trigger']} -> {trigger['replace'][:50]}...")

    print("\n=== 所有Tags ===")
    tags = extract_tags_from_triggers(triggers)
    print(f"找到 {len(tags)} 个tags")
    for tag in tags:
        print(f"  - {tag['name']}: {tag['count']} triggers")


# ==================== Espanso default.yml 配置读写 ====================

def _default_config_path() -> Path:
    directory = get_espanso_config_subdir()
    preferred = directory / 'default.yml'
    alternate = directory / 'default.yaml'
    return alternate if not preferred.exists() and alternate.exists() else preferred


def get_espanso_default_config() -> Dict[str, Any]:
    """读取 espanso config/default.yml 的内容"""
    config_dir = get_espanso_config_subdir()
    default_file = _default_config_path()
    if not default_file.exists():
        return {}
    data = load_yaml_file(default_file)
    return data if data else {}


def get_espanso_option(key: str, default=None):
    """读取 espanso default.yml 中的某个选项"""
    config = get_espanso_default_config()
    return config.get(key, default)


@synchronized_yaml_access
def set_espanso_option(key: str, value) -> bool:
    """设置 espanso default.yml 中的某个选项"""
    config_dir = get_espanso_config_subdir()
    config_dir.mkdir(parents=True, exist_ok=True)
    default_file = _default_config_path()

    data = {}
    if default_file.exists():
        loaded = load_yaml_file(default_file)
        if loaded is None:
            return False
        data = loaded

    if value is None:
        data.pop(key, None)
    else:
        data[key] = value

    return save_yaml_file(default_file, data)
