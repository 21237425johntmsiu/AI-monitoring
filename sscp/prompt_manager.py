"""Prompt Manager Module for SSCP AI Analysis.

Handles loading, managing and formatting prompts for SSCP AI analysis.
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
        
        for key, value in kwargs.items():
            placeholder = "{" + key + "}"
            prompt = prompt.replace(placeholder, str(value))
        
        return prompt


# Global instance
prompt_manager = PromptManager()


def get_sscp_dashboard_prompt():
    """Get the SSCP dashboard analysis prompt."""
    return prompt_manager.load_prompt("sscp_dashboard")


def format_prompt(prompt_name, **kwargs):
    """Convenience function to format a prompt with parameters."""
    return prompt_manager.format_prompt(prompt_name, **kwargs)
