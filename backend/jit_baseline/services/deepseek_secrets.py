"""Per-user DeepSeek credentials encrypted with Fernet.

The master key comes from ``JIT_SECRET_KEY`` or a local key file outside
version control. Only ciphertext and the last four characters are stored.
"""
from __future__ import annotations

import base64
import hashlib
import os
import stat
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from ..catalog_storage import utc_now
from ..errors import BaselineError
from ..storage.catalog_storage import DEFAULT_DATABASE

BASE_URL = 'https://api.deepseek.com'
MODELS = ('deepseek-chat', 'deepseek-reasoner')
DEFAULT_MODEL = 'deepseek-chat'
KEY_MIN_LENGTH = 16
KEY_MAX_LENGTH = 512
VERIFY_STATUSES = (
    'available', 'invalid', 'insufficient-balance', 'rate-limited',
    'unavailable', 'timeout',
)


def default_key_path() -> Path:
    configured = os.environ.get('JIT_SECRET_KEY_FILE')
    if configured:
        return Path(configured)
    database = os.environ.get('JIT_CATALOG_DATABASE')
    parent = Path(database).parent if database else DEFAULT_DATABASE.parent
    return parent / 'jit-secret.key'


def _normalize_key(value: bytes | str) -> bytes:
    """Accept a Fernet key or derive one from an arbitrary passphrase."""
    raw = value.encode('utf-8') if isinstance(value, str) else value
    raw = raw.strip()
    try:
        decoded = base64.urlsafe_b64decode(raw)
    except (ValueError, TypeError):
        decoded = b''
    if len(decoded) == 32 and base64.urlsafe_b64encode(decoded).strip() == raw:
        return raw
    digest = hashlib.sha256(raw).digest()
    return base64.urlsafe_b64encode(digest)


class SecretBox:
    """Load or create the local master key without touching the repository."""

    def __init__(self, key_path: Path | None = None):
        self.key_path = Path(key_path) if key_path is not None else default_key_path()

    def _material(self) -> bytes:
        configured = os.environ.get('JIT_SECRET_KEY')
        if isinstance(configured, str) and configured.strip():
            return _normalize_key(configured)
        path = Path(os.environ.get('JIT_SECRET_KEY_FILE') or self.key_path)
        if not path.is_file():
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                key = Fernet.generate_key()
                with path.open('xb') as handle:
                    handle.write(key)
            except FileExistsError:
                key = path.read_bytes().strip()
            except OSError as exc:
                raise BaselineError('STORAGE_UNAVAILABLE', '本机密钥文件不可写') from exc
            try:
                path.chmod(stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                # Windows ACLs may not map POSIX modes; the file still stays
                # outside version control and is only read by this service.
                pass
            return _normalize_key(key)
        try:
            return _normalize_key(path.read_bytes())
        except OSError as exc:
            raise BaselineError('STORAGE_UNAVAILABLE', '本机密钥文件不可读') from exc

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
    """Read and write one encrypted key row per account."""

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
            db.execute('DELETE FROM user_deepseek_key WHERE username=?', (username,))
        return self.status(username)

    def credentials(self, username):
        row = self._row(username)
        if row is None:
            raise BaselineError(
                'DEEPSEEK_KEY_REQUIRED',
                '请先在个人中心接入自己的 DeepSeek API Key',
            )
        return self.box.decrypt(row['ciphertext']), row['model']

    def record_verification(self, username, status):
        if status not in VERIFY_STATUSES:
            return
        with self.storage.connection(write=True) as db:
            db.execute(
                'UPDATE user_deepseek_key SET last_verified_at=?,last_verified_status=? '
                'WHERE username=?',
                (utc_now(), status, username),
            )
