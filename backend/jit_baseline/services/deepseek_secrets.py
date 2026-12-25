"""使用 Fernet 加密的每用户 DeepSeek 凭据。

主密钥来自 ``JIT_SECRET_KEY`` 或版本控制之外的密钥文件。未显式配置时，文件位于当前用户的本地数据目录，且仅该用户可读：POSIX 模式 ``0600``，Windows ACL 仅限当前 SID。文件先写入私有临时文件再原子发布，确保其他进程不会看到空文件或写了一半的主密钥。只存储密文和最后四个字符。
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
import stat
import sys
import threading
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from ..catalog_storage import utc_now
from ..errors import BaselineError

logger = logging.getLogger(__name__)

BASE_URL = 'https://api.deepseek.com'
MODELS = ('deepseek-chat', 'deepseek-reasoner')
DEFAULT_MODEL = 'deepseek-chat'
KEY_MIN_LENGTH = 16
KEY_MAX_LENGTH = 512
VERIFY_STATUSES = (
    'available', 'invalid', 'insufficient-balance', 'rate-limited',
    'unavailable', 'timeout',
)
KEY_FILE_NAME = 'jit-secret.key'
APP_DIRECTORY = 'JIT'
SETTLE_SECONDS = 0.5
INIT_DEADLINE_SECONDS = 3.0
RETRY_INTERVAL_SECONDS = 0.02


def _user_data_directory() -> Path:
    """返回仓库之外的每用户应用目录。"""
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA')
        root = Path(base) if base else Path.home() / 'AppData' / 'Local'
    elif sys.platform == 'darwin':
        root = Path.home() / 'Library' / 'Application Support'
    else:
        base = os.environ.get('XDG_DATA_HOME')
        root = Path(base).expanduser() if base else Path.home() / '.local' / 'share'
    return root / APP_DIRECTORY


def default_key_path() -> Path:
    """解析配置的或每用户的主密钥文件，位置在仓库之外。"""
    configured = os.environ.get('JIT_SECRET_KEY_FILE')
    if configured:
        return Path(configured).expanduser()
    return _user_data_directory() / KEY_FILE_NAME


def _decode_fernet_key(raw: bytes) -> bytes | None:
    """返回规范 Fernet 密钥；内容为空或无效时返回 ``None``。"""
    value = raw.strip()
    if not value:
        return None
    try:
        decoded = base64.urlsafe_b64decode(value)
    except (ValueError, TypeError):
        return None
    if len(decoded) != 32 or base64.urlsafe_b64encode(decoded) != value:
        return None
    return value


def _normalize_key(value: bytes | str) -> bytes:
    """接受 Fernet 密钥，或从任意口令派生密钥。"""
    raw = value.encode('utf-8') if isinstance(value, str) else value
    raw = raw.strip()
    decoded = _decode_fernet_key(raw)
    if decoded is not None:
        return decoded
    digest = hashlib.sha256(raw).digest()
    return base64.urlsafe_b64encode(digest)


_WINDOWS_SID: str | None = None


def _windows_sid() -> str:
    """返回当前进程令牌的用户 SID，不依赖 PATH。"""
    global _WINDOWS_SID
    if _WINDOWS_SID:
        return _WINDOWS_SID
    import ctypes
    from ctypes import wintypes

    token_query = 0x0008
    token_user = 1
    advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD))
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = (
        ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), token_query, ctypes.byref(token)):
        raise OSError(ctypes.get_last_error(), 'OpenProcessToken failed')
    try:
        length = wintypes.DWORD()
        advapi32.GetTokenInformation(
            token, token_user, None, 0, ctypes.byref(length))
        buffer = ctypes.create_string_buffer(length.value)
        if not advapi32.GetTokenInformation(
                token, token_user, buffer, length, ctypes.byref(length)):
            raise OSError(ctypes.get_last_error(), 'GetTokenInformation failed')
        sid_pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        text = wintypes.LPWSTR()
        if not advapi32.ConvertSidToStringSidW(
                ctypes.c_void_p(sid_pointer), ctypes.byref(text)):
            raise OSError(
                ctypes.get_last_error(), 'ConvertSidToStringSidW failed')
        try:
            sid = text.value
        finally:
            kernel32.LocalFree(text)
    finally:
        kernel32.CloseHandle(token)
    if not sid or not sid.startswith('S-1-'):
        raise OSError('current user SID unavailable')
    _WINDOWS_SID = sid
    return sid


def _windows_set_private_acl(path: Path, *, directory: bool) -> None:
    """用一个授予当前用户完全控制权的 ACE 替换 DACL。"""
    import ctypes
    from ctypes import wintypes

    se_file_object = 1
    dacl_security_information = 0x00000004
    protected_dacl = 0x80000000
    acl_revision = 2
    descriptor_revision = 1
    file_all_access = 0x001F01FF
    object_inherit = 0x1
    container_inherit = 0x2

    class SecurityDescriptor(ctypes.Structure):
        _fields_ = [
            ('Revision', ctypes.c_ubyte), ('Sbz1', ctypes.c_ubyte),
            ('Control', ctypes.c_ushort), ('Owner', ctypes.c_void_p),
            ('Group', ctypes.c_void_p), ('Sacl', ctypes.c_void_p),
            ('Dacl', ctypes.c_void_p),
        ]

    advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi32.ConvertStringSidToSidW.argtypes = (
        wintypes.LPWSTR, ctypes.POINTER(ctypes.c_void_p))
    advapi32.ConvertStringSidToSidW.restype = wintypes.BOOL
    advapi32.GetLengthSid.argtypes = (ctypes.c_void_p,)
    advapi32.GetLengthSid.restype = wintypes.DWORD
    advapi32.InitializeAcl.argtypes = (
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD)
    advapi32.InitializeAcl.restype = wintypes.BOOL
    advapi32.AddAccessAllowedAceEx.argtypes = (
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        ctypes.c_void_p)
    advapi32.AddAccessAllowedAceEx.restype = wintypes.BOOL
    advapi32.InitializeSecurityDescriptor.argtypes = (
        ctypes.c_void_p, wintypes.DWORD)
    advapi32.InitializeSecurityDescriptor.restype = wintypes.BOOL
    advapi32.SetSecurityDescriptorDacl.argtypes = (
        ctypes.c_void_p, wintypes.BOOL, ctypes.c_void_p, wintypes.BOOL)
    advapi32.SetSecurityDescriptorDacl.restype = wintypes.BOOL
    advapi32.SetNamedSecurityInfoW.argtypes = (
        wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    advapi32.SetNamedSecurityInfoW.restype = wintypes.DWORD
    kernel32.LocalFree.argtypes = (wintypes.HANDLE,)

    sid = ctypes.c_void_p()
    if not advapi32.ConvertStringSidToSidW(_windows_sid(), ctypes.byref(sid)):
        raise OSError(ctypes.get_last_error(), 'ConvertStringSidToSidW failed')
    try:
        acl_size = 16 + advapi32.GetLengthSid(sid)
        buffer = (ctypes.c_uint32 * ((acl_size + 3) // 4))()
        acl = ctypes.cast(buffer, ctypes.c_void_p)
        if not advapi32.InitializeAcl(acl, acl_size, acl_revision):
            raise OSError(ctypes.get_last_error(), 'InitializeAcl failed')
        inherit = (object_inherit | container_inherit) if directory else 0
        if not advapi32.AddAccessAllowedAceEx(
                acl, acl_revision, inherit, file_all_access, sid):
            raise OSError(
                ctypes.get_last_error(), 'AddAccessAllowedAceEx failed')
        descriptor = SecurityDescriptor()
        if not advapi32.InitializeSecurityDescriptor(
                ctypes.byref(descriptor), descriptor_revision):
            raise OSError(
                ctypes.get_last_error(), 'InitializeSecurityDescriptor failed')
        if not advapi32.SetSecurityDescriptorDacl(
                ctypes.byref(descriptor), True, acl, False):
            raise OSError(
                ctypes.get_last_error(), 'SetSecurityDescriptorDacl failed')
        result = 0
        for attempt in range(5):
            result = advapi32.SetNamedSecurityInfoW(
                os.fspath(path), se_file_object,
                dacl_security_information | protected_dacl, None, None, acl, None)
            if result not in (32, 33) or attempt == 4:
                break
            time.sleep(RETRY_INTERVAL_SECONDS)
        if result != 0:
            raise OSError(result, 'SetNamedSecurityInfoW failed')
    finally:
        kernel32.LocalFree(sid)


def _restrict_permissions(path: Path, *, directory: bool = False) -> None:
    """将密钥文件或其目录限制为仅当前用户可访问。"""
    try:
        if os.name == 'nt':
            _windows_set_private_acl(path, directory=directory)
        else:
            os.chmod(path, 0o700 if directory else 0o600)
    except OSError as exc:
        raise BaselineError(
            'STORAGE_UNAVAILABLE', '本机密钥文件权限无法限制') from exc


def _ensure_directory(path: Path, *, private: bool) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        raise BaselineError('STORAGE_UNAVAILABLE', '本机密钥目录不可写') from exc
    if private:
        _restrict_permissions(path, directory=True)


def _read_key_file(path: Path, *, settle: float) -> tuple[str, bytes | None]:
    """读取有效密钥；短暂等待其他写入者完成，并区分缺失与损坏。"""
    deadline = time.monotonic() + settle
    while True:
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return ('missing', None)
        except OSError as exc:
            raise BaselineError(
                'STORAGE_UNAVAILABLE', '本机密钥文件不可读') from exc
        key = _decode_fernet_key(raw)
        if key is not None:
            return ('valid', key)
        if time.monotonic() >= deadline:
            return ('invalid', None)
        time.sleep(RETRY_INTERVAL_SECONDS)


def _quarantine_key_file(path: Path) -> Path | None:
    """把不可用的密钥文件移到一旁，使恢复过程保留证据。"""
    stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
    candidate = path.with_name(f'{path.name}.corrupt-{stamp}')
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f'{path.name}.corrupt-{stamp}-{counter}')
        counter += 1
    try:
        os.replace(path, candidate)
        _restrict_permissions(candidate)
    except OSError:
        return None
    return candidate


def _publish_key_file(temp: Path, path: Path) -> bool:
    """发布完整密钥文件，不覆盖并发创建的胜出文件。"""
    try:
        os.link(temp, path)
        return True
    except FileExistsError:
        return False
    except OSError:
        if os.name != 'nt':
            raise
        try:
            os.rename(temp, path)
        except FileExistsError:
            return False
        except PermissionError:
            if path.is_file():
                return False
            raise
        return True


def _write_key_atomically(path: Path, key: bytes) -> bool:
    """把密钥写入私有临时文件，然后原子发布。"""
    temp = path.with_name(
        f'.{path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp')
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, 'O_BINARY'):
        flags |= os.O_BINARY
    try:
        descriptor = os.open(temp, flags, 0o600)
        try:
            _restrict_permissions(temp)
            remaining = memoryview(key)
            while remaining:
                written = os.write(descriptor, remaining)
                if written <= 0:
                    raise OSError('short write')
                remaining = remaining[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        return _publish_key_file(temp, path)
    except BaselineError:
        raise
    except OSError as exc:
        raise BaselineError('STORAGE_UNAVAILABLE', '本机密钥文件不可写') from exc
    finally:
        try:
            os.unlink(temp)
        except OSError:
            pass


def _resolve_key_file(path: Path) -> bytes:
    """加载密钥文件，并从损坏或并发创建中恢复。"""
    deadline = time.monotonic() + INIT_DEADLINE_SECONDS
    while True:
        state, key = _read_key_file(path, settle=SETTLE_SECONDS)
        if state == 'valid' and key is not None:
            _restrict_permissions(path)
            return key
        if state == 'invalid':
            backup = _quarantine_key_file(path)
            if backup is not None:
                logger.warning(
                    '本机主密钥文件无效，已隔离为 %s 并重新生成；'
                    '已保存的 DeepSeek 密钥需要重新填写', backup.name)
            elif time.monotonic() < deadline:
                time.sleep(RETRY_INTERVAL_SECONDS)
                continue
        candidate = Fernet.generate_key()
        if _write_key_atomically(path, candidate):
            _restrict_permissions(path)
            return candidate
        if time.monotonic() >= deadline:
            raise BaselineError(
                'STORAGE_UNAVAILABLE', '本机密钥文件初始化失败')
        time.sleep(RETRY_INTERVAL_SECONDS)


class SecretBox:
    """加载或创建本地主密钥，不触碰仓库。"""

    def __init__(self, key_path: Path | None = None):
        self._explicit = key_path is not None
        self.key_path = (Path(key_path).expanduser()
                         if key_path is not None else default_key_path())
        self._lock = threading.Lock()
        self._cache_path: Path | None = None
        self._cache_signature: tuple[int, int, int, int] | None = None
        self._cache_key: bytes | None = None

    @staticmethod
    def _signature(path: Path) -> tuple[int, int, int, int] | None:
        try:
            info = path.stat()
        except OSError:
            return None
        return (info.st_ino, info.st_size, info.st_mtime_ns,
                stat.S_IMODE(info.st_mode))

    def _material(self) -> bytes:
        configured = os.environ.get('JIT_SECRET_KEY')
        if isinstance(configured, str) and configured.strip():
            return _normalize_key(configured)
        configured_file = os.environ.get('JIT_SECRET_KEY_FILE')
        path = (Path(configured_file).expanduser()
                if configured_file else self.key_path)
        managed = (not self._explicit and not configured_file
                   and path == _user_data_directory() / KEY_FILE_NAME)
        with self._lock:
            signature = self._signature(path)
            if (signature is not None and path == self._cache_path
                    and signature == self._cache_signature
                    and self._cache_key is not None):
                return self._cache_key
            _ensure_directory(path.parent, private=managed)
            key = _resolve_key_file(path)
            self._cache_path = path
            self._cache_key = key
            self._cache_signature = self._signature(path)
            return key

    def encrypt(self, value: str) -> str:
        return Fernet(self._material()).encrypt(value.encode('utf-8')).decode('ascii')

    def decrypt(self, token: str) -> str:
        try:
            return Fernet(self._material()).decrypt(token.encode('ascii')).decode('utf-8')
        except (InvalidToken, ValueError, UnicodeError) as exc:
            raise BaselineError(
                'DEEPSEEK_KEY_UNREADABLE',
                'DeepSeek 密钥无法解密，请在个人中心重新填写',
            ) from exc

    def mask(self, last4: str) -> str:
        return f'sk-…{last4}'


def validate_api_key(value) -> str:
    if not isinstance(value, str):
        raise BaselineError('INPUT_INVALID', '请输入 DeepSeek API Key')
    key = value.strip()
    if not KEY_MIN_LENGTH <= len(key) <= KEY_MAX_LENGTH:
        raise BaselineError(
            'INPUT_INVALID',
            f'DeepSeek API Key 须为 {KEY_MIN_LENGTH}–{KEY_MAX_LENGTH} 位',
        )
    if any(character.isspace() or ord(character) < 32 for character in key):
        raise BaselineError('INPUT_INVALID', 'DeepSeek API Key 不能包含空白或控制字符')
    return key


def validate_model(value) -> str:
    if value is None:
        return DEFAULT_MODEL
    if value not in MODELS:
        raise BaselineError('INPUT_INVALID', 'DeepSeek 模型只支持 deepseek-chat 或 deepseek-reasoner')
    return value


class DeepSeekKeyService:
    """为每个账户读写一条加密密钥记录。"""

    def __init__(self, storage, *, box: SecretBox | None = None):
        self.storage = storage
        self.box = box or SecretBox()

    def _row(self, username):
        with self.storage.connection() as db:
            return db.execute(
                'SELECT username,ciphertext,model,key_last4,created_at,updated_at,'
                'last_verified_at,last_verified_status FROM user_deepseek_key '
                'WHERE username=?',
                (username,),
            ).fetchone()

    def status(self, username):
        row = self._row(username)
        if row is None:
            return {
                'configured': False,
                'needsReentry': False,
                'maskedKey': None,
                'model': None,
                'baseUrl': BASE_URL,
                'models': list(MODELS),
                'lastVerifiedAt': None,
                'lastVerifiedStatus': None,
            }
        needs_reentry = False
        try:
            self.box.decrypt(row['ciphertext'])
        except BaselineError:
            needs_reentry = True
        return {
            'configured': True,
            'needsReentry': needs_reentry,
            'maskedKey': self.box.mask(row['key_last4']),
            'model': row['model'],
            'baseUrl': BASE_URL,
            'models': list(MODELS),
            'lastVerifiedAt': row['last_verified_at'],
            'lastVerifiedStatus': row['last_verified_status'],
        }

    def save(self, username, api_key, model):
        key = validate_api_key(api_key)
        selected = validate_model(model)
        ciphertext = self.box.encrypt(key)
        now = utc_now()
        with self.storage.connection(write=True) as db:
            db.execute('PRAGMA secure_delete=ON')
            db.execute(
                'INSERT INTO user_deepseek_key'
                '(username,ciphertext,model,key_last4,created_at,updated_at,'
                'last_verified_at,last_verified_status) VALUES (?,?,?,?,?,?,NULL,NULL) '
                'ON CONFLICT(username) DO UPDATE SET ciphertext=excluded.ciphertext,'
                'model=excluded.model,key_last4=excluded.key_last4,'
                'updated_at=excluded.updated_at,last_verified_at=NULL,'
                'last_verified_status=NULL',
                (username, ciphertext, selected, key[-4:], now, now),
            )
        return self.status(username)

    def delete(self, username):
        with self.storage.connection(write=True) as db:
            db.execute('PRAGMA secure_delete=ON')
            db.execute('DELETE FROM user_deepseek_key WHERE username=?', (username,))
            # 先提交删除，再回写并截断日志。活跃读事务可能暂时持有旧页。
            db.commit()
            db.execute('PRAGMA busy_timeout=1000')
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
        return self.status(username)

    def credentials(self, username):
        key, model, _ = self.verification_credentials(username)
        return key, model

    def verification_credentials(self, username):
        row = self._row(username)
        if row is None:
            raise BaselineError(
                'DEEPSEEK_KEY_REQUIRED',
                '请先在个人中心接入自己的 DeepSeek API Key',
            )
        return self.box.decrypt(row['ciphertext']), row['model'], row['ciphertext']

    def record_verification(self, username, status, ciphertext):
        if status not in VERIFY_STATUSES:
            return
        with self.storage.connection(write=True) as db:
            db.execute(
                'UPDATE user_deepseek_key SET last_verified_at=?,last_verified_status=? '
                'WHERE username=? AND ciphertext=?',
                (utc_now(), status, username, ciphertext),
            )
