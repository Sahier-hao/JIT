"""Server-side personal review work persistence with account isolation.

The browser keeps a local working copy and recovery copy; this service is the
cross-device source of truth. Every write is scoped to the authenticated account
and uses an optimistic revision. Rounds, questions, drafts and reading progress
are stored inside the validated work payload so old and new rounds keep their
original structure.
"""
from __future__ import annotations

import json
import re

from ..catalog_storage import utc_now
from ..errors import BaselineError
from ..api_errors import RequestError

MAX_WORK_BYTES = 2 * 1024 * 1024
MAX_WORKS = 500
MAX_ROUNDS = 100
MAX_QUESTIONS = 500
MAX_SCRATCH = 200_000
KEY_PATTERN = re.compile(r'^[^/#\s]{1,100}/[^/#\s]{1,100}#[0-9]{1,12}$')


def _invalid(reason):
    raise BaselineError('REVIEW_WORK_INVALID', f'工作单无效：{reason}')


def parse_key(value):
    if not isinstance(value, str) or not KEY_PATTERN.fullmatch(value):
        _invalid('工作单标识必须为 owner/repository#number')
    owner, rest = value.split('/', 1)
    name, number = rest.rsplit('#', 1)
    return owner, name, int(number)


def validate_work(key, work):
    """Validate the fields the server stores and returns a normalized copy."""
    if not isinstance(work, dict):
        _invalid('根节点必须是对象')
    owner, name, number = parse_key(key)
    if work.get('key') != key:
        _invalid('工作单标识与路径不一致')
    if (not isinstance(work.get('owner'), str) or work['owner'].lower() != owner.lower()
            or not isinstance(work.get('name'), str) or work['name'].lower() != name.lower()
            or isinstance(work.get('number'), bool) or work.get('number') != number):
        _invalid('工作单所属 PR 与标识不一致')
    rounds = work.get('rounds')
    if not isinstance(rounds, dict) or not rounds or len(rounds) > MAX_ROUNDS:
        _invalid('版本轮次为空或过多')
    latest, viewed = work.get('latestSnapshotId'), work.get('viewedSnapshotId')
    if latest not in rounds or viewed not in rounds:
        _invalid('最近或正在阅读的版本不在轮次中')
    for snapshot_id, round_value in rounds.items():
        if not isinstance(snapshot_id, str) or not snapshot_id:
            _invalid('版本标识无效')
        if not isinstance(round_value, dict):
            _invalid('轮次必须是对象')
        source = round_value.get('source')
        if not isinstance(source, dict) or source.get('snapshotId') != snapshot_id:
            _invalid('轮次来源与版本不一致')
        questions = round_value.get('questions')
        if not isinstance(questions, list) or len(questions) > MAX_QUESTIONS:
            _invalid('问题列表无效')
        for question in questions:
            if not isinstance(question, dict) or not isinstance(question.get('id'), str):
                _invalid('问题条目无效')
        progress = round_value.get('progress')
        if not isinstance(progress, dict):
            _invalid('阅读进度无效')
        scratch = round_value.get('scratch', '')
        if not isinstance(scratch, str) or len(scratch) > MAX_SCRATCH:
            _invalid('个人笔记过长或类型无效')
    if not isinstance(work.get('interest'), str) or work['interest'] not in ('active', 'paused', 'ended'):
        _invalid('关注状态无效')
    if isinstance(work.get('revision'), bool) or not isinstance(work.get('revision'), int):
        _invalid('本地修订号无效')
    try:
        encoded = json.dumps(work, ensure_ascii=False, allow_nan=False,
                             sort_keys=True, separators=(',', ':'))
    except (TypeError, ValueError) as exc:
        raise BaselineError('REVIEW_WORK_INVALID', '工作单无效：包含不可序列化的数值') from exc
    if len(encoded.encode('utf-8')) > MAX_WORK_BYTES:
        raise BaselineError('REVIEW_WORK_LIMIT', '工作单超过 2 MiB 上限')
    return work


class ReviewWorkService:
    def __init__(self, storage):
        self.storage = storage

    def list(self, username):
        with self.storage.connection() as db:
            rows = db.execute(
                'SELECT work_key,revision,payload_json,saved_at FROM review_work '
                'WHERE username=? ORDER BY updated_at DESC, work_key',
                (username,),
            ).fetchall()
        works = []
        for row in rows:
            try:
                work = json.loads(row['payload_json'])
            except (TypeError, ValueError) as exc:
                raise BaselineError('STORAGE_UNAVAILABLE', '工作单内容不可用') from exc
            works.append({
                'key': row['work_key'],
                'revision': row['revision'],
                'savedAt': row['saved_at'],
                'work': work,
            })
        return {'works': works[:MAX_WORKS]}

    def save(self, username, key, expected_revision, work, *, force=False):
        validate_work(key, work)
        if expected_revision is not None and (
                isinstance(expected_revision, bool) or not isinstance(expected_revision, int)
                or expected_revision < 0):
            _invalid('期望修订号必须是非负整数')
        if type(force) is not bool:
            _invalid('force 必须是布尔值')
        saved_at = utc_now()
        work = {**work, 'savedAt': saved_at}
        encoded = json.dumps(work, ensure_ascii=False, allow_nan=False, sort_keys=True)
        with self.storage.connection(write=True) as db:
            row = db.execute(
                'SELECT revision FROM review_work WHERE username=? AND work_key=?',
                (username, key),
            ).fetchone()
            if row is None:
                if expected_revision not in (None, 0):
                    raise RequestError('REVIEW_WORK_CONFLICT')
                revision = 1
                db.execute(
                    'INSERT INTO review_work(username,work_key,revision,payload_json,saved_at,updated_at) '
                    'VALUES (?,?,?,?,?,?)',
                    (username, key, revision, encoded, saved_at, saved_at),
                )
            else:
                current = row['revision']
                if not force and expected_revision != current:
                    raise RequestError('REVIEW_WORK_CONFLICT')
                revision = current + 1
                db.execute(
                    'UPDATE review_work SET revision=?,payload_json=?,saved_at=?,updated_at=? '
                    'WHERE username=? AND work_key=? AND revision=?',
                    (revision, encoded, saved_at, saved_at, username, key, current),
                )
        return {'key': key, 'revision': revision, 'savedAt': saved_at, 'work': work}

    def import_works(self, username, works):
        if not isinstance(works, list) or not works or len(works) > 50:
            _invalid('导入必须包含 1 到 50 个工作单')
        created, skipped = [], []
        for item in works:
            if not isinstance(item, dict) or not isinstance(item.get('key'), str):
                _invalid('导入条目缺少工作单标识')
            key = item['key']
            validate_work(key, item.get('work'))
            saved_at = utc_now()
            work = {**item['work'], 'savedAt': saved_at}
            encoded = json.dumps(work, ensure_ascii=False, allow_nan=False, sort_keys=True)
            with self.storage.connection(write=True) as db:
                row = db.execute(
                    'SELECT revision FROM review_work WHERE username=? AND work_key=?',
                    (username, key),
                ).fetchone()
                if row is not None:
                    skipped.append({'key': key, 'revision': row['revision']})
                    continue
                db.execute(
                    'INSERT INTO review_work(username,work_key,revision,payload_json,saved_at,updated_at) '
                    'VALUES (?,?,?,?,?,?)',
                    (username, key, 1, encoded, saved_at, saved_at),
                )
            created.append({'key': key, 'revision': 1, 'savedAt': saved_at})
        return {'created': created, 'skipped': skipped}

    def reminder_reads(self, username):
        with self.storage.connection() as db:
            rows = db.execute(
                'SELECT event_id FROM review_reminder_read WHERE username=? ORDER BY read_at',
                (username,),
            ).fetchall()
        return {'eventIds': [row['event_id'] for row in rows]}

    def mark_reminders(self, username, event_ids):
        if not isinstance(event_ids, list) or len(event_ids) > 1000 or any(
                not isinstance(value, str) or not value or len(value) > 300
                for value in event_ids):
            _invalid('提醒标识列表无效')
        read_at = utc_now()
        with self.storage.connection(write=True) as db:
            db.executemany(
                'INSERT OR IGNORE INTO review_reminder_read(username,event_id,read_at) VALUES (?,?,?)',
                [(username, value, read_at) for value in dict.fromkeys(event_ids)],
            )
        return self.reminder_reads(username)
