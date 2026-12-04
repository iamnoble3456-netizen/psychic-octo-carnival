import sys
sys.path.insert(0, ".")
from db import store
from prep import tasks
c = store.conn()
ids = [r["id"] for r in c.execute("SELECT id FROM clips WHERE state='RIGHTS_VERIFIED' ORDER BY id")]
for i in ids:
    try:
        tasks.make_task(i); print("prepped", i, flush=True)
    except BaseException as e:
        print("fail", i, e, flush=True)
