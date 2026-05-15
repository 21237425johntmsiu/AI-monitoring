"""Prompt Manager Module for Zabbix AI Analysis.

Handles loading, managing and formatting prompts for Zabbix AI analysis.
"""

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
        
        # Replace placeholders in the format {variable_name}
        for key, value in kwargs.items():
            placeholder = "{" + key + "}"
            prompt = prompt.replace(placeholder, str(value))
        
        return prompt
    
    def get_dashboard_analysis_prompt(self):
        """Get the dashboard analysis prompt (backward compat, points to zabbix_problems)."""
        return self.load_prompt("zabbix_problems")
    
    def get_zabbix_problems_prompt(self):
        """Get the Zabbix Problems dashboard prompt."""
        return self.load_prompt("zabbix_problems")
    
    def get_zabbix_severity_prompt(self):
        """Get the Zabbix Severity analysis prompt."""
        return self.load_prompt("zabbix_severity")
    
    def get_zabbix_graph_analysis_prompt(self):
        """Get the Zabbix Graph Analysis prompt."""
        return self.load_prompt("zabbix_graph_analysis")
    
    def get_specific_metric_prompt(self, metric_name):
        """Get a prompt focused on a specific metric."""
        try:
            return self.load_prompt(f"metric_{metric_name}_analysis")
        except FileNotFoundError:
            # Return a generic metric prompt if specific one doesn't exist
            return self.format_prompt(
                "zabbix_problems",
                focus=f"specifically focusing on {metric_name}"
            )


# Global instance
prompt_manager = PromptManager()


def get_dashboard_analysis_prompt():
    """Convenience function to get dashboard analysis prompt."""
    return prompt_manager.get_dashboard_analysis_prompt()


def get_zabbix_problems_prompt():
    """Convenience function to get Zabbix problems prompt."""
    return prompt_manager.get_zabbix_problems_prompt()


def get_zabbix_severity_prompt():
    """Convenience function to get Zabbix severity prompt."""
    return prompt_manager.get_zabbix_severity_prompt()


def get_zabbix_graph_analysis_prompt():
    """Convenience function to get Zabbix graph analysis prompt."""
    return prompt_manager.get_zabbix_graph_analysis_prompt()


def get_specific_metric_prompt(metric_name):
    """Convenience function to get specific metric prompt."""
    return prompt_manager.get_specific_metric_prompt(metric_name)


def format_prompt(prompt_name, **kwargs):
    """Convenience function to format a prompt with parameters."""
    return prompt_manager.format_prompt(prompt_name, **kwargs)
