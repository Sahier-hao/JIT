"""Master-key storage lifecycle: local data dir, permissions and recovery."""
from __future__ import annotations

import base64
import ctypes
import os
import stat
import sys
import threading
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.errors import BaselineError
from jit_baseline.services import deepseek_secrets
from jit_baseline.services.deepseek_secrets import DeepSeekKeyService, SecretBox

TEST_KEY = 'sk-' + 'test-only-' + 'x' * 24
USERNAME = 'alice'
REPO_ROOT = Path(__file__).resolve().parents[2]

ACL_SIZE_INFORMATION = 2
DACL_SECURITY_INFORMATION = 0x00000004
SE_FILE_OBJECT = 1


@pytest.fixture(autouse=True)
def clean_secret_environment(monkeypatch):
    """Never read real key settings for these tests."""
    for name in ('JIT_SECRET_KEY', 'JIT_SECRET_KEY_FILE', 'JIT_CATALOG_DATABASE'):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def key_service(tmp_path):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    with storage.connection(write=True) as db:
        db.execute(
            'INSERT INTO user_account(username,salt,password_hash,created_at) '
            'VALUES (?,?,?,?)', (USERNAME, '0' * 32, 'x', 0.0))
    path = tmp_path / 'local' / 'jit-secret.key'
    service = DeepSeekKeyService(storage, box=SecretBox(path))
    return service, path


def _valid_key(value: bytes) -> bool:
    return deepseek_secrets._decode_fernet_key(value) is not None


def _dacl_sids(path: Path) -> set[str]:
    """Return the SIDs of standard allow/deny ACEs on a Windows path."""
    class AclSizeInformation(ctypes.Structure):
        _fields_ = [
            ('AceCount', ctypes.c_ulong),
            ('AclBytesInUse', ctypes.c_ulong),
            ('AclBytesFree', ctypes.c_ulong),
        ]

    class AceHeader(ctypes.Structure):
        _fields_ = [
            ('AceType', ctypes.c_ubyte),
            ('AceFlags', ctypes.c_ubyte),
            ('AceSize', ctypes.c_ushort),
        ]

    from ctypes import wintypes

    advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi32.GetNamedSecurityInfoW.argtypes = (
        wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p))
    advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.GetAclInformation.argtypes = (
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_int)
    advapi32.GetAclInformation.restype = wintypes.BOOL
    advapi32.GetAce.argtypes = (
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
    advapi32.GetAce.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = (
        ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = (wintypes.HANDLE,)

    dacl = ctypes.c_void_p()
    descriptor = ctypes.c_void_p()
    result = advapi32.GetNamedSecurityInfoW(
        str(path), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
        None, None, ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if result != 0:
        pytest.fail(f'GetNamedSecurityInfoW failed: {result}')
    try:
        info = AclSizeInformation()
        if not advapi32.GetAclInformation(
                dacl, ctypes.byref(info), ctypes.sizeof(info),
                ACL_SIZE_INFORMATION):
            pytest.fail('GetAclInformation failed')
        sids = set()
        for index in range(info.AceCount):
            ace = ctypes.c_void_p()
            if not advapi32.GetAce(dacl, index, ctypes.byref(ace)):
                pytest.fail('GetAce failed')
            header = ctypes.cast(ace, ctypes.POINTER(AceHeader)).contents
            if header.AceType not in (0, 1):
                continue
            text = wintypes.LPWSTR()
            if not advapi32.ConvertSidToStringSidW(
                    ctypes.c_void_p(ace.value + 8), ctypes.byref(text)):
                pytest.fail('ConvertSidToStringSidW failed')
            try:
                sids.add(text.value)
            finally:
                kernel32.LocalFree(text)
        return sids
    finally:
        kernel32.LocalFree(descriptor)


def test_default_key_path_is_outside_repository(monkeypatch, tmp_path):
    monkeypatch.setenv('JIT_CATALOG_DATABASE', str(tmp_path / 'catalog.sqlite3'))
    path = deepseek_secrets.default_key_path()
    assert path.name == 'jit-secret.key'
    assert REPO_ROOT not in path.parents
    if os.name == 'nt':
        root = Path(os.environ['LOCALAPPDATA']) / 'JIT'
    elif sys.platform == 'darwin':
        root = Path.home() / 'Library' / 'Application Support' / 'JIT'
    else:
        base = os.environ.get('XDG_DATA_HOME')
        root = (Path(base).expanduser() if base
                else Path.home() / '.local' / 'share') / 'JIT'
    assert path.parent == root


def test_explicit_key_file_uses_private_permissions(tmp_path):
    path = tmp_path / 'secrets' / 'jit-secret.key'
    key = SecretBox(path)._material()
    assert _valid_key(key)
    assert path.read_bytes().strip() == key
    assert list(path.parent.iterdir()) == [path]
    if os.name == 'nt':
        assert _dacl_sids(path) == {deepseek_secrets._windows_sid()}
    else:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_existing_key_file_is_reused(tmp_path):
    path = tmp_path / 'jit-secret.key'
    first = SecretBox(path)._material()
    second = SecretBox(path)._material()
    assert first == second == path.read_bytes().strip()


def test_environment_master_key_wins_without_writing(tmp_path, monkeypatch):
    configured = base64.urlsafe_b64encode(b'1' * 32).decode()
    monkeypatch.setenv('JIT_SECRET_KEY', configured)
    path = tmp_path / 'jit-secret.key'
    assert SecretBox(path)._material() == configured.encode()
    assert not path.exists()


def test_key_file_environment_overrides_constructor(tmp_path, monkeypatch):
    configured = tmp_path / 'from-env' / 'jit-secret.key'
    monkeypatch.setenv('JIT_SECRET_KEY_FILE', str(configured))
    explicit = tmp_path / 'from-constructor.key'
    key = SecretBox(explicit)._material()
    assert configured.read_bytes().strip() == key
    assert not explicit.exists()


def test_concurrent_initialization_returns_one_key(tmp_path):
    path = tmp_path / 'secrets' / 'jit-secret.key'
    workers = 16
    barrier = threading.Barrier(workers)
    keys: list[bytes] = []
    failures: list[BaseException] = []

    def create():
        try:
            barrier.wait(timeout=10)
            keys.append(SecretBox(path)._material())
        except BaseException as exc:  # pragma: no cover - asserted below
            failures.append(exc)

    threads = [threading.Thread(target=create) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert failures == []
    assert len(keys) == workers
    assert len(set(keys)) == 1
    assert path.read_bytes().strip() == keys[0]
    assert [item.name for item in path.parent.iterdir()] == ['jit-secret.key']


def test_final_key_path_never_exposes_partial_content(tmp_path, monkeypatch):
    path = tmp_path / 'secrets' / 'jit-secret.key'
    original = deepseek_secrets._publish_key_file

    def delayed_publish(temp, target):
        assert not target.exists()
        assert _valid_key(temp.read_bytes())
        if os.name == 'nt':
            assert _dacl_sids(temp) == {deepseek_secrets._windows_sid()}
        else:
            assert stat.S_IMODE(temp.stat().st_mode) == 0o600
        return original(temp, target)

    monkeypatch.setattr(deepseek_secrets, '_publish_key_file', delayed_publish)
    key = SecretBox(path)._material()
    assert path.read_bytes().strip() == key


@pytest.mark.parametrize('content', [b'', b'not a fernet key', b'x' * 12])
def test_invalid_key_file_is_quarantined_not_hashed(tmp_path, content):
    path = tmp_path / 'jit-secret.key'
    path.write_bytes(content)
    key = SecretBox(path)._material()
    assert _valid_key(key)
    assert key != deepseek_secrets._normalize_key(content)
    assert path.read_bytes().strip() == key
    backups = list(tmp_path.glob('jit-secret.key.corrupt-*'))
    assert len(backups) == 1
    assert backups[0].read_bytes() == content
    if os.name == 'nt':
        assert _dacl_sids(backups[0]) == {deepseek_secrets._windows_sid()}
    else:
        assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600
    assert sorted(item.name for item in tmp_path.iterdir()) == sorted(
        ['jit-secret.key', backups[0].name])


def test_missing_key_file_prompts_reentry_and_recovers(key_service):
    service, path = key_service
    service.save(USERNAME, TEST_KEY, 'deepseek-chat')
    path.unlink()
    status = service.status(USERNAME)
    assert status['needsReentry'] is True
    with pytest.raises(BaselineError) as caught:
        service.credentials(USERNAME)
    assert caught.value.code == 'DEEPSEEK_KEY_UNREADABLE'
    service.save(USERNAME, TEST_KEY, 'deepseek-chat')
    assert service.credentials(USERNAME)[0] == TEST_KEY


def test_corrupt_key_file_prompts_reentry_and_recovers(key_service):
    service, path = key_service
    service.save(USERNAME, TEST_KEY, 'deepseek-chat')
    path.write_bytes(b'')
    status = service.status(USERNAME)
    assert status['needsReentry'] is True
    with pytest.raises(BaselineError) as caught:
        service.credentials(USERNAME)
    assert caught.value.code == 'DEEPSEEK_KEY_UNREADABLE'
    service.save(USERNAME, TEST_KEY, 'deepseek-chat')
    assert service.credentials(USERNAME)[0] == TEST_KEY
    assert list(path.parent.glob('jit-secret.key.corrupt-*'))


def test_database_directory_key_is_never_imported(monkeypatch, tmp_path):
    monkeypatch.setattr(deepseek_secrets, '_user_data_directory',
                        lambda: tmp_path / 'local')
    legacy_db = tmp_path / 'legacy' / 'catalog.sqlite3'
    legacy_db.parent.mkdir()
    legacy_key = Fernet.generate_key()
    (legacy_db.parent / 'jit-secret.key').write_bytes(legacy_key)
    monkeypatch.setenv('JIT_CATALOG_DATABASE', str(legacy_db))

    key = SecretBox()._material()
    assert key != legacy_key
    target = tmp_path / 'local' / 'jit-secret.key'
    assert target.read_bytes().strip() == key
    assert (legacy_db.parent / 'jit-secret.key').read_bytes() == legacy_key


@pytest.mark.skipif(os.name != 'nt', reason='Windows ACL only')
def test_windows_default_dir_and_key_are_user_only(monkeypatch, tmp_path):
    monkeypatch.setattr(deepseek_secrets, '_user_data_directory',
                        lambda: tmp_path / 'local')
    path = deepseek_secrets.default_key_path()
    key = SecretBox()._material()
    assert _valid_key(key)
    sid = deepseek_secrets._windows_sid()
    assert _dacl_sids(path.parent) == {sid}
    assert _dacl_sids(path) == {sid}


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permissions only')
def test_posix_default_dir_and_key_are_private(monkeypatch, tmp_path):
    monkeypatch.setattr(deepseek_secrets, '_user_data_directory',
                        lambda: tmp_path / 'local')
    path = deepseek_secrets.default_key_path()
    key = SecretBox()._material()
    assert _valid_key(key)
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_ciphertext_roundtrip_and_masking(key_service):
    service, path = key_service
    status = service.save(USERNAME, TEST_KEY, 'deepseek-reasoner')
    assert status['maskedKey'] == 'sk-…' + TEST_KEY[-4:]
    assert status['model'] == 'deepseek-reasoner'
    assert service.credentials(USERNAME) == (TEST_KEY, 'deepseek-reasoner')
    assert TEST_KEY not in path.read_bytes().decode('ascii', 'ignore')
