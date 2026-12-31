"""
同步配置令牌 v3
字典替换 + 去重 + base85，尽可能短。
"""
import base64
import json
import gzip
import zlib
from typing import Dict, Any, Tuple
from urllib.parse import urlsplit
from . import git_sync, webdav_sync, store, backup

# 字典：常见字符串 → 单字节（0x01-0x1F 控制字符区）
_DICT_ENCODE = {
    'https://dav.jianguoyun.com/dav': '\x01',
    'https://github.com/': '\x02',
    '@qq.com': '\x03',
    '@gmail.com': '\x04',
    '@163.com': '\x05',
    '@outlook.com': '\x06',
    '@hotmail.com': '\x07',
    'https://': '\x08',
    'http://': '\x09',
    '.git': '\x0b',
    '/Amber/': '\x0c',
    '@foxmail.com': '\x0d',
    'https://gitlab.com/': '\x0e',
    'https://gitee.com/': '\x0f',
    'https://dav.box.com/dav': '\x10',
    '@icloud.com': '\x11',
    '@yahoo.com': '\x12',
}
_DICT_DECODE = {v: k for k, v in _DICT_ENCODE.items()}
_DEDUP_MARKER = '\x1e'  # 引用上一个相同位置的值
_V4_PREFIX = 'AMB4:'
_MAX_TOKEN_LENGTH = 128 * 1024
_MAX_DECOMPRESSED_SIZE = 1024 * 1024


def _decompress_gzip_limited(compressed: bytes) -> bytes:
    decompressor = zlib.decompressobj(wbits=31)
    raw = decompressor.decompress(compressed, _MAX_DECOMPRESSED_SIZE + 1)
    if len(raw) > _MAX_DECOMPRESSED_SIZE or decompressor.unconsumed_tail:
        raise ValueError('令牌内容过大')
    raw += decompressor.flush(_MAX_DECOMPRESSED_SIZE + 1 - len(raw))
    if len(raw) > _MAX_DECOMPRESSED_SIZE:
        raise ValueError('令牌内容过大')
    if not decompressor.eof or decompressor.unused_data:
        raise ValueError('令牌压缩数据无效')
    return raw

# CJK 编码：用 U+4E00 开始的汉字区，每个字符承载 2 字节
_CJK_BASE = 0x4E00  # CJK 统一汉字起始
_CJK_RANGE = 0x9FFF - 0x4E00  # 约 20991 个字符，远超 65536 需要的


def _encode_unicode(data: bytes) -> str:
    """将字节数据编码为 CJK 汉字字符串"""
    # 补齐到偶数长度
    if len(data) % 2 != 0:
        data = data + b'\x00'
        padded = True
    else:
        padded = False

    chars = []
    for i in range(0, len(data), 2):
        val = (data[i] << 8) | data[i + 1]
        chars.append(chr(_CJK_BASE + val))

    # 末尾标记是否有 padding
    prefix = '㊀' if padded else '㊁'  # 用两个不同的标记区分
    return prefix + ''.join(chars)


def _decode_unicode(token: str) -> bytes:
    """从 CJK 汉字字符串解码为字节数据"""
    if not token or token[0] not in ('㊀', '㊁'):
        raise ValueError('无效的令牌格式')

    padded = token[0] == '㊀'
    chars = token[1:]

    data = bytearray()
    for c in chars:
        val = ord(c) - _CJK_BASE
        data.append((val >> 8) & 0xFF)
        data.append(val & 0xFF)

    if padded:
        data = data[:-1]  # 去掉 padding

    return bytes(data)


def _dict_compress(s: str) -> str:
    # 按长度降序替换，避免短的先匹配
    for k in sorted(_DICT_ENCODE.keys(), key=len, reverse=True):
        s = s.replace(k, _DICT_ENCODE[k])
    return s


def _dict_decompress(s: str) -> str:
    for marker, original in _DICT_DECODE.items():
        s = s.replace(marker, original)
    return s


def _public_endpoint(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.query or parsed.fragment:
        raise ValueError('同步地址含查询参数或片段，无法确认不含凭据，请先使用不含凭据的服务地址')
    return git_sync._sanitize_remote_url(url) or ''


def encode_sync_config() -> Tuple[bool, str]:
    try:
        git_s = git_sync.get_git_settings()
        webdav_s = webdav_sync.get_webdav_settings()
        payload: Dict[str, Any] = {'v': 4}

        if git_s.get("remote_url") or git_s.get("username"):
            remote_url = git_s.get('remote_url', '')
            if not remote_url:
                try:
                    status = git_sync.get_repo_status()
                    remote_url = status.get('remote_url', '') or ''
                except Exception:
                    pass
            payload['git'] = {
                'remote_url': _public_endpoint(remote_url),
                'username': git_s.get('username', ''),
                'password': '',
            }

        if webdav_s.get("server_url") or webdav_s.get("username"):
            payload['webdav'] = {
                'server_url': _public_endpoint(webdav_s.get('server_url', '')),
                'username': webdav_s.get('username', ''),
                'password': '',
                'remote_path': webdav_s.get('remote_path', '/Amber/'),
            }

        if len(payload) == 1:
            return False, '没有已配置的同步方式'

        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        compressed = gzip.compress(raw, compresslevel=9, mtime=0)
        return True, _V4_PREFIX + base64.b85encode(compressed).decode('ascii')
    except Exception as e:
        return False, str(e)


def decode_sync_config(token: str) -> Tuple[bool, Dict[str, Any]]:
    try:
        token = token.strip()
        if len(token) > _MAX_TOKEN_LENGTH:
            return False, {'error': '令牌过长'}

        # 兼容 v1
        if token.startswith('AMB1:'):
            return _decode_v1(token)

        if token.startswith(_V4_PREFIX):
            compressed = base64.b85decode(token[len(_V4_PREFIX):])
            raw = _decompress_gzip_limited(compressed)
            payload = json.loads(raw.decode('utf-8'))
            return _validate_decoded_config(payload)

        # v2 ASCII 格式
        if token.startswith('A:') or token.startswith('B:'):
            raw_bytes = base64.b85decode(token[2:])
            data = _dict_decompress(raw_bytes.decode('utf-8'))
        # v3 Unicode 格式
        elif token and token[0] in ('㊀', '㊁'):
            raw_bytes = _decode_unicode(token)
            data = _dict_decompress(raw_bytes.decode('utf-8'))
        else:
            return False, {'error': '无效的令牌格式'}

        result = {}
        prev_user = ''

        for line in data.split('\n'):
            fields = line.split('|')
            if not fields:
                continue
            if fields[0] == 'G' and len(fields) >= 4:
                gu = fields[2]
                result['git'] = {
                    'remote_url': fields[1],
                    'username': gu,
                    'password': fields[3],
                }
                prev_user = gu
            elif fields[0] == 'W' and len(fields) >= 4:
                wu = fields[2]
                if wu == _DEDUP_MARKER:
                    wu = prev_user
                result['webdav'] = {
                    'server_url': fields[1],
                    'username': wu,
                    'password': fields[3],
                    'remote_path': fields[4] if len(fields) > 4 else '/Amber/',
                }

        if not result:
            return False, {'error': '令牌中没有有效配置'}
        return _validate_decoded_config(result)
    except Exception as e:
        return False, {'error': f'解码失败: {e}'}


def _decode_v1(token: str) -> Tuple[bool, Dict[str, Any]]:
    try:
        compressed = base64.b85decode(token[5:])
        raw = _decompress_gzip_limited(compressed)
        config = json.loads(raw.decode('utf-8'))
        result = {}
        if 'g' in config:
            result['git'] = {'remote_url': config['g'].get('r', ''), 'username': config['g'].get('u', ''), 'password': config['g'].get('p', '')}
        if 'w' in config:
            result['webdav'] = {'server_url': config['w'].get('s', ''), 'username': config['w'].get('u', ''), 'password': config['w'].get('p', ''), 'remote_path': config['w'].get('d', '/Amber/')}
        return _validate_decoded_config(result)
    except Exception as e:
        return False, {'error': f'v1 解码失败: {e}'}


def apply_sync_config(config: Dict[str, Any]) -> Tuple[bool, str]:
    with store._config_lock, store._secrets_lock:
        originals = {path: path.read_bytes() if path.exists() else None
                     for path in (store.get_config_file(), store.get_secrets_file())}
        success, message = _apply_sync_config(config)
        if not success:
            try:
                for path, content in originals.items():
                    if content is None:
                        path.unlink(missing_ok=True)
                    else:
                        backup._atomic_write_bytes(path, content)
            except OSError:
                message += '；原设置回滚失败，请检查磁盘权限'
            finally:
                store.clear_config_cache()
                store._secrets_cache = None
        return success, message


def _apply_sync_config(config: Dict[str, Any]) -> Tuple[bool, str]:
    try:
        valid, normalized = _validate_decoded_config(config)
        if not valid:
            return False, normalized.get('error', '配置无效')
        msgs = []
        if 'git' in normalized:
            s = git_sync.get_git_settings()
            s.update({k: normalized['git'][k] for k in ['remote_url', 'username', 'password'] if k in normalized['git']})
            s['password'] = normalized['git'].get('password', '')
            s['enabled'] = bool(s.get('password'))
            if not git_sync.save_git_settings(s):
                return False, '保存 Git 设置失败'
            msgs.append('Git')
        if 'webdav' in normalized:
            s = webdav_sync.get_webdav_settings()
            s.update({k: normalized['webdav'][k] for k in ['server_url', 'username', 'password', 'remote_path'] if k in normalized['webdav']})
            s['password'] = normalized['webdav'].get('password', '')
            s['enabled'] = bool(s.get('password'))
            if not webdav_sync.save_webdav_settings(s):
                return False, '保存 WebDAV 设置失败'
            msgs.append('WebDAV')
        return True, f'已恢复: {", ".join(msgs)}'
    except Exception as e:
        return False, str(e)


def _validate_decoded_config(payload: Any) -> Tuple[bool, Dict[str, Any]]:
    if not isinstance(payload, dict):
        return False, {'error': '令牌配置格式无效'}

    result: Dict[str, Any] = {}
    schemas = {
        'git': ('remote_url', 'username', 'password'),
        'webdav': ('server_url', 'username', 'password', 'remote_path'),
    }
    for section, allowed_keys in schemas.items():
        if section not in payload:
            continue
        values = payload[section]
        if not isinstance(values, dict):
            return False, {'error': f'{section} 配置格式无效'}
        clean = {}
        for key in allowed_keys:
            if key not in values:
                continue
            value = values[key]
            if not isinstance(value, str) or len(value) > 16384:
                return False, {'error': f'{section}.{key} 格式无效'}
            clean[key] = value
        required = ('remote_url',) if section == 'git' else ('server_url', 'username')
        if any(not clean.get(key, '').strip() for key in required):
            return False, {'error': f'{section} 配置不完整'}
        result[section] = clean

    if not result:
        return False, {'error': '令牌中没有有效配置'}
    return True, result
