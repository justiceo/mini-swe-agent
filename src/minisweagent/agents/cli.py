from dataclasses import dataclass, field, asdict
import re
import subprocess
import time
from typing import Any

from jinja2 import StrictUndefined, Template
from minisweagent import Environment, Model, Agent

@dataclass
class CLIAgentConfig:
    command_template: str
    timeout: int = 600
    setup_commands: list[str] = field(default_factory=list)
    extract_stats_regex: dict[str, str] = field(default_factory=dict)
    extract_patch_command: str = "git diff"

class CLIAgent:
    def __init__(self, model: Model, env: Environment, *, config_class: type = CLIAgentConfig, **kwargs):
        # We might receive 'config' as a dict in kwargs if passed via CLI config,
        # or we might receive individual fields.
        # The runner seems to pass **config.get("agent", {})

        # We need to handle 'agent_class' being in kwargs if it was passed from yaml
        kwargs.pop('agent_class', None)

        # If 'config' key is present in kwargs (nested config structure), use it
        # We filter kwargs to only pass fields defined in CLIAgentConfig to avoid TypeError
        config_kwargs = {}
        if 'config' in kwargs and isinstance(kwargs['config'], dict):
             config_kwargs = kwargs['config']
        else:
             config_kwargs = kwargs

        # Better: use __annotations__ or dataclasses.fields
        from dataclasses import fields
        valid_fields = {f.name for f in fields(config_class)}

        filtered_kwargs = {k: v for k, v in config_kwargs.items() if k in valid_fields}
        self.config = config_class(**filtered_kwargs)

        self.env = env
        self.model = model # Not used but required by Agent protocol/interface
        self.messages = [] # Required by Agent protocol

    def run(self, task: str, **kwargs) -> tuple[str, str]:
        """Run the CLI agent. Return exit status & patch/result"""

        # Install setup commands if any
        for cmd in self.config.setup_commands:
            out = self.env.execute(cmd)
            if out["returncode"] != 0:
                 return "setup_error", f"Setup failed: {out.get('stderr', '')}"

        # Render command
        template_vars = {
            "task": task,
            "cost_limit": kwargs.get("config", {}).get("cost_limit", 10.0), # Example fallback
            **kwargs
        }

        # Add model and environment template vars if available
        if hasattr(self.model, "get_template_vars"):
            template_vars |= self.model.get_template_vars()
        if hasattr(self.env, "get_template_vars"):
            template_vars |= self.env.get_template_vars()

        command = Template(self.config.command_template, undefined=StrictUndefined).render(**template_vars)

        start_time = time.time()
        output = {"stdout": "", "stderr": "", "returncode": 0}
        try:
            output = self.env.execute(command, timeout=self.config.timeout)
        except (TimeoutError, subprocess.TimeoutExpired) as e:
            # Capture partial output if available
            stdout = e.output.decode("utf-8", errors="replace") if hasattr(e, "output") and isinstance(e.output, bytes) else getattr(e, "output", "") or ""
            stderr = e.stderr.decode("utf-8", errors="replace") if hasattr(e, "stderr") and isinstance(e.stderr, bytes) else getattr(e, "stderr", "") or ""

            # Since we reverted LocalEnvironment to combine streams, stdout might contain everything
            # But if env raises exception, we depend on what exception contains.
            # LocalEnvironment now catches exceptions and returns dict, so this except block might not be reached for LocalEnvironment.
            # However, other environments (like Docker) might still raise exceptions.

            duration = time.time() - start_time
            stats = self._extract_stats(str(stdout) + "\n" + str(stderr))
            stats["duration_sec"] = duration
            stats["exit_code"] = 124 # Timeout
            self.last_run_stats = stats

            return "timeout", "Process timed out"

        duration = time.time() - start_time

        # Check return code
        return_code = output.get("returncode", 0)

        # Handle combined output from LocalEnvironment or separated output from others
        raw_output = output.get("output", "")
        if not raw_output:
            raw_output = output.get("stdout", "") + "\n" + output.get("stderr", "")

        stats = self._extract_stats(raw_output)
        stats["duration_sec"] = duration
        stats["exit_code"] = return_code

        patch = self._get_patch()

        self.last_run_stats = stats

        if return_code != 0:
            return "failure", f"Command failed with code {return_code}. Output: {raw_output}\nPatch: {patch}"

        return "success", patch

    def _extract_stats(self, output: str) -> dict:
        stats = {}
        for key, pattern in self.config.extract_stats_regex.items():
            match = re.search(pattern, output)
            if match:
                try:
                    stats[key] = float(match.group(1)) if '.' in match.group(1) else int(match.group(1))
                except ValueError:
                    stats[key] = match.group(1)
        return stats

    def _get_patch(self) -> str:
        # Run git diff or custom command
        out = self.env.execute(self.config.extract_patch_command)
        return out.get("stdout", "")
