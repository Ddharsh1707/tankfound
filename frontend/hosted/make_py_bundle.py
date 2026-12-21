"""Pack the pure-Python packages the browser engine needs into one JSON file:
{"files": {"pkg/mod.py": "<base64>"}}. The worker writes them into Pyodide's file system."""
import base64
import json
import sys
import zipfile
from pathlib import Path

here = Path(__file__).parent
files = {}
for whl in sorted((here / "py").glob("*.whl")):
    with zipfile.ZipFile(whl) as z:
        for n in z.namelist():
            if ".dist-info/" in n or n.endswith("/") or "__pycache__" in n or n.endswith((".pyc", ".pyi")):
                continue
            files[n] = base64.b64encode(z.read(n)).decode()
for f in sorted((here / "pyshim").rglob("*.py")):
    files[str(f.relative_to(here / "pyshim"))] = base64.b64encode(f.read_bytes()).decode()
out = Path(sys.argv[1])
out.write_text(json.dumps({"files": files}, separators=(",", ":")))
print(len(files), "files,", round(out.stat().st_size / 1e6, 2), "MB")
