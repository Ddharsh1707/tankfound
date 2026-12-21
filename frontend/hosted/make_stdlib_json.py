"""Convert Pyodide's python_stdlib.zip into {"files": {"path": "<base64>"}} (the host serves no
.zip files). The worker writes these files into /lib/python3.X before Python starts (fsInit)."""
import base64
import json
import sys
import zipfile

src, out = sys.argv[1], sys.argv[2]
files = {}
with zipfile.ZipFile(src) as z:
    for info in z.infolist():
        if info.is_dir() or "__pycache__" in info.filename or info.filename.endswith(".pyc"):
            continue
        files[info.filename] = base64.b64encode(z.read(info)).decode()
with open(out, "w") as f:
    json.dump({"files": files}, f, separators=(",", ":"))
print(len(files), "stdlib files")
