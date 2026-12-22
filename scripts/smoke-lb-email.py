#!/usr/bin/env python3
"""LB + receipt/quota email smoke test against the 5215 pro instance.

Covers the four Pro-gate features end to end:
  1. load-balance storage policy (children in settings JSON, validation, admin DTO, list DTO embedding)
  2. group default policy switch + quota-exceeded email path (SMTP pool attempt, 24h dedupe)
  3. upload through a load-balance policy (server-side weighted child resolution)
  4. VAS receipt email path (mock provider order -> paid)

Quota math: the group quota is set to (current user storage + upload size) so the
first upload lands the user exactly at quota -> quota email fires (>= condition).
Dedupe is verified by hard-deleting the file (storage released) and re-uploading:
the second upload re-triggers the hook but the 24h dedupe cache suppresses the email.

NOTE: the quota email fires once per user per 24h (dedupe key
"quota_exceed_notified_<uid>" in the server MemoStore, persisted to
data/cache_persist.bin on shutdown and restored on boot). For a re-runnable
test, restart the server with the persist file removed first:
  kill <pid> && rm -f data/cache_persist.bin && nohup ./run.sh >> server.log 2>&1 &
"""
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:5215/api/v4"
LOG = "/root/workspace/cloudreve-pro/server.log"
DB = "/root/workspace/cloudreve-pro/data/cloudreve.db"
ROOT_URI = "cloudreve://my"
UPLOAD_SIZE = 5
# Unique file names so a re-upload of the same name never collides with the
# physical placeholder file left behind by an async recycle task.
FILE_NAME_RULE = "{uid}_{randomkey8}_{originname}"

FAILS = []


def call(method, path, data=None, token=None, params=None, raw_body=None, ctype="application/json"):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    body = None
    if raw_body is not None:
        body = raw_body if isinstance(raw_body, bytes) else str(raw_body).encode()
    elif data is not None:
        body = json.dumps(data).encode()
    headers = {"Content-Type": ctype}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            txt = r.read().decode()
    except urllib.error.HTTPError as e:
        txt = e.read().decode()
    try:
        return json.loads(txt)
    except Exception:
        return {"_raw": txt[:300]}


def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)
    return cond


def ok(resp, msg):
    code = resp.get("code") if isinstance(resp, dict) else None
    if not check(code == 0, f"{msg} (code={code})"):
        print("      resp:", json.dumps(resp, ensure_ascii=False)[:400])
        sys.exit(1)
    return resp.get("data")


def log_lines():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


EMAIL_MARKERS = (
    "Exception while sending email",
    "Email sent to",
    "Failed to send email",
    "Failed to send quota exceeded email",
    "Failed to send receipt email",
)


def email_markers(lines):
    return [ln for ln in lines if any(m in ln for m in EMAIL_MARKERS)]


def db_storage():
    try:
        con = sqlite3.connect(DB)
        try:
            row = con.execute("SELECT storage FROM users WHERE email='admin@pan.test'").fetchone()
            return row[0] if row else None
        finally:
            con.close()
    except Exception:
        return None


def set_group_default_policy(gobj, policy_id):
    """Upsert reads the default policy from edges.storage_policies.id, not the scalar."""
    gobj["storage_policy_id"] = policy_id
    edges = gobj.get("edges")
    if isinstance(edges, dict):
        sp = edges.get("storage_policies")
        if isinstance(sp, dict):
            sp["id"] = policy_id
        else:
            edges["storage_policies"] = {"id": policy_id}
    else:
        gobj["edges"] = {"storage_policies": {"id": policy_id}}


# ---------------------------------------------------------------- 1. login
token = ok(call("POST", "/session/token", {"email": "admin@pan.test", "password": "admin123"}), "login")["token"]["access_token"]
print("      token acquired")

# ------------------------------------------------------- 0. pre-clean
# A previous failed run may leave the group default pointing at a smoke
# policy that is deleted below; groups.storage_policy_id is a FK, and
# normalizeStoragePolicies validates every allowed policy id, so restore
# the group to policy 1 with allowed=[1] first.
grp0 = ok(call("GET", "/admin/group/1", token=token), "get group for pre-clean")
gobj0 = grp0.get("group") if isinstance(grp0, dict) and "group" in grp0 else grp0
set_group_default_policy(gobj0, 1)
stg0 = gobj0.get("settings")
if isinstance(stg0, dict):
    stg0["allowed_storage_policies"] = [1]
ok(call("PUT", "/admin/group/1", {"group": gobj0}, token=token),
   "pre-clean: group default -> policy 1")

# ------------------------------------------------------- 2. existing policies
lst = ok(call("POST", "/admin/policy", {"page": 1, "page_size": 200}, token=token), "list policies")
policies = lst.get("policies", [])
by_name = {p.get("name"): p for p in policies}
print("      existing policies:", [(p.get("id"), p.get("name"), p.get("type")) for p in policies])


def ensure_child(name):
    # Recreate so the unique file_name_rule is applied: the create service
    # seeds local rules and honours file_name_rule, while the update path
    # would keep the empty rule that makes every upload collide on one
    # placeholder path ("placeholder file already exist").
    if name in by_name:
        call("DELETE", f"/admin/policy/{by_name[name]['id']}", token=token)
    d = ok(call("PUT", "/admin/policy", {"policy": {"name": name, "type": "local", "file_name_rule": FILE_NAME_RULE, "settings": {}}}, token=token), f"create policy {name}")
    return d["id"]


a_id = ensure_child("LB Smoke A")
b_id = ensure_child("LB Smoke B")
check(a_id and b_id, f"child policies exist (A={a_id}, B={b_id})")

# ------------------------------------------------------- 3. LB policy upsert
lb_children = [{"id": a_id, "weight": 3}, {"id": b_id, "weight": 1}]
if "LB Smoke" in by_name:
    call("DELETE", f"/admin/policy/{by_name['LB Smoke']['id']}", token=token)
d = ok(call("PUT", "/admin/policy",
            {"policy": {"name": "LB Smoke", "type": "load_balance",
                        "settings": {"load_balance_children": lb_children}}}, token=token),
       "create LB policy")
lb_id = d["id"]
check(lb_id, f"LB policy id={lb_id}")

# ------------------------------------------------------- 4. invalid child -> 40001
bad = call("PUT", "/admin/policy",
           {"policy": {"name": "LB Smoke Bad", "type": "load_balance",
                       "settings": {"load_balance_children": [{"id": 99999, "weight": 1}]}}}, token=token)
check(isinstance(bad, dict) and bad.get("code") == 40001, f"invalid child rejected with 40001 (got {bad.get('code') if isinstance(bad, dict) else bad})")

# ------------------------------------------------------- 5. admin get exposes children
g = ok(call("GET", f"/admin/policy/{lb_id}", token=token), "get LB policy")
settings = g.get("settings") or {}
children_cfg = settings.get("load_balance_children") or []
got = sorted((c.get("id"), c.get("weight")) for c in children_cfg)
check(got == sorted([(a_id, 3), (b_id, 1)]), f"admin DTO children == [{(a_id,3)},{(b_id,1)}] (got {got})")

# ------------------------------------------------------- 6. group default -> LB + at-quota limit
cur_storage = db_storage()
check(cur_storage is not None, f"read current user storage from DB (got {cur_storage})")
quota_max = (cur_storage or 101580) + UPLOAD_SIZE
grp = ok(call("GET", "/admin/group/1", token=token), "get group 1")
gobj = grp.get("group") if isinstance(grp, dict) and "group" in grp else grp
check(isinstance(gobj, dict) and "id" in gobj, f"group object fetched (keys={list(gobj)[:8] if isinstance(gobj, dict) else type(gobj)})")
set_group_default_policy(gobj, lb_id)
gobj["max_storage"] = quota_max
ok(call("PUT", "/admin/group/1", {"group": gobj}, token=token), f"group -> LB default policy + quota {quota_max}")

# ------------------------------------------------------- 7. explorer list resolves LB
sp = None
for _ in range(5):
    time.sleep(2)
    l = call("GET", "/file", token=token, params={"uri": ROOT_URI + "/", "page": 0, "page_size": 10})
    if isinstance(l, dict) and l.get("code") == 0:
        sp = (l.get("data") or {}).get("storage_policy")
        if sp and sp.get("type") == "load_balance":
            break
check(sp is not None and sp.get("type") == "load_balance",
      f"list DTO storage_policy is load_balance (got {sp.get('type') if sp else sp})")
if not (sp and sp.get("type") == "load_balance"):
    print("      NEEDS_RESTART or slow cache; storage_policy =", json.dumps(sp, ensure_ascii=False)[:300] if sp else None)
    sys.exit(2)

lchildren = sp.get("children") or []
check(len(lchildren) == 2, f"list DTO children embedded (len={len(lchildren)})")
weights = sorted(c.get("weight") for c in lchildren)
check(weights == [1, 3], f"children weights == [1,3] (got {weights})")
check(all(isinstance(c.get("id"), str) for c in lchildren), "children carry hashid string ids")
check(all(c.get("type") == "local" for c in lchildren), f"children flattened with type=local (names={[c.get('name') for c in lchildren]})")

# ------------------------------------------------------- 8. upload via LB (server-side child resolution) + quota email
n0 = len(log_lines())
up = ok(call("PUT", "/file/upload",
             {"uri": f"{ROOT_URI}/lb-smoke-1.txt", "size": UPLOAD_SIZE, "mime_type": "text/plain",
              "policy_id": lchildren[0]["id"]}, token=token),
        "upload session (LB group default)")
sid = up.get("session_id") or (up.get("upload_session") or {}).get("session_id") or up.get("id")
check(bool(sid), f"upload session id={sid}")
st = call("POST", f"/file/upload/{sid}/0", token=token, raw_body=b"hello", ctype="application/octet-stream")
check(isinstance(st, dict) and st.get("code") == 0, f"upload data commit (code={st.get('code') if isinstance(st, dict) else st})")

time.sleep(4)
n1 = len(log_lines())
m1 = email_markers(log_lines()[n0:n1])
check(len(m1) >= 1, f"quota email path attempted SMTP (markers={m1})")
for ln in m1:
    print("      |", ln[:160])

# ------------------------------------------------------- 9. VAS receipt email (pool reopens after ~10s)
time.sleep(12)
order = ok(call("POST", "/vas/order", {"provider_id": "mock", "credits": 10}, token=token), "create VAS order")
if isinstance(order, dict) and "id" not in order and "order" in order:
    order = order["order"]
oid = order.get("id") if isinstance(order, dict) else None
check(bool(oid), f"order created (id={oid})")
paid = ok(call("POST", f"/vas/order/{oid}/pay", token=token), "pay VAS order")
porder = paid.get("order") if isinstance(paid, dict) and "order" in paid else paid
status = porder.get("status") if isinstance(porder, dict) else None
check(status == "paid", f"order status == paid (got {status})")

time.sleep(4)
n2 = len(log_lines())
m2 = email_markers(log_lines()[n1:n2])
check(len(m2) >= 1, f"receipt email path attempted SMTP (markers={m2})")
for ln in m2:
    print("      |", ln[:160])

# ------------------------------------------------------- 10. dedupe: delete then re-upload -> no second email
d = call("DELETE", "/file", {"uris": [f"{ROOT_URI}/lb-smoke-1.txt"], "skip_soft_delete": True}, token=token)
check(isinstance(d, dict) and d.get("code") == 0, f"hard delete smoke file (code={d.get('code') if isinstance(d, dict) else d})")
time.sleep(1)
up2 = ok(call("PUT", "/file/upload",
              {"uri": f"{ROOT_URI}/lb-smoke-1.txt", "size": UPLOAD_SIZE, "mime_type": "text/plain",
               "policy_id": lchildren[0]["id"]}, token=token),
         "re-upload session (dedupe)")
sid2 = up2.get("session_id") or up2.get("id")
st2 = call("POST", f"/file/upload/{sid2}/0", token=token, raw_body=b"hello", ctype="application/octet-stream")
check(isinstance(st2, dict) and st2.get("code") == 0, f"re-upload commit (code={st2.get('code') if isinstance(st2, dict) else st2})")
time.sleep(3)
n3 = len(log_lines())
m3 = email_markers(log_lines()[n2:n3])
check(len(m3) == 0, f"quota email deduped on re-upload (new markers={m3})")

# ------------------------------------------------------- 11. cleanup
grp2 = ok(call("GET", "/admin/group/1", token=token), "get group for restore")
gobj2 = grp2.get("group") if isinstance(grp2, dict) and "group" in grp2 else grp2
set_group_default_policy(gobj2, 1)
gobj2["max_storage"] = 1099511627776
stg = gobj2.get("settings")
if isinstance(stg, dict):
    stg["allowed_storage_policies"] = [1]
ok(call("PUT", "/admin/group/1", {"group": gobj2}, token=token), "restore group defaults")

d = call("DELETE", "/file", {"uris": [f"{ROOT_URI}/lb-smoke-1.txt"], "skip_soft_delete": True}, token=token)
check(isinstance(d, dict) and d.get("code") == 0, f"delete smoke files (code={d.get('code') if isinstance(d, dict) else d})")

for pid, label in ((lb_id, "LB Smoke"), (a_id, "LB Smoke A"), (b_id, "LB Smoke B")):
    d = call("DELETE", f"/admin/policy/{pid}", token=token)
    # Entities are recycled asynchronously after a file delete, so a policy
    # still referenced by a pending entity row returns 40037. Retry briefly.
    tries = 0
    while isinstance(d, dict) and d.get("code") == 40037 and tries < 6:
        time.sleep(3)
        d = call("DELETE", f"/admin/policy/{pid}", token=token)
        tries += 1
    check(isinstance(d, dict) and d.get("code") == 0, f"delete policy {label} (code={d.get('code') if isinstance(d, dict) else d})")

# ------------------------------------------------------- summary
print()
if FAILS:
    print(f"RESULT: {len(FAILS)} FAILURE(S)")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("RESULT: ALL PASS")