# SPDX-License-Identifier: GPL-3.0-only
"""Crash-resistant local JSON records. No network, device or shell access."""
import json,os,tempfile,time
from pathlib import Path
def save_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as stream:
            json.dump(value,stream,ensure_ascii=False,indent=2);stream.flush();os.fsync(stream.fileno())
        # Windows readers (including a GUI progress reader) may briefly hold a
        # non-delete-sharing handle. Retry only the local rename, never USB I/O.
        for attempt in range(20):
            try:os.replace(name,path);break
            except PermissionError:
                if attempt==19:raise
                time.sleep(min(.01*(2**attempt),.1))
    finally:
        if os.path.exists(name):os.unlink(name)
