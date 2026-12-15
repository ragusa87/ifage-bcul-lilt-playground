import subprocess

from config import ROOT

SCRIPT = ROOT / "infra" / "gpu-setup.sh"
PUBLIC = "IFAGE_DATA_DIR=/data\nRCLONE_CONFIG_IFAGE_PUBLIC_ACCESS_KEY_ID=abc\n"


def check_env(tmp_path, content: str) -> subprocess.CompletedProcess:
    env = tmp_path / ".env"
    env.write_text(content)
    return subprocess.run(["bash", str(SCRIPT), "check-env", str(env)], capture_output=True, text=True)


def test_accepted(tmp_path):
    assert check_env(tmp_path, PUBLIC).returncode == 0


def test_missing_env_refused(tmp_path):
    result = subprocess.run(["bash", str(SCRIPT), "check-env", str(tmp_path / ".env")], capture_output=True, text=True)
    assert result.returncode == 1
