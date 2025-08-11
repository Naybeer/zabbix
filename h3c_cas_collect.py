#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
H3C CAS VM Collector for Zabbix External Check

Usage (from Zabbix):
  h3c_cas_collect.py["https://<CVM>:8443/cas","<user>","<pass>"]

Output (stdout):
  JSON like:
  {
    "vms": [
      {"id":"...","name":"...","status":"running","cpuUsagePct":12.3,"memUsageMB":2048},
      ...
    ]
  }

Notes:
- This script is best-effort; H3C CAS API endpoints/fields may vary by version.
- Adjust ENDPOINTS or field mapping below to fit your CAS version/doc.
- For production, install CA certificate and set VERIFY_SSL=True.
"""

import sys, json
from typing import Any, Dict, List
import requests

VERIFY_SSL = False  # set True in production with proper CA certs
TIMEOUT = 20

def login_session(base: str, user: str, pwd: str) -> requests.Session:
    s = requests.Session()
    s.verify = VERIFY_SSL
    candidates = [
        "/casrs/login",
        "/casrs/user/login",
        "/casrs/auth/login",
    ]
    payloads = [
        {"username": user, "password": pwd},
        {"name": user, "password": pwd},
        {"userName": user, "password": pwd},
    ]
    ok = False
    for ep in candidates:
        url = f"{base.rstrip('/')}{ep}"
        for body in payloads:
            try:
                r = s.post(url, json=body, timeout=TIMEOUT)
                if r.status_code in (200, 201):
                    ok = True
                    break
            except Exception:
                continue
        if ok:
            break
    if not ok:
        raise RuntimeError("Login to CAS API failed. Adjust login endpoint/payload for your version.")
    return s

def get_json(s: requests.Session, url: str) -> Any:
    r = s.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    try:
        return r.json()
    except Exception:
        return None

def normalize_vms(raw_list: Any) -> List[Dict[str, Any]]:
    vms: List[Dict[str, Any]] = []
    if raw_list is None:
        return vms

    def g(obj, *keys, default=None):
        for k in keys:
            if isinstance(obj, dict) and k in obj:
                obj = obj[k]
            else:
                return default
        return obj

    if isinstance(raw_list, dict):
        for k in ("items", "data", "list", "vms"):
            if k in raw_list and isinstance(raw_list[k], list):
                raw_list = raw_list[k]
                break

    if isinstance(raw_list, list):
        for vm in raw_list:
            if not isinstance(vm, dict):
                continue
            vid = vm.get("id") or vm.get("vmId") or vm.get("uuid") or vm.get("uid") or vm.get("instanceUuid")
            name = vm.get("name") or vm.get("vmName") or vm.get("displayName") or vm.get("instanceName") or vid
            status = vm.get("status") or vm.get("powerState") or vm.get("state") or vm.get("powerStatus")
            cpu = (
                vm.get("cpuUsagePct") or
                vm.get("cpuUsage") or
                g(vm, "metrics", "cpu") or
                g(vm, "perf", "cpuPct")
            )
            mem_mb = (
                vm.get("memUsageMB") or
                vm.get("memoryUsageMB") or
                g(vm, "metrics", "memMB") or
                g(vm, "perf", "memMB")
            )

            try:
                cpu = float(cpu) if cpu is not None else None
                if cpu is not None and cpu > 100:
                    cpu = round(cpu / 100.0, 2)
            except Exception:
                cpu = None

            try:
                mem_mb = float(mem_mb) if mem_mb is not None else None
                if mem_mb is not None and mem_mb < 1.0:
                    mem_mb = round(mem_mb * 1024.0, 2)
            except Exception:
                mem_mb = None

            vms.append({
                "id": str(vid) if vid is not None else "",
                "name": str(name) if name is not None else "",
                "status": str(status).lower() if status is not None else "",
                "cpuUsagePct": cpu,
                "memUsageMB": mem_mb,
            })
    return vms

def fetch_all(base: str, s: requests.Session) -> Dict[str, Any]:
    endpoints = [
        "/casrs/vm/vmList",
        "/casrs/vm/list",
        "/casrs/vm/all",
        "/casrs/monitor/vm",
    ]
    data = None
    for ep in endpoints:
        try:
            data = get_json(s, f"{base.rstrip('/')}{ep}")
            if data:
                break
        except Exception:
            continue
    vms = normalize_vms(data)
    return {"vms": vms}

def main():
    if len(sys.argv) < 4:
        print(json.dumps({"error": "usage: h3c_cas_collect.py <base_url> <user> <pass>"}))
        return
    base, user, pwd = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        s = login_session(base, user, pwd)
        out = fetch_all(base, s)
        print(json.dumps(out, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"error": str(e)}))

if __name__ == "__main__":
    main()
