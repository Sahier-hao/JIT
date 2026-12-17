"""Explicitly migrated catalog. Every connection is local to one operation."""
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path

from ..config import BACKEND
from ..data import sha256
from ..errors import BaselineError

DEFAULT_DATABASE = BACKEND / 'storage/catalog.sqlite3'
MIGRATIONS = ((1, Path(__file__).parent / 'migrations/001_catalog.sql'),
              (2, Path(__file__).parent / 'migrations/002_commit_data.sql'),
              (3, Path(__file__).parent / 'migrations/003_repository_sync.sql'),
              (4, Path(__file__).parent / 'migrations/004_repository.sql'),
              (5, Path(__file__).parent / 'migrations/005_analysis_context.sql'),
              (6, Path(__file__).parent / 'migrations/006_local_registration.sql'),
              (7, Path(__file__).parent / 'migrations/007_admin_and_model_selection.sql'),
              (8, Path(__file__).parent / 'migrations/008_model_policy.sql'),
              (9, Path(__file__).parent / 'migrations/009_sync_control.sql'),
              (10, Path(__file__).parent / 'migrations/010_repository_explanation.sql'),
              (11, Path(__file__).parent / 'migrations/011_repository_watch.sql'),
              (12, Path(__file__).parent / 'migrations/012_pr_review_sources.sql'),
              (13, Path(__file__).parent / 'migrations/013_analysis_sources.sql'),
              (14, Path(__file__).parent / 'migrations/014_project_trends.sql'),
              (15, Path(__file__).parent / 'migrations/015_pr_updates.sql'),
              (16, Path(__file__).parent / 'migrations/016_repository_overview.sql'),
              (17, Path(__file__).parent / 'migrations/017_commit_file_paths.sql'),
              (18, Path(__file__).parent / 'migrations/018_training_tasks.sql'),
              (19, Path(__file__).parent / 'migrations/019_pr_batches.sql'),
              (20, Path(__file__).parent / 'migrations/020_experiment_promotion.sql'),
              (21, Path(__file__).parent / 'migrations/021_model_package_imports.sql'),
              (22, Path(__file__).parent / 'migrations/022_label_evidence.sql'),
              (23, Path(__file__).parent / 'migrations/023_training_class_policy.sql'),
              (24, Path(__file__).parent / 'migrations/024_pr_candidates.sql'),
              (25, Path(__file__).parent / 'migrations/025_pr_batch_scope.sql'),
              (26, Path(__file__).parent / 'migrations/026_sync_feature_source.sql'),
              (27, Path(__file__).parent / 'migrations/027_dataset_source.sql'),
              (28, Path(__file__).parent / 'migrations/028_sync_algorithm.sql'),
              (29, Path(__file__).parent / 'migrations/029_training_partition_diagnostics.sql'),
              (30, Path(__file__).parent / 'migrations/030_split_presets.sql'),
              (31, Path(__file__).parent / 'migrations/031_dataset_build_tasks.sql'),
              (32, Path(__file__).parent / 'migrations/032_label_evidence_lines.sql'),
              (33, Path(__file__).parent / 'migrations/033_training_experiments.sql'),
              (34, Path(__file__).parent / 'migrations/034_user_accounts_and_ownership.sql'),
              (35, Path(__file__).parent / 'migrations/035_user_profile.sql'),
              (36, Path(__file__).parent / 'migrations/036_repository_sync_degrade_reasons.sql'),
              (37, Path(__file__).parent / 'migrations/037_label_maturity.sql'),
              (38, Path(__file__).parent / 'migrations/038_model_release_qualification.sql'),
              (39, Path(__file__).parent / 'migrations/039_model_release_channel.sql'),
              (40, Path(__file__).parent / 'migrations/040_user_dataset_builds.sql'),
              (41, Path(__file__).parent / 'migrations/041_dataset_sharing.sql'),
              (42, Path(__file__).parent / 'migrations/042_user_predictions.sql'),
              (43, Path(__file__).parent / 'migrations/043_repository_explanation_method.sql'),
              (44, Path(__file__).parent / 'migrations/044_model_sharing.sql'),
              (45, Path(__file__).parent / 'migrations/045_prediction_modes_and_sources.sql'),
              (46, Path(__file__).parent / 'migrations/046_pr_model_evidence.sql'),
              (47, Path(__file__).parent / 'migrations/047_dataset_build_text.sql'),
              (48, Path(__file__).parent / 'migrations/048_user_prediction_explanations.sql'),
              (49, Path(__file__).parent / 'migrations/049_explanation_narrative.sql'),
              (50, Path(__file__).parent / 'migrations/050_model_lifecycle.sql'),
              (51, Path(__file__).parent / 'migrations/051_feature_record_partition_index.sql'),
              (52, Path(__file__).parent / 'migrations/052_review_work.sql'),
              (53, Path(__file__).parent / 'migrations/053_check_publication.sql'),
              (54, Path(__file__).parent / 'migrations/054_defect_types.sql'),
              (55, Path(__file__).parent / 'migrations/055_semantic_serving.sql'),
              (56, Path(__file__).parent / 'migrations/056_calibration_registration_channel.sql'),
              (57, Path(__file__).parent / 'migrations/057_user_deepseek_ai_review.sql'))
VERSION = MIGRATIONS[-1][0]
LABEL_RULE = 'bugcount > 0; blank = 0'


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def storage_error():
    return BaselineError('STORAGE_UNAVAILABLE', '目录存储不可用，请检查初始化、版本或存储权限')


def _apply(db, path):
    for statement in Path(path).read_text(encoding='utf-8').split(';'):
        if statement.strip():
            db.execute(statement)


class CatalogStorage:
    def __init__(self, path=DEFAULT_DATABASE, *, timeout=5.0):
        self.path = Path(path).resolve()
        self.timeout = timeout

    def _connect(self, *, create=False):
        db = sqlite3.connect(self.path.as_uri() + ('?mode=rwc' if create else '?mode=rw'),
                             uri=True, timeout=self.timeout, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        # WAL keeps long-running reads from blocking writers (and vice versa);
        # busy_timeout absorbs short write bursts instead of failing immediately.
        db.execute('PRAGMA busy_timeout=10000')
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=NORMAL')
        if db.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
            db.close()
            raise storage_error()
        return db

    @staticmethod
    def _version(db):
        versions = db.execute('SELECT version FROM schema_migration').fetchall()
        if len(versions) != 1 or versions[0][0] != VERSION:
            raise storage_error()

    def _backup_before_upgrade(self, version):
        """升级前留存一致的独立副本；只在显式初始化旧库时执行。"""
        if not self.path.exists():
            return
        source = self._connect()
        try:
            tables = source.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if not tables:
                return
            rows = source.execute('SELECT version FROM schema_migration').fetchall()
            if len(rows) != 1 or not 0 < rows[0][0] < version:
                return
            backup = self.path.with_name(f'{self.path.name}.before-v{rows[0][0]}-{uuid.uuid4().hex}.sqlite3')
            with backup.open('xb'):
                pass
            target = sqlite3.connect(backup)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()

    def initialize(self, *, migrations=MIGRATIONS, version=VERSION):
        """建库或把旧版本库按序升级到当前版本；已是最新版本时幂等。"""
        db = None
        try:
            self._backup_before_upgrade(version)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = self._connect(create=True)
            db.execute('BEGIN IMMEDIATE')
            tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            current = 0
            if tables:
                versions = db.execute('SELECT version FROM schema_migration').fetchall()
                if len(versions) != 1:
                    raise storage_error()
                current = versions[0][0]
            if current > version:
                raise storage_error()
            for number, path in migrations:
                if current < number <= version:
                    _apply(db, path)
            if current == 0:
                db.execute('INSERT INTO schema_migration VALUES (?,?)', (version, utc_now()))
            elif current != version:
                db.execute('UPDATE schema_migration SET version=?, applied_at=? WHERE version=?',
                           (version, utc_now(), current))
            self._version(db)
            db.commit()
        except (sqlite3.Error, OSError) as exc:
            raise storage_error() from exc
        finally:
            if db is not None:
                db.rollback()
                db.close()

    @contextmanager
    def connection(self, *, write=False):
        db = None
        try:
            db = self._connect()
            self._version(db)
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
        except (sqlite3.Error, OSError) as exc:
            raise storage_error() from exc
        finally:
            if db is not None:
                db.rollback()
                db.close()

    # --- 提交数据导入（CMP-01..CMP-06） --------------------------------------------------
    @staticmethod
    def _manifest_dump(manifest):
        return json.dumps(manifest, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + '\n'

    def import_dataset(self, manifest, records, *, connection=None, progress=None):
        """单事务导入一个数据集版本；同版本同内容幂等，内容不同拒绝覆盖。"""
        version = manifest['version']
        text = self._manifest_dump(manifest)
        digest = sha256(text.encode('utf-8'))
        started = utc_now()
        collection = manifest.get('collection') or {}
        label = collection.get('label') or manifest.get('label') or {}
        szz = collection.get('szz') or {}
        label_origin = label.get('kind') or szz.get('rule') or manifest.get('labelRule') or LABEL_RULE
        label_version = label.get('version') or szz.get('rule') or manifest.get('labelRule')
        label_binarization = label.get('binarizationRule') or LABEL_RULE
        observed_through = label.get('observedThrough')
        maturity_days = label.get('maturityDays')
        with (self.connection(write=True) if connection is None else nullcontext(connection)) as db:
            row = db.execute('SELECT manifest_sha256 FROM dataset_record WHERE dataset_version=?',
                             (version,)).fetchone()
            if row is not None:
                if row[0] != digest:
                    raise BaselineError('DATASET_EXISTS', f'数据集版本已导入且内容不同，不覆盖：{version}')
                return {'datasetVersion': version, 'created': False,
                        'commits': db.execute('SELECT COUNT(*) FROM commit_record WHERE dataset_version=?',
                                              (version,)).fetchone()[0]}
            db.execute('INSERT INTO dataset_record(dataset_version,dataset_name,manifest_json,'
                       'manifest_sha256,source_sha256,row_count,created_at,label_origin,'
                       'label_rule_version,label_binarization_rule,observed_through,maturity_days,'
                       'usage,source_sync_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (version, manifest['dataset'], text, digest, manifest['file']['sha256'],
                        len(records), started, label_origin, label_version, label_binarization,
                        observed_through, maturity_days, manifest.get('usage') or 'branch',
                        manifest.get('sourceSyncId')))
            # 按主键顺序写入，避免大批量导入时随机修改索引页。
            records_by_id = sorted(records, key=lambda record: record['id'])
            db.executemany('INSERT INTO commit_record(dataset_version,commit_id,author_time,label,'
                           'label_rule,defect_type) VALUES (?,?,?,?,?,?)',
                           ((version, record['id'], record['time'], record['label'], label_binarization,
                             record.get('defectType'))
                            for record in records_by_id))
            batch_size = 2000 if progress else max(len(records_by_id), 1)
            for start in range(0, len(records_by_id), batch_size):
                batch = records_by_id[start:start + batch_size]
                db.executemany('INSERT INTO feature_record VALUES (?,?,?,?)',
                               ((version, record['id'], field, json.dumps(value, allow_nan=False))
                                for record in batch for field, value in sorted(record['metrics'].items())))
                if progress:
                    progress(start + len(batch))
            # 证据只能指向本版本实际纳入的提交；采集窗口内的修复提交可能因纳入规则
            #（如无新增行）没有进入数据集，这类证据不写入，避免外键失败整批导入。
            included = {record['id'] for record in records}
            evidence = [item for item in (collection.get('labelEvidence') or [])
                        if item.get('introducedCommit') in included
                        and item.get('fixCommit') and item.get('path')]
            db.executemany('INSERT OR IGNORE INTO commit_label_evidence '
                           '(dataset_version, commit_id, fix_commit_id, path, fix_time, rule_version, '
                           'line_ranges_json, parent_ranges_json, defect_types_json, defect_type_primary, '
                           'defect_type_confidence) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                           [(version, item['introducedCommit'], item['fixCommit'], item['path'],
                             item['fixTime'], label_version or LABEL_RULE,
                             json.dumps(item['lineRanges']) if item.get('lineRanges') else None,
                             json.dumps(item['parentRanges']) if item.get('parentRanges') else None,
                             json.dumps(item.get('defectTypes') or [], ensure_ascii=False)
                             if item.get('defectTypePrimary') is not None else None,
                             item.get('defectTypePrimary'),
                             item.get('defectTypeConfidence'))
                            for item in evidence])
            db.execute('INSERT INTO import_run VALUES (?,?,?,?,?,?,?)',
                       (uuid.uuid4().hex, version, 'success', len(records), None, started, utc_now()))
        return {'datasetVersion': version, 'created': True, 'commits': len(records)}

    def record_import_failure(self, version, error_code, started):
        """导入失败后单独写入失败记录；存储不可用时不影响原始错误。"""
        try:
            with self.connection(write=True) as db:
                db.execute('INSERT INTO import_run VALUES (?,?,?,?,?,?,?)',
                           (uuid.uuid4().hex, version, 'failed', 0, error_code, started, utc_now()))
        except BaselineError:
            pass

    # --- 只读查询（CMP-05） ---------------------------------------------------------------
    def _features(self, db, version, commit_ids):
        collected = {commit_id: {} for commit_id in commit_ids}
        if not commit_ids:
            return collected
        ids = tuple(dict.fromkeys(commit_ids))
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            placeholders = ','.join('?' for _ in chunk)
            rows = db.execute(
                f'SELECT commit_id, field, value_json FROM feature_record '
                f'WHERE dataset_version=? AND commit_id IN ({placeholders})',
                (version, *chunk)).fetchall()
            for row in rows:
                if row['commit_id'] in collected:
                    collected[row['commit_id']][row['field']] = json.loads(row['value_json'])
        return collected

    @staticmethod
    def _label_meta(db, version):
        row = db.execute('SELECT label_origin, label_rule_version, label_binarization_rule, '
                         'observed_through, maturity_days FROM dataset_record WHERE dataset_version=?',
                         (version,)).fetchone()
        return dict(row) if row is not None else None

    @staticmethod
    def _label_status(label, author_time, meta):
        if label == 1:
            return 'positive'
        if not meta or meta.get('observed_through') is None or meta.get('maturity_days') is None:
            return 'unknown'
        try:
            epoch = int(datetime.fromisoformat(author_time.replace('Z', '+00:00')).timestamp())
        except (ValueError, TypeError):
            return 'unknown'
        if int(meta['observed_through']) - epoch < int(meta['maturity_days']) * 86400:
            return 'immature'
        return 'unobserved'

    @classmethod
    def _commit_row(cls, row, features, meta=None, evidence=None):
        return {'commitId': row['commit_id'], 'datasetVersion': row['dataset_version'],
                'authorTime': row['author_time'], 'label': row['label'],
                'labelRule': row['label_rule'],
                'defectType': row['defect_type'] if 'defect_type' in row.keys() else None,
                'labelOrigin': (meta or {}).get('label_origin'),
                'labelRuleVersion': (meta or {}).get('label_rule_version'),
                'binarizationRule': (meta or {}).get('label_binarization_rule'),
                'labelStatus': cls._label_status(row['label'], row['author_time'], meta),
                'evidence': evidence or [], 'features': features}

    @staticmethod
    def _evidence(db, version, commit_id):
        rows = db.execute('SELECT fix_commit_id, path, fix_time, rule_version, '
                          'line_ranges_json, parent_ranges_json, defect_types_json, '
                          'defect_type_primary, defect_type_confidence FROM commit_label_evidence '
                          'WHERE dataset_version=? AND commit_id=? ORDER BY fix_time, fix_commit_id, path',
                          (version, commit_id)).fetchall()
        return [{'fixCommit': row['fix_commit_id'], 'path': row['path'],
                 'fixTime': row['fix_time'], 'ruleVersion': row['rule_version'],
                 'diffAnchor': 'diff-' + hashlib.md5(
                     row['path'].encode('utf-8'), usedforsecurity=False,
                 ).hexdigest(),
                 'lineRanges': json.loads(row['line_ranges_json']) if row['line_ranges_json'] else None,
                 'parentRanges': json.loads(row['parent_ranges_json']) if row['parent_ranges_json'] else None,
                 'defectTypes': (json.loads(row['defect_types_json'])
                                 if row['defect_types_json'] else []),
                 'defectTypePrimary': row['defect_type_primary'],
                 'defectTypeConfidence': row['defect_type_confidence']}
                for row in rows]

    @staticmethod
    def _summary_row(row, module):
        return {'commitId': row['commit_id'], 'authorTime': row['author_time'],
                'label': row['label'], 'module': module}

    def _modules(self, db, version, commit_ids):
        collected = {}
        if not commit_ids:
            return collected
        wanted = set(commit_ids)
        for row in db.execute("SELECT commit_id, entity_value FROM modified_entity "
                              "WHERE dataset_version=? AND entity_type='module' "
                              "ORDER BY entity_value", (version,)).fetchall():
            if row['commit_id'] in wanted:
                collected.setdefault(row['commit_id'], row['entity_value'])
        return collected

    def datasets(self):
        with self.connection() as db:
            rows = db.execute('SELECT * FROM dataset_record ORDER BY dataset_version').fetchall()
        return [{'datasetVersion': row['dataset_version'], 'datasetName': row['dataset_name'],
                 'manifest': json.loads(row['manifest_json']), 'manifestSha256': row['manifest_sha256'],
                 'sourceSha256': row['source_sha256'], 'rowCount': row['row_count'],
                 'importedAt': row['created_at']} for row in rows]

    def add_dataset_owner(self, version, username, *, limit=None, connection=None, exclusive=False):
        """记录数据集所有者；全局共享版本没有所有者行。

        exclusive 为真时，若版本已归属其他用户则拒绝，避免把他人版本改为共同所有。
        """
        if not isinstance(username, str) or not username:
            raise BaselineError('INPUT_INVALID', '缺少数据集所有者')
        now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        with (self.connection(write=True) if connection is None else nullcontext(connection)) as db:
            exists = db.execute(
                'SELECT 1 FROM dataset_owner WHERE dataset_version=? AND username=?',
                (version, username)).fetchone()
            if exists:
                return False
            if exclusive:
                other = db.execute(
                    'SELECT 1 FROM dataset_owner WHERE dataset_version=? LIMIT 1',
                    (version,)).fetchone()
                if other is not None:
                    raise BaselineError('DATASET_FORBIDDEN', '该数据版本属于其他用户')
            if limit is not None:
                count = db.execute('SELECT COUNT(*) FROM dataset_owner WHERE username=?',
                                   (username,)).fetchone()[0]
                if count >= limit:
                    raise BaselineError(
                        'QUOTA_EXCEEDED',
                        f'每人最多保留 {limit} 个数据版本，请先清理不再使用的版本')
            db.execute('INSERT INTO dataset_owner VALUES (?,?,?)', (version, username, now))
        return True

    def remove_dataset_owner(self, version, username):
        """移除归属记录；仅用于派生发布失败时回滚本次新增的归属。"""
        if not isinstance(username, str) or not username:
            raise BaselineError('INPUT_INVALID', '缺少数据集所有者')
        with self.connection(write=True) as db:
            db.execute('DELETE FROM dataset_owner WHERE dataset_version=? AND username=?',
                       (version, username))

    def dataset_owners(self, version):
        with self.connection() as db:
            return [row[0] for row in db.execute(
                'SELECT username FROM dataset_owner WHERE dataset_version=? ORDER BY username',
                (version,))]

    def dataset_shared(self, version):
        with self.connection() as db:
            return db.execute(
                'SELECT 1 FROM dataset_share WHERE dataset_version=?', (version,)
            ).fetchone() is not None

    def dataset_metadata(self, versions):
        """批量返回引用、所有者与共享状态；列表页避免每个版本各开一次连接。"""
        wanted = list(dict.fromkeys(versions))
        result = {version: {'references': [], 'owners': [], 'shared': False} for version in wanted}
        if not wanted:
            return result
        marks = ','.join('?' for _ in wanted)
        with self.connection() as db:
            rows = db.execute(
                f'SELECT DISTINCT dataset_version FROM repository_sync WHERE dataset_version IN ({marks})',
                tuple(wanted)).fetchall()
            for row in rows:
                if row[0] in result:
                    result[row[0]]['references'].append('analysis')
            rows = db.execute(
                f'SELECT DISTINCT dataset_version FROM dataset_build_task WHERE dataset_version IN ({marks})',
                tuple(wanted)).fetchall()
            for row in rows:
                if row[0] in result:
                    result[row[0]]['references'].append('dataset-build')
            rows = db.execute(
                "SELECT json_extract(payload_json, '$.datasetVersion'), "
                "json_extract(payload_json, '$.artifactDatasetVersion') FROM model_version").fetchall()
            referenced = {value for row in rows for value in row if value}
            for version in wanted:
                if version in referenced:
                    result[version]['references'].append('model')
            rows = db.execute(
                f'SELECT dataset_version, username FROM dataset_owner WHERE dataset_version IN ({marks}) '
                'ORDER BY username', tuple(wanted)).fetchall()
            for row in rows:
                if row[0] in result:
                    result[row[0]]['owners'].append(row[1])
            rows = db.execute(
                f'SELECT dataset_version FROM dataset_share WHERE dataset_version IN ({marks})',
                tuple(wanted)).fetchall()
            for row in rows:
                if row[0] in result:
                    result[row[0]]['shared'] = True
        return result

    def shared_dataset_versions(self):
        with self.connection() as db:
            return [row[0] for row in db.execute(
                'SELECT dataset_version FROM dataset_share ORDER BY dataset_version')]

    def set_dataset_share(self, version, shared, actor):
        """管理员显式开放/撤销共享；用户自有版本不能开放给其他人。"""
        if self.dataset_owners(version):
            raise BaselineError('DATASET_OWNED', '用户自有数据版本不能开放共享')
        with self.connection(write=True) as db:
            if shared:
                now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
                db.execute(
                    'INSERT INTO dataset_share(dataset_version,shared_by,shared_at) '
                    'VALUES (?,?,?) ON CONFLICT(dataset_version) DO UPDATE SET '
                    'shared_by=excluded.shared_by,shared_at=excluded.shared_at',
                    (version, actor, now),
                )
            else:
                db.execute('DELETE FROM dataset_share WHERE dataset_version=?', (version,))
        return bool(shared)

    def dataset_owner_count(self, username):
        with self.connection() as db:
            return db.execute('SELECT COUNT(*) FROM dataset_owner WHERE username=?',
                              (username,)).fetchone()[0]

    # --- 模型共享（管理员显式开放） --------------------------------------------------------
    def model_shared(self, model_id):
        with self.connection() as db:
            return db.execute('SELECT 1 FROM model_share WHERE model_id=?',
                              (model_id,)).fetchone() is not None

    def shared_model_ids(self):
        with self.connection() as db:
            return [row[0] for row in db.execute(
                'SELECT model_id FROM model_share ORDER BY model_id')]

    def set_model_share(self, model_id, shared, actor):
        """管理员显式开放或撤销模型；未开放的无归属模型不进入用户可选范围。"""
        with self.connection(write=True) as db:
            if db.execute('SELECT 1 FROM model_version WHERE id=?', (model_id,)).fetchone() is None:
                raise BaselineError('NOT_FOUND', '模型不存在')
            if shared:
                now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
                db.execute(
                    'INSERT INTO model_share(model_id,shared_by,shared_at) VALUES (?,?,?) '
                    'ON CONFLICT(model_id) DO UPDATE SET shared_by=excluded.shared_by,'
                    'shared_at=excluded.shared_at',
                    (model_id, actor, now))
            else:
                db.execute('DELETE FROM model_share WHERE model_id=?', (model_id,))
        return bool(shared)

    def user_datasets(self, username):
        with self.connection() as db:
            return [row[0] for row in db.execute(
                'SELECT dataset_version FROM dataset_owner WHERE username=? ORDER BY created_at DESC',
                (username,))]

    def dataset(self, version):
        with self.connection() as db:
            row = db.execute('SELECT * FROM dataset_record WHERE dataset_version=?', (version,)).fetchone()
        if row is None:
            return None
        return {'datasetVersion': row['dataset_version'], 'datasetName': row['dataset_name'],
                'manifest': json.loads(row['manifest_json']), 'manifestSha256': row['manifest_sha256'],
                'sourceSha256': row['source_sha256'], 'rowCount': row['row_count'],
                'importedAt': row['created_at']}

    def commits(self, version, limit=None, offset=0, summary=False, search=None, order='asc'):
        with self.connection() as db:
            if db.execute('SELECT 1 FROM dataset_record WHERE dataset_version=?', (version,)).fetchone() is None:
                return None
            clauses = ['dataset_version=?']
            params = [version]
            text = (search or '').strip()
            if text:
                escaped = text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                clauses.append("commit_id LIKE ? ESCAPE '\\'")
                params.append(f'%{escaped}%')
            direction = 'DESC' if order == 'desc' else 'ASC'
            query = (f"SELECT * FROM commit_record WHERE {' AND '.join(clauses)} "
                     f'ORDER BY author_time {direction}, commit_id {direction}')
            if limit is not None:
                query += ' LIMIT ? OFFSET ?'
                params.extend((limit, offset))
            rows = db.execute(query, params).fetchall()
            if summary:
                modules = self._modules(db, version, [row['commit_id'] for row in rows])
                return [self._summary_row(row, modules.get(row['commit_id'])) for row in rows]
            features = self._features(db, version, [row['commit_id'] for row in rows])
            meta = self._label_meta(db, version)
        return [self._commit_row(row, features[row['commit_id']], meta) for row in rows]

    def count_commits(self, version, search=None):
        with self.connection() as db:
            if db.execute('SELECT 1 FROM dataset_record WHERE dataset_version=?', (version,)).fetchone() is None:
                return None
            clauses = ['dataset_version=?']
            params = [version]
            text = (search or '').strip()
            if text:
                escaped = text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                clauses.append("commit_id LIKE ? ESCAPE '\\'")
                params.append(f'%{escaped}%')
            return db.execute(
                f"SELECT COUNT(*) FROM commit_record WHERE {' AND '.join(clauses)}",
                params).fetchone()[0]

    def commit(self, version, commit_id):
        with self.connection() as db:
            row = db.execute('SELECT * FROM commit_record WHERE dataset_version=? AND commit_id=?',
                             (version, commit_id)).fetchone()
            if row is None:
                return None
            features = self._features(db, version, [commit_id])
            meta = self._label_meta(db, version)
            evidence = self._evidence(db, version, commit_id)
        return self._commit_row(row, features[commit_id], meta, evidence)

    def commit_label_evidence(self, version, commit_id):
        with self.connection() as db:
            return self._evidence(db, version, commit_id)

    def commits_by_entity(self, entity_type, entity_value, limit=None, offset=0, summary=False, version=None):
        """按已经持久化的文件或模块引用查提交（CMP-03）；测试用查询入口。"""
        with self.connection() as db:
            query = ('SELECT c.* FROM commit_record c JOIN modified_entity e '
                     'ON e.dataset_version = c.dataset_version AND e.commit_id = c.commit_id '
                     'WHERE e.entity_type=? AND e.entity_value=?')
            params = [entity_type, entity_value]
            if version is not None:
                query += ' AND c.dataset_version=?'
                params.append(version)
            query += ' ORDER BY c.author_time, c.commit_id'
            if limit is not None:
                query += ' LIMIT ? OFFSET ?'
                params.extend((limit, offset))
            rows = db.execute(query, params).fetchall()
            if rows and summary:
                modules = self._modules(db, rows[0]['dataset_version'], [row['commit_id'] for row in rows])
                return [self._summary_row(row, modules.get(row['commit_id'])) for row in rows]
            features = self._features(db, rows[0]['dataset_version'], [row['commit_id'] for row in rows]) if rows else {}
            meta = self._label_meta(db, rows[0]['dataset_version']) if rows else None
        return [self._commit_row(row, features[row['commit_id']], meta) for row in rows]

    def count_by_entity(self, entity_type, entity_value, version=None):
        with self.connection() as db:
            query = ('SELECT COUNT(*) FROM commit_record c JOIN modified_entity e '
                     'ON e.dataset_version = c.dataset_version AND e.commit_id = c.commit_id '
                     'WHERE e.entity_type=? AND e.entity_value=?')
            params = [entity_type, entity_value]
            if version is not None:
                query += ' AND c.dataset_version=?'
                params.append(version)
            return db.execute(query, params).fetchone()[0]

    def import_runs(self, version):
        with self.connection() as db:
            rows = db.execute('SELECT * FROM import_run WHERE dataset_version=? ORDER BY started_at',
                              (version,)).fetchall()
        return [dict(row) for row in rows]

    def record_model_package_import(self, report):
        """Persist one model-package import and its per-item outcomes atomically."""
        with self.connection(write=True) as db:
            db.execute(
                'INSERT INTO model_package_import VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (report['importId'], report['packageSha256'], report['packageVersion'],
                 report['packageName'], report['status'], report['modelCount'],
                 report['registeredCount'], report['reusedCount'],
                 report['alreadyRegisteredCount'], report['conflictCount'],
                 report['failedCount'], report.get('code'), report.get('message'),
                 report['createdAt']),
            )
            for ordinal, item in enumerate(report['items']):
                db.execute(
                    'INSERT INTO model_package_import_item VALUES (?,?,?,?,?,?,?,?,?,?)',
                    (report['importId'], ordinal, item.get('artifactRunId'),
                     item.get('sourceModelId'), item.get('artifactKey'), item['status'],
                     item.get('modelId'), item.get('runId'), item.get('code'),
                     item.get('message')),
                )
        return self.latest_model_package_import()

    @staticmethod
    def _model_package_import(db, row):
        items = db.execute(
            'SELECT * FROM model_package_import_item WHERE import_id=? ORDER BY ordinal',
            (row['id'],),
        ).fetchall()
        return {
            'importId': row['id'],
            'packageSha256': row['package_sha256'],
            'packageVersion': row['package_version'],
            'packageName': row['package_name'],
            'status': row['status'],
            'modelCount': row['model_count'],
            'registeredCount': row['registered_count'],
            'reusedCount': row['reused_count'],
            'alreadyRegisteredCount': row['already_registered_count'],
            'conflictCount': row['conflict_count'],
            'failedCount': row['failed_count'],
            'code': row['error_code'],
            'message': row['error_message'],
            'createdAt': row['created_at'],
            'items': [{
                'artifactRunId': item['artifact_run_id'],
                'sourceModelId': item['source_model_id'],
                'artifactKey': item['artifact_key'],
                'status': item['status'],
                'modelId': item['model_id'],
                'runId': item['run_id'],
                'code': item['code'],
                'message': item['message'],
            } for item in items],
        }

    def latest_model_package_import(self):
        with self.connection() as db:
            row = db.execute(
                'SELECT * FROM model_package_import ORDER BY created_at DESC, id DESC LIMIT 1'
            ).fetchone()
            return self._model_package_import(db, row) if row is not None else None

    def model_package_import_by_sha(self, package_sha256):
        """Return the latest successful import of one exact package."""
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM model_package_import WHERE package_sha256=? AND status='completed' "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
                (package_sha256,),
            ).fetchone()
            return self._model_package_import(db, row) if row is not None else None

    def feature_means(self, version, fields, commit_ids=None):
        """按数据集版本取字段均值，作为特征归因的基线（PEX-02）。

        传入 `commit_ids` 时只统计这些提交（训练分区）；缺字段不补零，由调用方降级并披露。
        """
        fields = tuple(fields)
        if not fields:
            return {}
        placeholders = ','.join('?' for _ in fields)
        with self.connection() as db:
            if commit_ids is None:
                rows = db.execute(
                    f'SELECT field, AVG(CAST(value_json AS REAL)) AS mean FROM feature_record '
                    f'WHERE dataset_version=? AND field IN ({placeholders}) GROUP BY field',
                    (version, *fields)).fetchall()
                return {row['field']: row['mean'] for row in rows if row['mean'] is not None}
            ids = tuple(dict.fromkeys(commit_ids))
            if not ids:
                return {}
            totals = {field: 0.0 for field in fields}
            counts = {field: 0 for field in fields}
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                id_placeholders = ','.join('?' for _ in chunk)
                rows = db.execute(
                    f'SELECT field, SUM(CAST(value_json AS REAL)) AS total, COUNT(*) AS n '
                    f'FROM feature_record WHERE dataset_version=? AND field IN ({placeholders}) '
                    f'AND commit_id IN ({id_placeholders}) GROUP BY field',
                    (version, *fields, *chunk)).fetchall()
                for row in rows:
                    if row['field'] in totals and row['total'] is not None:
                        totals[row['field']] += float(row['total'])
                        counts[row['field']] += int(row['n'])
            return {field: totals[field] / counts[field] for field in fields if counts[field]}
