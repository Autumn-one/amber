"""
触发词使用频率统计模块
读取 espanso 内置的 stats.db（SQLite）获取使用次数
需要在 espanso default.yml 中启用: stats: { enabled: true }
"""
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Dict, Any, List
from . import espanso


def _get_stats_db_path() -> Path:
    """获取 espanso stats.db 路径（在配置目录下）"""
    return Path(espanso.get_espanso_conf_dir()) / 'stats.db'


def is_stats_enabled() -> bool:
    """检查 stats.db 是否存在（即统计是否已启用）"""
    return _get_stats_db_path().exists()


def _connect_readonly() -> sqlite3.Connection:
    db_uri = _get_stats_db_path().resolve().as_uri() + '?mode=ro'
    return sqlite3.connect(db_uri, uri=True, timeout=5)


def get_all_stats() -> Dict[str, Dict[str, Any]]:
    """
    获取所有触发词的使用统计
    返回: { ":hello": { "count": 42, "last_used": "2026-03-31 10:00:00" }, ... }
    """
    db_path = _get_stats_db_path()
    if not db_path.exists():
        return {}

    try:
        with closing(_connect_readonly()) as conn:
            cursor = conn.execute("""
                SELECT t.name, COUNT(e.id) as count, MAX(e.timestamp) as last_used
                FROM triggers t
                LEFT JOIN expansions e ON e.trigger_id = t.id
                GROUP BY t.id
                ORDER BY count DESC
            """)

            stats = {}
            for row in cursor:
                trigger_name, count, last_used = row
                stats[trigger_name] = {
                    'count': count or 0,
                    'last_used': last_used,
                }
            return stats
    except Exception as e:
        print(f"[统计] 读取 stats.db 失败: {e}")
        return {}


def get_top_triggers(limit: int = 20) -> List[Dict[str, Any]]:
    """获取使用最多的触发词"""
    db_path = _get_stats_db_path()
    if not db_path.exists():
        return []

    try:
        limit = min(1000, max(1, int(limit)))
        with closing(_connect_readonly()) as conn:
            cursor = conn.execute("""
                SELECT t.name, COUNT(e.id) as count, MAX(e.timestamp) as last_used
                FROM triggers t
                JOIN expansions e ON e.trigger_id = t.id
                GROUP BY t.id
                ORDER BY count DESC
                LIMIT ?
            """, (limit,))

            return [{
                'trigger': row[0],
                'count': row[1],
                'last_used': row[2],
            } for row in cursor]
    except Exception as e:
        print(f"[统计] 查询失败: {e}")
        return []


def get_trigger_count(trigger_text: str) -> int:
    """获取单个触发词的使用次数"""
    db_path = _get_stats_db_path()
    if not db_path.exists():
        return 0

    try:
        with closing(_connect_readonly()) as conn:
            cursor = conn.execute("""
                SELECT COUNT(e.id)
                FROM triggers t
                JOIN expansions e ON e.trigger_id = t.id
                WHERE t.name = ?
            """, (trigger_text,))
            row = cursor.fetchone()
            return row[0] if row else 0
    except Exception:
        return 0


def get_stats_summary() -> Dict[str, Any]:
    """获取统计概要"""
    db_path = _get_stats_db_path()
    if not db_path.exists():
        return {'enabled': False, 'total_expansions': 0, 'unique_triggers': 0}

    try:
        with closing(_connect_readonly()) as conn:
            total = conn.execute("SELECT COUNT(*) FROM expansions").fetchone()[0]
            unique = conn.execute("SELECT COUNT(*) FROM triggers").fetchone()[0]
            return {
                'enabled': True,
                'total_expansions': total,
                'unique_triggers': unique,
            }
    except Exception as e:
        return {'enabled': True, 'total_expansions': 0, 'unique_triggers': 0, 'error': str(e)}
