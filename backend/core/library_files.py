"""Publish staged library entries with an on-volume rollback copy."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path


def publish_library(root: Path, staged: Path, replacements, removals, activate):
    """Move entries in order, then activate. Restore the previous set on failure.

    Both staging and backup live on the library volume. A full install may pass
    managed directories, while a patch passes only its individual changed files.
    """
    root = root.resolve()
    backup = Path(tempfile.mkdtemp(prefix='.library-backup-', dir=root))
    history = []
    keep_backup = False
    try:
        for replace, entries in ((True, replacements), (False, removals)):
            for rel in entries:
                rel = Path(rel)
                target = root / rel
                if (not rel.parts or rel.anchor or '..' in rel.parts or target.resolve() != target
                        or target.is_relative_to(backup) or target.is_relative_to(staged)):
                    raise ValueError(f'素材库目标路径无效：{rel}')
                source = staged / rel
                previous = backup / rel
                if target.exists():
                    if replace and source.is_file() and not target.is_file():
                        raise ValueError(f'素材文件与目录重名：{rel}')
                    previous.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(target, previous)
                elif not replace:
                    continue
                history.append((target, source, previous))
                if replace:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(source, target)
        activate()
    except Exception as error:
        failures = []
        for target, source, previous in reversed(history):
            try:
                if target.exists():
                    os.replace(target, source)
                if previous.exists():
                    os.replace(previous, target)
            except OSError as rollback_error:
                failures.append(str(rollback_error))
        if failures:
            keep_backup = True
            raise OSError(f'素材库恢复未完成，原文件备份保留在 {backup}：{failures[0]}') from error
        raise
    finally:
        if not keep_backup:
            shutil.rmtree(backup, ignore_errors=True)
