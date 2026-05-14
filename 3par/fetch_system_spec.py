#!/usr/bin/env python3
"""
3PAR SSMC System Spec Fetcher

Fetches system specifications from 3PAR SSMC REST API and stores them as JSON and text.
Includes: system info, control nodes, node alerts (24h), hosts, CPGs, ports,
physical drives, recent alerts (1h), active alerts (24h).

Uses existing token manager for authentication.
"""

import asyncio
import json
import datetime
import os
import sys
import requests
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from threepar_token_manager import ThreeParTokenManager
from config import THREEPAR_HOST, SYSTEM_ID, SYSTEM_NAME


def get_session_cookies():
    """Get valid session cookies from token manager."""
    manager = ThreeParTokenManager()
    auth_data = asyncio.get_event_loop().run_until_complete(manager.ensure_fresh_session())
    return {cookie['name']: cookie['value'] for cookie in auth_data['cookies']}


def _api_get(session, endpoint, timeout=30):
    """Helper: GET from 3PAR SSMC REST API."""
    resp = session.get(f"{THREEPAR_HOST}{endpoint}", timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def fetch_system_specs():
    """Fetch comprehensive system specifications from 3PAR SSMC."""
    cookies = get_session_cookies()
    session = requests.Session()
    session.cookies.update(cookies)
    session.verify = False

    specs = {
        "system_name": SYSTEM_NAME,
        "system_id": SYSTEM_ID,
        "fetch_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
    }

    # 1. System details
    try:
        data = _api_get(session, "/system/REST/systemservice/systems")
        members = data.get("members", [])
        if members:
            s = members[0]
            specs["system"] = {
                "name": s.get("name"),
                "model": s.get("model"),
                "serialNumber": s.get("serialNumber"),
                "state": s.get("localizedState"),
            }
    except Exception as e:
        specs["system_error"] = str(e)

    # 2. Control nodes
    try:
        data = _api_get(session, f"/system/REST/systemservice/systems/{SYSTEM_ID}/nodes")
        members = data.get("members", [])
        node_list = []
        for n in members:
            node_info = {
                "name": n.get("name"),
                "nodeID": n.get("id"),
                "state": n.get("localizedState"),
                "status": n.get("status"),
                "online": n.get("online", False),
                "master": n.get("master", False),
                "inCluster": n.get("inCluster", False),
                "model": n.get("hpModel") or n.get("model"),
                "serialNumber": n.get("serialNumber") or n.get("saleableSerialNumber"),
                "cacheEnabledPct": n.get("cacheEnabledPercentage"),
                "systemLED": n.get("systemLED"),
                "serviceLED": n.get("serviceLED"),
                "kernelVersion": n.get("kernelVersion"),
                "biosVersion": n.get("biosVersion"),
                "uptime": n.get("uptime"),
            }
            node_list.append(node_info)
        specs["control_nodes"] = {"total": len(node_list), "nodes": node_list}
    except Exception as e:
        specs["control_nodes_error"] = str(e)

    # 3. Control node alerts (24h)
    try:
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        cutoff = now - datetime.timedelta(hours=24)
        data = _api_get(session, "/rest/index/resources?category=alerts&count=500&sort=created:desc")
        members = data.get("members", [])
        node_alerts = []
        for a in members:
            created_str = a.get("created", {}).get("iso8601DateTime", "")
            if created_str:
                try:
                    dt_str = created_str[:22] + created_str[25:]
                    created_dt = datetime.datetime.strptime(dt_str, "%Y-%m-%dT%H:%M:%S.%f%z")
                except (ValueError, IndexError):
                    try:
                        dt_str = created_str[:19] + created_str[25:]
                        created_dt = datetime.datetime.strptime(dt_str, "%Y-%m-%dT%H:%M:%S%z")
                    except (ValueError, IndexError):
                        continue
                if created_dt >= cutoff:
                    node_alerts.append({
                        "name": a.get("name", ""),
                        "severity": a.get("severity", ""),
                        "alertState": a.get("alertState", ""),
                        "component": a.get("component", ""),
                        "created": a.get("created", {}).get("localizedDateTime", ""),
                        "repeatCount": a.get("repeatCount", 0),
                        "description": a.get("description", ""),
                    })
        specs["control_node_alerts_24h"] = {
            "fetch_time": now.strftime("%Y-%m-%d %H:%M:%S UTC+08:00"),
            "since": cutoff.strftime("%Y-%m-%d %H:%M:%S UTC+08:00"),
            "count": len(node_alerts),
            "alerts": node_alerts,
        }
    except Exception as e:
        specs["control_node_alerts_error"] = str(e)

    # 4. Hosts
    try:
        data = _api_get(session, f"/provisioning/REST/hostviewservice/systems/{SYSTEM_ID}/hosts")
        members = data.get("members", [])
        hosts = []
        for h in members:
            hosts.append({
                "name": h.get("name"),
                "state": h.get("localizedState"),
                "os": h.get("descriptors", {}).get("operatingSystem"),
                "exported_gib": h.get("volumesExportedSize"),
                "active_paths": h.get("activeHostPathsCount"),
            })
        specs["hosts"] = {"total": len(hosts), "hosts": hosts}
    except Exception as e:
        specs["hosts_error"] = str(e)

    # 5. CPGs
    try:
        data = _api_get(session, "/rest/index/resources?category=cpgs&count=50")
        members = data.get("members", [])
        cpgs = []
        for c in members:
            cpgs.append({
                "name": c.get("name"),
                "state": c.get("localizedState"),
                "raid": c.get("raidTypeText"),
                "type": c.get("deviceTypeText"),
                "max_gib": c.get("totalSpace", 0),
                "online_gib": c.get("usedSpace", 0),
                "free_gib": c.get("freeSpace", 0),
                "usage_pct": round(c.get("usedPercent", 0), 1),
                "volumes": c.get("vvCount", 0),
                "compaction": c.get("compactionRatioAsString", "—"),
            })
        specs["cpgs"] = {"total": len(cpgs), "cpgs": cpgs}
    except Exception as e:
        specs["cpgs_error"] = str(e)

    # 6. Ports
    try:
        data = _api_get(session, f"/system/REST/systemservice/systems/{SYSTEM_ID}/ports")
        members = data.get("members", [])
        ports = []
        for p in members:
            def _speed(v):
                return v.get("text") if isinstance(v, dict) else v
            ports.append({
                "name": p.get("name"),
                "state": p.get("localizedPortState") or p.get("localizedState"),
                "mode": p.get("mode"),
                "type": p.get("localizedPortType"),
                "protocol": p.get("localizedProtocol"),
                "speed": _speed(p.get("configuredSpeed")),
                "current_speed": _speed(p.get("currentSpeed")),
                "connected": p.get("deviceTypeConnected", {}).get("text") if isinstance(p.get("deviceTypeConnected"), dict) else p.get("deviceTypeConnected"),
            })
        specs["ports"] = {"total": len(ports), "ports": ports}
    except Exception as e:
        specs["ports_error"] = str(e)

    # 7. Recent alerts (1h)
    try:
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        cutoff = now - datetime.timedelta(hours=1)
        data = _api_get(session, "/rest/index/resources?category=alerts&count=200&sort=created:desc")
        members = data.get("members", [])
        recent = []
        for a in members:
            created_str = a.get("created", {}).get("iso8601DateTime", "")
            if created_str:
                try:
                    dt_str = created_str[:22] + created_str[25:]
                    created_dt = datetime.datetime.strptime(dt_str, "%Y-%m-%dT%H:%M:%S.%f%z")
                except (ValueError, IndexError):
                    try:
                        dt_str = created_str[:19] + created_str[25:]
                        created_dt = datetime.datetime.strptime(dt_str, "%Y-%m-%dT%H:%M:%S%z")
                    except (ValueError, IndexError):
                        continue
                if created_dt >= cutoff:
                    recent.append({
                        "name": a.get("name", ""),
                        "severity": a.get("severity", ""),
                        "alertState": a.get("alertState", ""),
                        "component": a.get("component", ""),
                        "created": a.get("created", {}).get("localizedDateTime", ""),
                        "created_iso": created_str,
                        "repeatCount": a.get("repeatCount", 0),
                        "description": a.get("description", ""),
                    })
                    if len(recent) >= 10:
                        break
        specs["recent_alerts"] = {
            "fetch_time": now.strftime("%Y-%m-%d %H:%M:%S UTC+08:00"),
            "since": cutoff.strftime("%Y-%m-%d %H:%M:%S UTC+08:00"),
            "count": len(recent),
            "alerts": recent,
        }
    except Exception as e:
        specs["recent_alerts_error"] = str(e)

    # 9. Active alerts (24h) — distinct from control_node_alerts: these are system-level
    try:
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        cutoff = now - datetime.timedelta(hours=24)
        data = _api_get(session, "/rest/index/resources?category=alerts&count=500&sort=created:desc")
        members = data.get("members", [])
        active = []
        for a in members:
            created_str = a.get("created", {}).get("iso8601DateTime", "")
            if created_str:
                try:
                    dt_str = created_str[:22] + created_str[25:]
                    created_dt = datetime.datetime.strptime(dt_str, "%Y-%m-%dT%H:%M:%S.%f%z")
                except (ValueError, IndexError):
                    try:
                        dt_str = created_str[:19] + created_str[25:]
                        created_dt = datetime.datetime.strptime(dt_str, "%Y-%m-%dT%H:%M:%S%z")
                    except (ValueError, IndexError):
                        continue
                if created_dt >= cutoff:
                    active.append({
                        "name": a.get("name", ""),
                        "severity": a.get("severity", ""),
                        "alertState": a.get("alertState", ""),
                        "component": a.get("component", ""),
                        "created": a.get("created", {}).get("localizedDateTime", ""),
                        "repeatCount": a.get("repeatCount", 0),
                        "description": a.get("description", ""),
                    })
        specs["active_alerts_24h"] = {
            "fetch_time": now.strftime("%Y-%m-%d %H:%M:%S UTC+08:00"),
            "since": cutoff.strftime("%Y-%m-%d %H:%M:%S UTC+08:00"),
            "count": len(active),
            "alerts": active,
        }
    except Exception as e:
        specs["active_alerts_error"] = str(e)

    session.close()
    return specs


def format_specs_as_text(specs):
    """Format specs dict as readable text."""
    lines = []
    lines.append("=" * 70)
    lines.append("3PAR SSMC System Specifications")
    lines.append("=" * 70)
    lines.append(f"System Name:    {specs.get('system_name', 'N/A')}")
    lines.append(f"System ID:      {specs.get('system_id', 'N/A')}")
    lines.append(f"Fetch Time:     {specs.get('fetch_time', 'N/A')}")
    lines.append("")

    # System details
    sys_info = specs.get("system", {})
    if sys_info:
        lines.append("-" * 70)
        lines.append("System Details")
        lines.append("-" * 70)
        for key in ["name", "model", "serialNumber", "state"]:
            lines.append(f"{key:20s}: {sys_info.get(key, 'N/A')}")
        lines.append("")

    # Control nodes
    cn = specs.get("control_nodes", {})
    if cn:
        lines.append("-" * 70)
        lines.append("Control Nodes")
        lines.append("-" * 70)
        lines.append(f"Total Nodes:    {cn.get('total', 0)}")
        lines.append("")
        for n in cn.get("nodes", []):
            lines.append(f"  Node:           {n.get('name', 'N/A')} (ID: {n.get('nodeID')})")
            lines.append(f"  State:          {n.get('state', 'N/A')} | Status: {n.get('status', 'N/A')}")
            lines.append(f"  Online:         {n.get('online')} | In Cluster: {n.get('inCluster')} | Master: {n.get('master')}")
            lines.append(f"  Model:          {n.get('model', 'N/A')}")
            lines.append(f"  Cache:          {n.get('cacheEnabledPct')}% enabled")
            lines.append(f"  LEDs:           System={n.get('systemLED')}, Service={n.get('serviceLED')}")
            lines.append(f"  Uptime:         {n.get('uptime', 'N/A')}")
            lines.append("")

    # Hosts
    hosts = specs.get("hosts", {})
    if hosts:
        lines.append("-" * 70)
        lines.append("Hosts Summary")
        lines.append("-" * 70)
        lines.append(f"Total Hosts:    {hosts.get('total', 0)}")
        lines.append("")
        for h in hosts.get("hosts", []):
            lines.append(f"  Name:           {h.get('name', 'N/A')}")
            lines.append(f"  State:          {h.get('state', 'N/A')}")
            lines.append(f"  OS:             {h.get('os', 'N/A')}")
            lines.append(f"  Exported Size:  {h.get('exported_gib', 'N/A')} GiB")
            lines.append(f"  Active Paths:   {h.get('active_paths', 'N/A')}")
            lines.append("")

    # CPGs
    cpgs = specs.get("cpgs", {})
    if cpgs:
        lines.append("-" * 70)
        lines.append("CPGs (Common Provisioning Groups)")
        lines.append("-" * 70)
        lines.append(f"Total CPGs:     {cpgs.get('total', 0)}")
        lines.append("")
        for c in cpgs.get("cpgs", []):
            lines.append(f"  Name:           {c.get('name', 'N/A')}")
            lines.append(f"  State:          {c.get('state', 'N/A')}")
            lines.append(f"  RAID:           {c.get('raid', 'N/A')}")
            lines.append(f"  Type:           {c.get('type', 'N/A')}")
            lines.append(f"  Total:          {c.get('max_gib', 0):.1f} GiB")
            lines.append(f"  Online:         {c.get('online_gib', 0):.1f} GiB")
            lines.append(f"  Free:           {c.get('free_gib', 0):.1f} GiB")
            lines.append(f"  Usage:          {c.get('usage_pct', 0)}%")
            lines.append(f"  Volumes:        {c.get('volumes', 0)}")
            lines.append(f"  Compaction:     {c.get('compaction', '—')}")
            lines.append("")

    # Ports
    ports = specs.get("ports", {})
    if ports:
        lines.append("-" * 70)
        lines.append("Ports Summary")
        lines.append("-" * 70)
        lines.append(f"Total Ports:    {ports.get('total', 0)}")
        lines.append("")
        for p in ports.get("ports", []):
            lines.append(f"  Name:           {p.get('name', 'N/A')}")
            lines.append(f"  State:          {p.get('state', 'N/A')}")
            lines.append(f"  Mode:           {p.get('mode', 'N/A')}")
            lines.append(f"  Type:           {p.get('type', 'N/A')}")
            lines.append(f"  Protocol:       {p.get('protocol', 'N/A')}")
            lines.append(f"  Speed:          {p.get('speed', 'N/A')}")
            lines.append(f"  Current Speed:  {p.get('current_speed', 'N/A')}")
            lines.append(f"  Connected:      {p.get('connected', 'N/A')}")
            lines.append("")

    # Recent alerts (1h)
    recent = specs.get("recent_alerts", {})
    if recent:
        lines.append("-" * 70)
        lines.append("Recent Alerts (Within 1 Hour)")
        lines.append("-" * 70)
        lines.append(f"Fetch Time:     {recent.get('fetch_time', 'N/A')}")
        lines.append(f"Since:          {recent.get('since', 'N/A')}")
        lines.append(f"Total Found:    {recent.get('count', 0)}")
        lines.append("")
        for i, a in enumerate(recent.get("alerts", []), 1):
            lines.append(f"  [{i}] {a.get('name', 'N/A')}")
            lines.append(f"      Severity:     {a.get('severity', 'N/A')}")
            lines.append(f"      State:        {a.get('alertState', 'N/A')}")
            lines.append(f"      Component:    {a.get('component', 'N/A')}")
            lines.append(f"      Created:      {a.get('created', 'N/A')}")
            lines.append(f"      Repeat Count: {a.get('repeatCount', 0)}")
            lines.append("")
        if not recent.get("alerts"):
            lines.append("  No alerts found within the last hour.")
            lines.append("")

    # Active alerts (24h)
    active = specs.get("active_alerts_24h", {})
    if active:
        lines.append("-" * 70)
        lines.append("Active Alerts (Within 24 Hours)")
        lines.append("-" * 70)
        lines.append(f"Fetch Time:     {active.get('fetch_time', 'N/A')}")
        lines.append(f"Since:          {active.get('since', 'N/A')}")
        lines.append(f"Total Found:    {active.get('count', 0)}")
        lines.append("")
        for i, a in enumerate(active.get("alerts", []), 1):
            lines.append(f"  [{i}] {a.get('name', 'N/A')}")
            lines.append(f"      Severity:     {a.get('severity', 'N/A')}")
            lines.append(f"      State:        {a.get('alertState', 'N/A')}")
            lines.append(f"      Component:    {a.get('component', 'N/A')}")
            lines.append(f"      Created:      {a.get('created', 'N/A')}")
            lines.append(f"      Repeat Count: {a.get('repeatCount', 0)}")
            lines.append("")
        if not active.get("alerts"):
            lines.append("  No alerts found within the last 24 hours.")
            lines.append("")

    lines.append("=" * 70)
    lines.append("End of System Specifications")
    lines.append("=" * 70)

    return "\n".join(lines)


def main():
    print("Fetching 3PAR SSMC system specifications...")

    specs = fetch_system_specs()

    # Save as JSON
    json_path = Path(__file__).parent / "system_spec.json"
    with open(json_path, "w") as f:
        json.dump(specs, f, indent=2, ensure_ascii=False)
    print(f"JSON saved to: {json_path}")

    # Save as formatted text
    text_content = format_specs_as_text(specs)
    txt_path = Path(__file__).parent / "system_spec.txt"
    with open(txt_path, "w") as f:
        f.write(text_content)
    print(f"Text saved to: {txt_path}")

    print("\nDone!")
    print(text_content)


if __name__ == "__main__":
    main()
