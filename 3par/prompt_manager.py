"""Prompt Manager Module for 3PAR AI Analysis."""

import datetime
import json
import os
from pathlib import Path


class PromptManager:
    """Manages AI analysis prompts stored in markdown files."""

    def __init__(self, prompts_dir=None):
        if prompts_dir is None:
            prompts_dir = Path(__file__).parent / "prompts"
        self.prompts_dir = Path(prompts_dir)
        if not self.prompts_dir.exists():
            self.prompts_dir.mkdir(parents=True, exist_ok=True)

    def load_prompt(self, prompt_name):
        """Load a prompt from a markdown file."""
        prompt_file = self.prompts_dir / f"{prompt_name}.md"

        if not prompt_file.exists():
            raise FileNotFoundError(f"Prompt file not found: {prompt_file}")

        with open(prompt_file, 'r', encoding='utf-8') as f:
            content = f.read()

        return content.strip()

    def format_prompt(self, prompt_name, **kwargs):
        """Load and format a prompt with given parameters."""
        prompt = self.load_prompt(prompt_name)

        for key, value in kwargs.items():
            placeholder = "{" + key + "}"
            prompt = prompt.replace(placeholder, str(value))

        return prompt


# Global instance
prompt_manager = PromptManager()


def get_dashboard_analysis_prompt():
    """Get the 3PAR dashboard analysis prompt (legacy, uses PROD defaults)."""
    from config import SYSTEMS, SYSTEM_NAME
    cfg = SYSTEMS.get("PROD", {})
    spec_context = get_system_spec_context()
    return prompt_manager.format_prompt(
        "threepar_dashboard",
        system_key="PROD",
        system_name=SYSTEM_NAME,
        host=cfg.get("host", ""),
        model=cfg.get("model", ""),
        spec_context=spec_context,
    )


def get_alerts_analysis_prompt():
    """Get the 3PAR alerts analysis prompt (legacy, uses PROD defaults)."""
    from config import SYSTEMS, SYSTEM_NAME
    cfg = SYSTEMS.get("PROD", {})
    spec_context = get_system_spec_context()
    current_date = datetime.datetime.now().strftime("%Y-%m-%d (%A)")
    return prompt_manager.format_prompt(
        "threepar_alerts",
        system_key="PROD",
        system_name=SYSTEM_NAME,
        host=cfg.get("host", ""),
        model=cfg.get("model", ""),
        spec_context=spec_context,
        current_date=current_date,
    )


def get_system_spec_context(system_key=None):
    """Load system_spec.json and return compact summaries for AI context.

    If system_key is provided (e.g. 'PROD', 'DR', 'UAT'), returns only that system.
    If None, returns summary for all systems.
    Returns empty string if spec file doesn't exist.
    """
    if system_key is None:
        return _get_all_systems_context()
    return _get_single_system_context(system_key)


def _format_single_summary(spec):
    """Format a single system's compact summary."""
    lines = []
    label = spec.get("system_key", "?")
    sys_info = spec.get("system", {})
    if sys_info:
        lines.append(f"  [{label}] {sys_info.get('name', 'N/A')} | Model: {sys_info.get('model', 'N/A')} | State: {sys_info.get('state', 'N/A')}")

    # Control nodes
    cn = spec.get("control_nodes", {})
    if cn:
        nodes = cn.get("nodes", [])
        online = sum(1 for n in nodes if n.get("online"))
        lines.append(f"  [{label}] Control Nodes: {len(nodes)} total, {online} online")

    # CPG capacity (highlight over 85%)
    cpgs = spec.get("cpgs", {})
    if cpgs:
        cpg_lines = []
        for c in cpgs.get("cpgs", []):
            if c.get("max_gib", 0) > 0:
                usage = c.get("usage_pct", 0)
                flag = " **OVER 85%**" if usage > 85 else ""
                cpg_lines.append(f"{c.get('name')}: {usage}% ({c.get('online_gib', 0):.0f}/{c.get('max_gib', 0):.0f} GiB){flag}")
        if cpg_lines:
            lines.append(f"  [{label}] CPG Usage: {'; '.join(cpg_lines)}")

    # Ports
    ports = spec.get("ports", {})
    if ports:
        offline_ports = [p.get("name") for p in ports.get("ports", []) if p.get("state") == "Offline"]
        port_line = f"  [{label}] Ports: {ports.get('total', 0)} total"
        if offline_ports:
            port_line += f" | Offline: {', '.join(offline_ports)}"
        lines.append(port_line)

    # Hosts
    hosts = spec.get("hosts", {})
    if hosts:
        lines.append(f"  [{label}] Hosts: {hosts.get('total', 0)} connected")

    # Alerts (1h)
    recent = spec.get("recent_alerts", {})
    if recent:
        count = recent.get("count", 0)
        lines.append(f"  [{label}] Recent alerts (1h): {count}")

    return "\n".join(lines)


def _get_single_system_context(system_key):
    """Get context for a single system."""
    spec_path = Path(__file__).parent / "system_spec.json"
    if not spec_path.exists():
        return ""

    try:
        with open(spec_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return ""

    # New format: {"systems": {"PROD": {...}, ...}}
    if "systems" in data:
        systems = data.get("systems", {})
        spec = systems.get(system_key)
    # Single-system format: flat dict with "system_key" field
    elif data.get("system_key") == system_key:
        spec = data
    else:
        return ""

    if not spec:
        return ""

    return "## 3PAR System Spec Context\n" + _format_single_summary(spec)


def _get_all_systems_context():
    """Get context for all systems."""
    spec_path = Path(__file__).parent / "system_spec.json"
    if not spec_path.exists():
        return ""

    try:
        with open(spec_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return ""

    if "systems" in data:
        systems = data.get("systems", {})
    else:
        # Single-system: wrap as dict
        if data.get("system_key"):
            systems = {data["system_key"]: data}
        else:
            return ""

    sections = []
    for key in ["PROD", "DR", "UAT"]:
        spec = systems.get(key)
        if spec:
            summary = _format_single_summary(spec)
            if summary:
                sections.append(summary)

    if not sections:
        return ""

    found_keys = [k for k in ["PROD", "DR", "UAT"] if any(k in s for s in sections)]
    env_label = " + ".join(found_keys)
    header = f"## 3PAR System Spec Context ({env_label})"

    return header + "\n\n" + "\n\n".join(sections)


def format_prompt(prompt_name, **kwargs):
    """Convenience function to format a prompt with parameters."""
    return prompt_manager.format_prompt(prompt_name, **kwargs)
