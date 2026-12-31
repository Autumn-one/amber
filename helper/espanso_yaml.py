"""Read Espanso's YAML 1.2 scalars without changing string field contents."""
import re
from copy import deepcopy
from io import StringIO

import yaml
from yaml.nodes import ScalarNode, SequenceNode
from ruamel.yaml import YAML
from ruamel.yaml.emitter import RoundTripEmitter
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import ScalarString


class _EspansoEmitter(RoundTripEmitter):
    def choose_scalar_style(self):
        style = super().choose_scalar_style()
        # PyYAML treats a leading colon as a token inside a flow collection.
        if self.flow_level and not style and self.event.value.startswith(':'):
            return '"'
        return style


class EspansoLoader(yaml.SafeLoader):
    pass


# Copy the resolver table: never modify PyYAML's process-wide SafeLoader.
EspansoLoader.yaml_implicit_resolvers = {
    key: [(tag, pattern) for tag, pattern in entries
          if tag not in {'tag:yaml.org,2002:bool', 'tag:yaml.org,2002:int',
                         'tag:yaml.org,2002:float', 'tag:yaml.org,2002:timestamp'}]
    for key, entries in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
for tag, pattern, first in (
    ('bool', r'^(?:true|True|TRUE|false|False|FALSE)$', 'tTfF'),
    ('int', r'^[-+]?(?:[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$', '-+0123456789'),
    ('float', r'^[-+]?(?:(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?|[0-9]+[eE][-+]?[0-9]+|\.(?:inf|Inf|INF|nan|NaN|NAN))$', '-+0123456789.'),
):
    EspansoLoader.add_implicit_resolver('tag:yaml.org,2002:' + tag, re.compile(pattern), list(first))


def _integer(loader, node):
    value = loader.construct_scalar(node)
    return int(value, 8 if value.lstrip('+-').startswith('0o') else
               16 if value.lstrip('+-').startswith('0x') else 10)


EspansoLoader.add_constructor('tag:yaml.org,2002:int', _integer)

# serde_yaml deserializes these fields as strings even for numeric/bool tokens.
_STRINGS = {'trigger', 'regex', 'replace', 'html', 'markdown', 'image_path',
            'form', 'label', 'comment', 'filter_title', 'filter_exec', 'filter_class',
            'uppercase_style', 'force_mode', 'backend', 'paste_shortcut',
            'search_shortcut', 'toggle_key', 'cmd', 'layout', 'format', 'locale',
            'shell', 'name', 'type'}
_STRING_LISTS = {'triggers', 'search_terms', 'includes', 'excludes',
                 'extra_includes', 'extra_excludes', 'imports', 'args'}


def _mapping(loader, node):
    loader.flatten_mapping(node)
    for key, value in node.value:
        if key.value in _STRINGS and isinstance(value, ScalarNode):
            if value.tag != 'tag:yaml.org,2002:null':
                value.tag = 'tag:yaml.org,2002:str'
        elif key.value in _STRING_LISTS and isinstance(value, SequenceNode):
            for item in value.value:
                if isinstance(item, ScalarNode) and item.tag != 'tag:yaml.org,2002:null':
                    item.tag = 'tag:yaml.org,2002:str'
    return loader.construct_mapping(node)


EspansoLoader.add_constructor('tag:yaml.org,2002:map', _mapping)


def load(stream):
    return yaml.load(stream, Loader=EspansoLoader)


def _identity(value):
    if isinstance(value, dict):
        for key in ('trigger', 'triggers', 'regex', 'name'):
            if key in value:
                return key, value[key]
    return None


def _merge_preserving_style(styled, previous, current):
    if type(previous) is type(current) and previous == current:
        return styled
    if isinstance(styled, dict) and isinstance(previous, dict) and isinstance(current, dict):
        for key in list(styled):
            if key not in current:
                del styled[key]
        for key, value in current.items():
            styled[key] = (_merge_preserving_style(styled[key], previous.get(key), value)
                           if key in styled else deepcopy(value))
        return styled
    if isinstance(styled, list) and isinstance(previous, list) and isinstance(current, list):
        used = set()
        indices = []
        for value in current:
            index = next((i for i, old in enumerate(previous) if i not in used and old == value), None)
            if index is None and _identity(value) is not None:
                index = next((i for i, old in enumerate(previous)
                              if i not in used and _identity(old) == _identity(value)), None)
            indices.append(index)
            if index is not None:
                used.add(index)
        result = CommentedSeq([
            _merge_preserving_style(styled[index], previous[index], value)
            if index is not None else deepcopy(value)
            for index, value in zip(indices, current)
        ])
        if isinstance(styled, CommentedSeq):
            styled.copy_attributes(result)
            comments = dict(styled.ca.items)
            result.ca.items.clear()
            result.ca.items.update({i: comments[old] for i, old in enumerate(indices) if old in comments})
        return result
    if isinstance(styled, ScalarString) and isinstance(current, str):
        return type(styled)(current)
    return deepcopy(current)


def dump_preserving_style(data, original: str = '') -> str:
    parser = YAML(typ='rt')
    parser.Emitter = _EspansoEmitter
    parser.preserve_quotes = True
    styled = parser.load(original) if original.strip() else CommentedMap()
    previous = load(original) if original.strip() else {}
    merged = _merge_preserving_style(styled, previous, data)
    output = StringIO()
    parser.dump(merged, output)
    return output.getvalue()
