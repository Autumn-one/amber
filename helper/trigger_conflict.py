"""
触发词冲突检测模块
检测完全重复和前缀冲突
"""
from typing import Dict, Any, List
from . import espanso


def detect_conflicts() -> List[Dict[str, Any]]:
    """
    检测所有触发词冲突
    返回冲突列表，每项包含:
    - type: 'duplicate' | 'prefix'
    - triggers: 冲突的触发词对
    - files: 所在文件
    - severity: 'error' | 'warning'
    """
    all_triggers = espanso.parse_triggers(espanso.get_espanso_conf(recursive=True))
    conflicts = []

    # Match the engine's default word_separators. Application-specific
    # overrides are unknown until a window is active.
    separators = espanso.get_espanso_option('word_separators')
    if not isinstance(separators, list):
        separators = " ,;:.?!(){}[]<>'\"\r\t\n\f\u00a0"
    trigger_map: Dict[str, List[Dict]] = {}
    regex_map: Dict[str, List[Dict]] = {}
    for row in all_triggers:
        is_regex = row['triggerMode'] == 'regex'
        group = regex_map if is_regex else trigger_map
        texts = [row['regex']] if is_regex else row['triggers'] or [row['trigger']]
        for text in dict.fromkeys(texts):
            if not text:
                continue
            group.setdefault(text, []).append({
                'id': row['id'],
                'trigger': text,
                'replace': (row['replace'] or row['html'] or row['markdown'])[:50],
                'file_name': row['file_name'],
                'label': row['label'],
                'right_word': bool(row['word'] or row['right_word']),
            })

    for kind, group in (('触发词', trigger_map), ('正则表达式', regex_map)):
        for text, items in group.items():
            if len(items) > 1:
                conflicts.append({
                    'type': 'duplicate',
                    'severity': 'error',
                    'trigger_text': text,
                    'message': f'{kind} "{text}" 重复定义了 {len(items)} 次',
                    'items': items,
                })

    # 2. 检测前缀冲突
    all_texts = sorted(trigger_map.keys())
    for i, t1 in enumerate(all_texts):
        for j in range(i + 1, len(all_texts)):
            t2 = all_texts[j]
            if not t2.startswith(t1):
                break
            short = [item for item in trigger_map[t1]
                     if not item['right_word'] or t2[len(t1)] in separators]
            if not short:
                continue
            conflicts.append({
                'type': 'prefix',
                'severity': 'warning',
                'trigger_text': t1,
                'message': f'"{t1}" 是 "{t2}" 的前缀，输入 "{t1}" 时会先触发短的',
                'items': short + trigger_map[t2],
            })

    # 按严重程度排序：error 在前
    conflicts.sort(key=lambda c: 0 if c['severity'] == 'error' else 1)
    return conflicts
