import subprocess

import pytest

from config import ROOT

SCRIPT = ROOT / "infra" / "gpu-setup.sh"
PUBLIC = "IFAGE_DATA_DIR=/data\nRCLONE_CONFIG_IFAGE_PUBLIC_ACCESS_KEY_ID=abc\n"


def check_env(tmp_path, content: str) -> subprocess.CompletedProcess:
    env = tmp_path / ".env"
    env.write_text(content)
    return subprocess.run(["bash", str(SCRIPT), "check-env", str(env)], capture_output=True, text=True)


@pytest.mark.parametrize("content", [
    PUBLIC,
    PUBLIC + "RCLONE_CONFIG_IFAGE_PRIVATE_PASSWORD=secret\nIFAGE_SWISS_HOST=1\n",
    PUBLIC + "export IFAGE_SWISS_HOST='1'\nRCLONE_CONFIG_IFAGE_PRIVATE_S3_SECRET_ACCESS_KEY=\"s\"\n",
    PUBLIC + "RCLONE_CONFIG_IFAGE_PRIVATE_PASSWORD=\nRCLONE_CONFIG_IFAGE_PRIVATE_S3_ACCESS_KEY_ID=''\n",
])
def test_accepted(tmp_path, content):
    assert check_env(tmp_path, content).returncode == 0


@pytest.mark.parametrize("swiss", ["", "IFAGE_SWISS_HOST=\n", "IFAGE_SWISS_HOST=0\n"])
def test_private_keys_off_swiss_host_refused(tmp_path, swiss):
    result = check_env(tmp_path, PUBLIC + swiss + "RCLONE_CONFIG_IFAGE_PRIVATE_S3_SECRET_ACCESS_KEY=topsecret\n")
    assert result.returncode == 1
    assert "RCLONE_CONFIG_IFAGE_PRIVATE_S3_SECRET_ACCESS_KEY" in result.stderr and "topsecret" not in result.stderr


def test_missing_env_refused(tmp_path):
    result = subprocess.run(["bash", str(SCRIPT), "check-env", str(tmp_path / ".env")], capture_output=True, text=True)
    assert result.returncode == 1
