import pytest
import subprocess
from unittest.mock import MagicMock
from minisweagent.agents.cli import CLIAgent, CLIAgentConfig

@pytest.fixture
def mock_env():
    env = MagicMock()
    env.get_template_vars.return_value = {}
    return env

@pytest.fixture
def mock_model():
    model = MagicMock()
    model.get_template_vars.return_value = {}
    return model

def test_successful_run(mock_env, mock_model):
    config = {
        "command_template": "echo {{task}}",
        "extract_stats_regex": {
            "tokens": "Tokens: (\\d+)"
        },
        "extract_patch_command": "git diff"
    }

    agent = CLIAgent(mock_model, mock_env, config=config)

    mock_env.execute.side_effect = [
        {"returncode": 0, "stdout": "Task output\nTokens: 123", "stderr": ""}, # command execution
        {"returncode": 0, "stdout": "diff content", "stderr": ""} # patch extraction
    ]

    status, result = agent.run("do something")

    assert status == "success"
    assert result == "diff content"
    assert agent.last_run_stats["tokens"] == 123
    assert agent.last_run_stats["exit_code"] == 0

    mock_env.execute.assert_any_call("echo do something", timeout=600)

def test_failure_run(mock_env, mock_model):
    config = {
        "command_template": "fail_command",
    }
    agent = CLIAgent(mock_model, mock_env, config=config)

    mock_env.execute.side_effect = [
        {"returncode": 1, "stdout": "", "stderr": "Error happened"},
        {"returncode": 0, "stdout": "partial diff", "stderr": ""}
    ]

    status, result = agent.run("task")
    assert status == "failure"
    assert "Error happened" in result
    assert "partial diff" in result

def test_setup_commands(mock_env, mock_model):
    config = {
        "command_template": "cmd",
        "setup_commands": ["pip install foo"]
    }
    agent = CLIAgent(mock_model, mock_env, config=config)

    mock_env.execute.side_effect = [
        {"returncode": 0, "stdout": "", "stderr": ""}, # setup
        {"returncode": 0, "stdout": "", "stderr": ""}, # cmd
        {"returncode": 0, "stdout": "", "stderr": ""}  # diff
    ]

    agent.run("task")
    mock_env.execute.assert_any_call("pip install foo")

def test_stats_parsing(mock_env, mock_model):
    config = {
        "command_template": "cmd",
        "extract_stats_regex": {
            "cost": "Cost: \\$(\\d+\\.\\d+)",
            "time": "Time: (\\d+)s"
        }
    }
    agent = CLIAgent(mock_model, mock_env, config=config)

    mock_env.execute.side_effect = [
        {"returncode": 0, "stdout": "Cost: $1.50\nTime: 42s", "stderr": ""},
        {"returncode": 0, "stdout": "", "stderr": ""}
    ]

    agent.run("task")
    assert agent.last_run_stats["cost"] == 1.50
    assert agent.last_run_stats["time"] == 42

def test_timeout_handling(mock_env, mock_model):
    config = {
        "command_template": "sleepy_cmd",
        "timeout": 1,
        "extract_stats_regex": {"tokens": "Tokens: (\\d+)"}
    }
    agent = CLIAgent(mock_model, mock_env, config=config)

    mock_env.execute.side_effect = subprocess.TimeoutExpired(cmd="sleepy_cmd", timeout=1, output=b"Tokens: 50")

    status, result = agent.run("task")

    assert status == "timeout"
    assert "Process timed out" in result
    assert agent.last_run_stats["exit_code"] == 124
    assert agent.last_run_stats["tokens"] == 50

    # Verify timeout was passed
    mock_env.execute.assert_called_with("sleepy_cmd", timeout=1)
