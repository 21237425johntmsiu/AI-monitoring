"""Prompt Manager Module for 3PAR AI Analysis."""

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
    """Get the 3PAR dashboard analysis prompt."""
    return prompt_manager.load_prompt("threepar_dashboard")


def get_alerts_analysis_prompt():
    """Get the 3PAR alerts analysis prompt."""
    return prompt_manager.load_prompt("threepar_alerts")


def get_system_spec_context(spec_path=None):
    """Load system_spec.json and return a compact summary for AI context.

    Returns a formatted text block with key metrics (CPG usage, node health,
    drive status, offline ports) suitable for injecting into AI prompts.
    Returns empty string if spec file doesn't exist.
    """
    if spec_path is None:
        spec_path = Path(__file__).parent / "system_spec.json"

    if not spec_path.exists():
        return ""

    try:
        with open(spec_path, 'r', encoding='utf-8') as f:
            spec = json.load(f)
    except Exception:
        return ""

    lines = []
    lines.append("## 3PAR System Spec Context")

    # System info
    sys_info = spec.get("system", {})
    if sys_info:
        lines.append(f"- System: {sys_info.get('name', 'N/A')} | Model: {sys_info.get('model', 'N/A')} | State: {sys_info.get('state', 'N/A')}")

    # Control nodes
    cn = spec.get("control_nodes", {})
    if cn:
        nodes = cn.get("nodes", [])
        online = sum(1 for n in nodes if n.get("online"))
        critical_nodes = []
        for n in nodes:
            alerts = n.get("newAlerts", {})
            crit = alerts.get("EVENT_SEVERITY_CRITICAL", 0)
            if crit > 0:
                critical_nodes.append(f"{n.get('name')}({crit} critical)")
        cn_line = f"- Control Nodes: {len(nodes)} total, {online} online"
        if critical_nodes:
            cn_line += f" | Nodes with critical alerts: {', '.join(critical_nodes)}"
        lines.append(cn_line)

    # CPG capacity (highlight over 85%)
    cpgs = spec.get("cpgs", {})
    if cpgs:
        cpg_lines = []
        for c in cpgs.get("cpgs", []):
            if c.get("max_gib", 0) > 0:  # skip empty CPGs
                usage = c.get("usage_pct", 0)
                flag = " **OVER 85%**" if usage > 85 else ""
                cpg_lines.append(f"{c.get('name')}: {usage}% ({c.get('online_gib', 0):.0f}/{c.get('max_gib', 0):.0f} GiB){flag}")
        if cpg_lines:
            lines.append(f"- CPG Usage: {'; '.join(cpg_lines)}")

    # Physical drives (only if present in spec - legacy data)
    pd = spec.get("physical_drives", {})
    if pd:
        cap = pd.get("capacity_by_type", {})
        drive_parts = []
        for dtype, info in cap.items():
            drive_parts.append(f"{dtype}: {info['count']} drives, {info['usage_pct']}% used, failed={info['failed_gib']:.0f} GiB")
        lines.append(f"- Physical Drives: {pd.get('total', 0)} total | {'; '.join(drive_parts)}")

    # Offline ports
    ports = spec.get("ports", {})
    if ports:
        offline_ports = [p.get("name") for p in ports.get("ports", []) if p.get("state") == "Offline"]
        port_line = f"- Ports: {ports.get('total', 0)} total"
        if offline_ports:
            port_line += f" | Offline: {', '.join(offline_ports)}"
        lines.append(port_line)

    # Hosts
    hosts = spec.get("hosts", {})
    if hosts:
        lines.append(f"- Hosts: {hosts.get('total', 0)} connected")

    return "\n".join(lines)


def format_prompt(prompt_name, **kwargs):
    """Convenience function to format a prompt with parameters."""
    return prompt_manager.format_prompt(prompt_name, **kwargs)
