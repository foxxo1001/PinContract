"""事务快照与 SHA-256 逐文件回滚管理（``docs/INTERFACES.md`` §5.4）。"""

from .layout import (
    PLAN_CACHE_ENV_VAR,
    SNAPSHOT_DIR_NAME,
    SNAPSHOT_ENV_VAR,
    contract_bucket,
    is_unambiguous_absolute,
    plan_cache_file,
    resolve_plan_cache_dir,
    resolve_snapshot_root,
    system_plan_cache_root,
    system_snapshot_root,
    workspace_root,
)
from .snapshot import (
    STATE_ACTIVE,
    STATE_COMMITTED,
    STATE_ROLLBACK_FAILED,
    STATE_ROLLED_BACK,
    SnapshotError,
    SnapshotTx,
    TxTarget,
)

__all__ = [
    "PLAN_CACHE_ENV_VAR",
    "SNAPSHOT_DIR_NAME",
    "SNAPSHOT_ENV_VAR",
    "STATE_ACTIVE",
    "STATE_COMMITTED",
    "STATE_ROLLBACK_FAILED",
    "STATE_ROLLED_BACK",
    "SnapshotError",
    "SnapshotTx",
    "TxTarget",
    "contract_bucket",
    "is_unambiguous_absolute",
    "plan_cache_file",
    "resolve_plan_cache_dir",
    "resolve_snapshot_root",
    "system_plan_cache_root",
    "system_snapshot_root",
    "workspace_root",
]
