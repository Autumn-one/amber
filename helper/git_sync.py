"""
Git 远程同步模块
支持将配置同步到 Git 仓库
"""
import os
import re
import shutil
from contextlib import closing
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
from datetime import datetime
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from . import store

try:
    from git import Repo, InvalidGitRepositoryError, GitCommandError
    GIT_AVAILABLE = True
except ImportError:
    GIT_AVAILABLE = False


def is_git_available() -> bool:
    """检查 Git 是否可用（每次重新检测）"""
    global GIT_AVAILABLE, Repo, InvalidGitRepositoryError, GitCommandError
    if GIT_AVAILABLE:
        return True
    try:
        from git import Repo as _Repo, InvalidGitRepositoryError as _IGRE, GitCommandError as _GCE
        Repo = _Repo
        InvalidGitRepositoryError = _IGRE
        GitCommandError = _GCE
        GIT_AVAILABLE = True
        return True
    except ImportError:
        return False


def get_sync_repo_path() -> Path:
    """获取同步仓库路径"""
    return store.get_espanso_config_dir()


def _get_git_env() -> Dict[str, str]:
    """
    获取 git 命令的环境变量，禁用交互式认证弹窗。
    这样认证失败会直接返回错误，由我们的 UI 处理。
    """
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'  # 禁止 git 在终端请求输入
    env['GIT_ASKPASS'] = ''           # 禁止 git 调用外部 askpass 程序
    env['GCM_INTERACTIVE'] = 'never'  # 禁止 Git Credential Manager 弹窗
    try:
        config_count = int(env.get('GIT_CONFIG_COUNT', '0'))
    except ValueError:
        config_count = 0
    env[f'GIT_CONFIG_KEY_{config_count}'] = 'safe.directory'
    env[f'GIT_CONFIG_VALUE_{config_count}'] = str(get_sync_repo_path().resolve()).replace('\\', '/')
    env['GIT_CONFIG_COUNT'] = str(config_count + 1)
    return env


def _split_remote_credentials(remote_url: str) -> Tuple[str, Optional[str], Optional[str]]:
    """返回无凭据 URL 以及 URL 中携带的用户名/密码。"""
    try:
        parsed = urlsplit(remote_url)
        if parsed.scheme.lower() not in ('http', 'https') or parsed.hostname is None:
            return remote_url, None, None
        username = unquote(parsed.username) if parsed.username is not None else None
        password = unquote(parsed.password) if parsed.password is not None else None
        host = parsed.hostname
        if ':' in host and not host.startswith('['):
            host = f'[{host}]'
        netloc = f'{host}:{parsed.port}' if parsed.port else host
        clean = urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
        return clean, username, password
    except (ValueError, UnicodeError):
        return remote_url, None, None


def _sanitize_remote_url(remote_url: Optional[str]) -> Optional[str]:
    if not remote_url:
        return remote_url
    return _split_remote_credentials(remote_url)[0]


def _safe_error(error: Exception) -> str:
    text = str(error)
    text = re.sub(r'(?i)(https?://)[^/@\s]+@', r'\1***@', text)
    try:
        password = get_git_settings().get('password', '')
        if password:
            text = text.replace(password, '***').replace(quote(password, safe=''), '***')
    except Exception:
        pass
    return text


def _save_url_credentials(username: Optional[str], password: Optional[str]) -> bool:
    if username is None and password is None:
        return True
    settings = get_git_settings().copy()
    if username is not None:
        settings['username'] = username
    if password is not None:
        settings['password'] = password
    return save_git_settings(settings)


def _restore_git_settings_after_clone(
    previous: Dict[str, Any], clean_remote_url: str,
    url_username: Optional[str], url_password: Optional[str],
) -> bool:
    """在不覆盖远程 Amber 配置的前提下恢复本机 Git 连接设置。"""
    store.clear_config_cache()
    settings = get_git_settings()
    for key in ('enabled', 'username', 'auto_sync', 'sync_interval'):
        if key in previous:
            settings[key] = previous[key]
    settings['remote_url'] = clean_remote_url
    if url_username is not None:
        settings['username'] = url_username
    settings['password'] = url_password if url_password is not None else previous.get('password', '')
    return save_git_settings(settings)


def _get_repo(repo_path: Optional[Path] = None) -> 'Repo':
    """获取 Repo 对象，并配置环境变量禁用交互式认证"""
    if repo_path is None:
        repo_path = get_sync_repo_path()
    repo = Repo(str(repo_path))
    try:
        repo.git.update_environment(**_get_git_env())
        return repo
    except Exception:
        repo.close()
        raise


def is_repo_initialized() -> bool:
    """检查是否已初始化 Git 仓库"""
    if not is_git_available():
        return False
    try:
        repo_path = get_sync_repo_path()
        if not repo_path.exists():
            print(f"[Git] 仓库路径不存在: {repo_path}")
            return False
        # 检查 .git 目录是否存在
        git_dir = repo_path / ".git"
        if not git_dir.exists():
            print(f"[Git] .git 目录不存在: {git_dir}")
            return False
        _get_repo(repo_path).close()
        print(f"[Git] 仓库已初始化: {repo_path}")
        return True
    except InvalidGitRepositoryError:
        print(f"[Git] 无效的 Git 仓库: {repo_path}")
        return False
    except Exception as e:
        print(f"[Git] 检查仓库状态异常: {e}")
        return False


def get_repo_status() -> Dict[str, Any]:
    """获取仓库状态"""
    if not is_git_available():
        return {"success": False, "error": "Git 模块不可用"}

    repo = None
    try:
        repo_path = get_sync_repo_path()

        if not is_repo_initialized():
            return {
                "success": True,
                "initialized": False,
                "remote_url": None,
                "branch": None,
                "has_changes": False,
                "last_commit": None
            }

        repo = _get_repo(repo_path)

        # 获取远程 URL
        remote_url = None
        if repo.remotes:
            try:
                remote_url = _sanitize_remote_url(repo.remotes.origin.url)
            except:
                pass

        # 获取当前分支
        branch = None
        try:
            branch = repo.active_branch.name
        except:
            pass

        # 检查是否有未提交的更改
        has_changes = False
        try:
            # 使用 git status --porcelain 更可靠
            status_output = repo.git.execute(['git', 'status', '--porcelain'], with_extended_output=False)
            has_changes = bool(status_output.strip())
        except Exception as e:
            print(f"[Git] 检查更改状态失败: {e}")
            try:
                has_changes = repo.is_dirty(untracked_files=True)
            except:
                pass

        # 获取最后一次提交信息
        last_commit = None
        try:
            commit = repo.head.commit
            last_commit = {
                "sha": commit.hexsha[:7],
                "message": commit.message.strip(),
                "author": str(commit.author),
                "date": commit.committed_datetime.isoformat()
            }
        except:
            pass

        return {
            "success": True,
            "initialized": True,
            "remote_url": remote_url,
            "branch": branch,
            "has_changes": has_changes,
            "last_commit": last_commit
        }

    except Exception as e:
        print(f"[Git] get_repo_status 异常: {_safe_error(e)}")
        return {"success": False, "error": _safe_error(e)}
    finally:
        if repo is not None:
            repo.close()


def init_repo(remote_url: Optional[str] = None) -> Tuple[bool, str]:
    """
    初始化 Git 仓库
    如果提供 remote_url，则克隆远程仓库；否则初始化本地仓库
    """
    if not is_git_available():
        return False, "Git 模块不可用"

    try:
        repo_path = get_sync_repo_path()

        if remote_url:
            clean_remote_url, url_username, url_password = _split_remote_credentials(remote_url)
            settings = get_git_settings()
            # 克隆远程仓库
            backup_path = repo_path.parent / f"{repo_path.name}_backup_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
            had_backup = repo_path.exists()
            if repo_path.exists():
                shutil.move(str(repo_path), str(backup_path))

            try:
                # 如果是 HTTPS 且有保存的凭据，使用认证 URL
                clone_url = remote_url
                username = settings.get("username", "")
                password = settings.get("password", "")
                if clean_remote_url.startswith("https://") and username and password and url_username is None:
                    encoded_user = quote(username, safe='')
                    encoded_pass = quote(password, safe='')
                    clone_url = clean_remote_url.replace("https://", f"https://{encoded_user}:{encoded_pass}@", 1)

                with closing(Repo.clone_from(clone_url, str(repo_path), env=_get_git_env())) as repo:
                    repo.remotes.origin.set_url(clean_remote_url)
                if not _restore_git_settings_after_clone(
                    settings, clean_remote_url, url_username, url_password
                ):
                    return False, "仓库已克隆，但恢复本机 Git 设置失败"
                if had_backup:
                    return True, f"成功克隆仓库，原配置已备份到 {backup_path}"
                return True, "成功克隆仓库"
            except GitCommandError as e:
                # 恢复备份
                if backup_path.exists():
                    if repo_path.exists():
                        shutil.rmtree(str(repo_path))
                    shutil.move(str(backup_path), str(repo_path))
                if _is_auth_error(e):
                    return False, "AUTH_REQUIRED:克隆失败，需要输入用户名和密码（或 Token）"
                return False, f"克隆失败: {_safe_error(e)}"
            except Exception as e:
                if backup_path.exists():
                    if repo_path.exists():
                        shutil.rmtree(str(repo_path))
                    shutil.move(str(backup_path), str(repo_path))
                return False, f"克隆失败: {_safe_error(e)}"
        else:
            # 初始化本地仓库
            if is_repo_initialized():
                return True, "仓库已存在"

            Repo.init(str(repo_path)).close()

            # 创建 .gitignore
            gitignore_path = repo_path / ".gitignore"
            if not gitignore_path.exists():
                gitignore_content = """# Amber backup files
backups/
*.bak
.amber-config.json.bak

# Sync metadata (machine-specific)
.amber-sync-meta.json

# OS files
.DS_Store
Thumbs.db
"""
                gitignore_path.write_text(gitignore_content)

            return True, "本地仓库初始化成功"

    except Exception as e:
        return False, _safe_error(e)


def set_remote(remote_url: str) -> Tuple[bool, str]:
    """设置远程仓库地址"""
    if not is_git_available():
        return False, "Git 模块不可用"

    repo = None
    try:
        clean_remote_url, username, password = _split_remote_credentials(remote_url)
        repo_path = get_sync_repo_path()

        if not is_repo_initialized():
            return False, "仓库未初始化"

        repo = _get_repo(repo_path)

        try:
            repo.remotes.origin.set_url(clean_remote_url)
        except (AttributeError, IndexError):
            repo.create_remote('origin', clean_remote_url)
        if not _save_url_credentials(username, password):
            return False, "远程地址已设置，但保存 URL 凭据失败"
        return True, "远程仓库地址已设置"

    except Exception as e:
        return False, _safe_error(e)
    finally:
        if repo is not None:
            repo.close()


def _has_unmerged(status: str) -> bool:
    return any(line[:3] in ('DD ', 'AU ', 'UD ', 'UA ', 'DU ', 'AA ', 'UU ')
               for line in status.splitlines())


def commit_changes(message: Optional[str] = None) -> Tuple[bool, str]:
    """提交所有更改"""
    if not is_git_available():
        return False, "Git 模块不可用"

    repo = None
    try:
        repo_path = get_sync_repo_path()

        if not is_repo_initialized():
            return False, "仓库未初始化"

        repo = _get_repo(repo_path)

        status = repo.git.execute(['git', 'status', '--porcelain'], with_extended_output=False)
        if _has_unmerged(status):
            return False, "CONFLICT:存在未解决的合并冲突，已停止自动提交"
        if not status.strip():
            return True, "没有需要提交的更改"

        # 有变更才 add + commit
        repo.git.add(A=True)

        # 生成提交消息
        if not message:
            message = f"Amber 自动同步 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

        repo.index.commit(message)
        return True, "更改已提交"

    except Exception as e:
        return False, _safe_error(e)
    finally:
        if repo is not None:
            repo.close()


def push_changes() -> Tuple[bool, str]:
    """推送更改到远程仓库"""
    if not is_git_available():
        return False, "Git 模块不可用"

    repo = None
    try:
        repo_path = get_sync_repo_path()

        if not is_repo_initialized():
            return False, "仓库未初始化"

        repo = _get_repo(repo_path)

        if not repo.remotes:
            return False, "未配置远程仓库"

        branch = repo.active_branch.name

        # 尝试用认证 URL 推送
        auth_url = _get_auth_remote_url()
        try:
            if auth_url:
                repo.git.push(auth_url, branch)
            else:
                origin = repo.remotes.origin
                try:
                    origin.push(branch)
                except GitCommandError:
                    origin.push(refspec=f'{branch}:{branch}', set_upstream=True)
        except GitCommandError as e:
            if _is_auth_error(e):
                return False, "AUTH_REQUIRED:推送失败，需要输入用户名和密码（或 Token）"
            raise

        return True, "推送成功"

    except GitCommandError as e:
        if "rejected" in str(e):
            return False, "推送被拒绝，请先拉取远程更改"
        if _is_auth_error(e):
            return False, "AUTH_REQUIRED:推送失败，需要输入用户名和密码（或 Token）"
        return False, f"推送失败: {_safe_error(e)}"
    except Exception as e:
        return False, _safe_error(e)
    finally:
        if repo is not None:
            repo.close()


def pull_changes() -> Tuple[bool, str]:
    """从远程仓库拉取更改"""
    if not is_git_available():
        return False, "Git 模块不可用"

    repo = None
    try:
        repo_path = get_sync_repo_path()

        if not is_repo_initialized():
            return False, "仓库未初始化"

        repo = _get_repo(repo_path)

        if not repo.remotes:
            return False, "未配置远程仓库"

        # 先提交本地更改（如果有）
        try:
            status_output = repo.git.execute(['git', 'status', '--porcelain'], with_extended_output=False)
            if _has_unmerged(status_output):
                return False, "CONFLICT:请先解决已有合并冲突"
            if status_output.strip():
                committed, commit_message = commit_changes("自动提交本地更改（拉取前）")
                if not committed:
                    return False, f"拉取前保存本地更改失败: {commit_message}"
        except Exception as e:
            return False, f"拉取前检查本地更改失败: {_safe_error(e)}"

        branch = repo.active_branch.name
        auth_url = _get_auth_remote_url()

        try:
            if auth_url:
                repo.git.pull(auth_url, branch)
            else:
                origin = repo.remotes.origin
                origin.pull(branch)
        except GitCommandError as e:
            err_str = str(e).lower()
            if "no tracking information" in err_str or "couldn't find remote ref" in err_str:
                return True, "远程分支尚未创建，跳过拉取"
            if _is_auth_error(e):
                return False, "AUTH_REQUIRED:拉取失败，需要输入用户名和密码（或 Token）"
            if has_merge_conflict():
                return False, "CONFLICT:拉取时发现合并冲突"
            raise

        return True, "拉取成功"

    except GitCommandError as e:
        if _is_auth_error(e):
            return False, "AUTH_REQUIRED:拉取失败，需要输入用户名和密码（或 Token）"
        return False, f"拉取失败: {_safe_error(e)}"
    except Exception as e:
        return False, _safe_error(e)
    finally:
        if repo is not None:
            repo.close()


def has_merge_conflict() -> bool:
    """检查是否存在未解决的合并冲突"""
    repo = None
    try:
        if not is_repo_initialized():
            return False
        repo = _get_repo()
        status = repo.git.execute(['git', 'status', '--porcelain'], with_extended_output=False)
        return _has_unmerged(status)
    except Exception:
        return False
    finally:
        if repo is not None:
            repo.close()


def resolve_conflict(strategy: str) -> Tuple[bool, str]:
    """
    解决合并冲突
    strategy: 'local' = 用本地版本, 'remote' = 用远程版本
    """
    if not is_git_available():
        return False, "Git 模块不可用"

    repo = None
    try:
        repo = _get_repo()

        if strategy == 'local':
            # 用本地版本（ours）
            repo.git.checkout('--ours', '.')
            repo.git.add(A=True)
            repo.index.commit("合并冲突：保留本地版本")
            return True, "已使用本地版本解决冲突"

        elif strategy == 'remote':
            # 用远程版本（theirs）
            repo.git.checkout('--theirs', '.')
            repo.git.add(A=True)
            repo.index.commit("合并冲突：使用远程版本")
            return True, "已使用远程版本解决冲突"

        else:
            return False, f"未知策略: {strategy}"

    except Exception as e:
        # 如果解决失败，尝试中止合并
        try:
            repo.git.merge('--abort')
        except Exception:
            pass
        return False, f"解决冲突失败: {_safe_error(e)}"
    finally:
        if repo is not None:
            repo.close()


def sync_with_remote() -> Tuple[bool, str]:
    """
    完整的同步流程：
    1. 提交本地更改
    2. 拉取远程更改
    3. 推送本地更改
    """
    if not is_git_available():
        return False, "Git 模块不可用"

    try:
        # 1. 提交本地更改
        success, msg = commit_changes()
        if not success:
            if msg.startswith(("AUTH_REQUIRED:", "CONFLICT:")):
                return False, msg
            return False, f"提交失败: {msg}"

        # 2. 拉取远程更改
        success, msg = pull_changes()
        if not success:
            if msg.startswith(("AUTH_REQUIRED:", "CONFLICT:")):
                return False, msg
            return False, f"拉取失败: {msg}"

        # 3. 推送本地更改
        success, msg = push_changes()
        if not success:
            if msg.startswith(("AUTH_REQUIRED:", "CONFLICT:")):
                return False, msg
            return False, f"推送失败: {msg}"

        return True, "同步完成"

    except Exception as e:
        return False, _safe_error(e)


@store.synchronized_config
def get_git_settings() -> Dict[str, Any]:
    """获取 Git 同步设置"""
    config = store.load_config()
    default_settings = {
        "enabled": False,
        "remote_url": "",
        "username": "",
        "password": "",
        "auto_sync": False,
        "sync_interval": 30,  # 分钟
    }
    stored = config["app_settings"].get("git_sync", {})
    settings = {**default_settings, **stored} if isinstance(stored, dict) else default_settings.copy()
    # 确保新字段存在
    if "username" not in settings:
        settings["username"] = ""
    if "password" not in settings:
        settings["password"] = ""
    settings["password"] = store.get_secret("git", "password", "")
    return settings


@store.synchronized_config
def save_git_settings(settings: Dict[str, Any]) -> bool:
    """保存 Git 同步设置"""
    settings = dict(settings)
    password = settings.pop("password", "")
    config = store.load_config()
    if not store.set_secret("git", "password", password):
        return False
    config["app_settings"]["git_sync"] = settings
    return store.save_config(config)


def _get_auth_remote_url() -> Optional[str]:
    """
    获取带认证信息的远程 URL。
    从 git repo 的实际 remote 读取 URL，如果是 HTTPS 且设置了用户名密码，将凭据嵌入。
    """
    settings = get_git_settings()
    username = settings.get("username", "")
    password = settings.get("password", "")

    # 从 repo 读取实际的 remote URL
    try:
        with closing(_get_repo()) as repo:
            if not repo.remotes:
                return None
            remote_url = repo.remotes.origin.url
    except Exception:
        return None

    if not remote_url:
        return None

    # 只对 HTTPS URL 注入凭据
    if remote_url.startswith("https://") and username and password:
        # 先移除 URL 中可能已有的凭据
        clean_url = _sanitize_remote_url(remote_url)
        encoded_user = quote(username, safe='')
        encoded_pass = quote(password, safe='')
        return clean_url.replace("https://", f"https://{encoded_user}:{encoded_pass}@", 1)

    return _sanitize_remote_url(remote_url)


def _is_auth_error(error: Exception) -> bool:
    """判断是否是认证错误"""
    err_str = str(error).lower()
    auth_keywords = ['authentication', 'unauthorized', '401', '403', 'permission denied',
                     'could not read username', 'invalid credentials', 'logon failed',
                     'fatal: could not read password']
    return any(kw in err_str for kw in auth_keywords)


def get_commit_history(max_count: int = 30) -> list:
    """获取 Git 提交历史"""
    if not is_git_available():
        return []
    repo = None
    try:
        if not is_repo_initialized():
            return []
        repo = _get_repo()
        commits = []
        try:
            for commit in repo.iter_commits(max_count=max_count):
                commits.append({
                    'sha': commit.hexsha,
                    'sha_short': commit.hexsha[:7],
                    'message': commit.message.strip(),
                    'author': str(commit.author),
                    'date': commit.committed_datetime.isoformat(),
                })
        except Exception:
            pass
        return commits
    except Exception as e:
        print(f"[Git] 获取提交历史失败: {e}")
        return []
    finally:
        if repo is not None:
            repo.close()


def preview_changes(mode):
    """Compare each side with the common ancestor without touching the work tree."""
    from .backup import ChangePreview, MAX_BACKUP_FILE_SIZE
    repo = None
    try:
        if mode not in ('commit', 'push', 'pull', 'sync') or not is_repo_initialized():
            return False, '请先初始化仓库'
        repo = _get_repo()
        root = get_sync_repo_path().resolve()
        plan = ChangePreview()
        head = repo.head.commit if repo.head.is_valid() else None
        base = head
        remote = None
        if mode != 'commit':
            url = _get_auth_remote_url()
            if not url:
                return False, '未配置远程仓库'
            branch = repo.active_branch.name
            if repo.git.ls_remote('--heads', url, 'refs/heads/' + branch).strip():
                repo.git.fetch('--no-tags', url, 'refs/heads/' + branch)
                remote = repo.commit('FETCH_HEAD')
            bases = repo.merge_base(head, remote) if head and remote else []
            base = bases[0] if bases else None
        def blobs(commit):
            return {b.path: b for b in commit.tree.traverse() if b.type == 'blob'} if commit else {}
        def read(blob):
            if blob is None:
                return None
            if blob.size > MAX_BACKUP_FILE_SIZE:
                raise ValueError('文件过大，无法比较')
            return blob.data_stream.read()
        prior = blobs(base)
        def compare(label, target):
            for name in sorted(prior.keys() | target.keys()):
                old, new = prior.get(name), target.get(name)
                if old and new and old.hexsha == new.hexsha:
                    continue
                plan.add(label + name, read(old), read(new))
        if remote and mode in ('pull', 'sync'):
            compare('远程变动 · ', blobs(remote))
        if mode == 'push':
            compare('本地提交 · ', blobs(head))
        else:
            paths = set(repo.untracked_files) | {name for name, _ in repo.index.entries}
            for name in sorted(paths | prior.keys()):
                path = (root / name).resolve()
                if not path.is_relative_to(root):
                    raise ValueError('配置路径无效')
                before = read(prior.get(name))
                if path.is_file() and path.stat().st_size > MAX_BACKUP_FILE_SIZE:
                    raise ValueError('文件过大，无法比较')
                after = path.read_bytes() if path.is_file() else None
                if before != after:
                    plan.add('本地变动 · ' + name, before, after)
        return True, plan.result()
    except Exception as exc:
        return False, _safe_error(exc)
    finally:
        if repo is not None:
            repo.close()


def _commit_preview(commit):
    from .backup import ChangePreview
    from .webdav_sync import _sync_files
    root = get_sync_repo_path().resolve()
    plan = ChangePreview()
    incoming = set()
    for blob in commit.tree.traverse():
        if blob.type != 'blob':
            continue
        path = (root / blob.path).resolve()
        if not path.is_relative_to(root):
            raise ValueError('文件超出配置目录')
        incoming.add(path)
        if blob.size > 64 * 1024 * 1024:
            raise ValueError('提交包含超大文件，无法预览')
        plan.add(blob.path, path.read_bytes() if path.is_file() else None, blob.data_stream.read())
    # git checkout <revision> -- . uses overlay semantics.
    for path in _sync_files(root):
        if path.resolve() not in incoming:
            plan.files.append({'name': path.relative_to(root).as_posix(), 'action': '保留', 'diff': ''})
    return plan.result()


def restore_to_commit(sha: str, *, preview=False, revision=None) -> Tuple[bool, Any]:
    """恢复到指定的 Git 提交"""
    if not is_git_available():
        return False, "Git 模块不可用"
    repo = None
    try:
        if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-fA-F]{7,40}', sha):
            return False, "提交 SHA 不合法"
        if not is_repo_initialized():
            return False, "仓库未初始化"
        repo = _get_repo()
        try:
            target_commit = repo.commit(sha)
        except Exception:
            return False, "提交不存在"
        if preview or revision:
            plan = _commit_preview(target_commit)
            if preview:
                return True, plan
            if plan['revision'] != revision:
                return False, '配置已变化，请重新预览'
        # 先提交当前更改（如果有），避免丢失
        try:
            status = repo.git.execute(['git', 'status', '--porcelain'], with_extended_output=False)
            if status.strip():
                saved, save_message = commit_changes(f"自动保存（恢复到 {target_commit.hexsha[:7]} 前）")
                if not saved:
                    return False, f"恢复前保存当前更改失败: {save_message}"
        except Exception as e:
            return False, f"恢复前检查当前更改失败: {_safe_error(e)}"
        # 恢复到指定提交
        repo.git.checkout(target_commit.hexsha, '--', '.')
        # 提交恢复操作
        if repo.is_dirty(untracked_files=True):
            repo.git.add(A=True)
            repo.index.commit(f"恢复到提交 {target_commit.hexsha[:7]}")
        return True, f"已恢复到提交 {target_commit.hexsha[:7]}"
    except Exception as e:
        return False, f"恢复失败: {_safe_error(e)}"
    finally:
        if repo is not None:
            repo.close()
