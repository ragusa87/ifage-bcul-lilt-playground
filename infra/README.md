# GPU instance

Training runs on an Infomaniak Public Cloud GPU VM (OpenStack, region `dc3-a`); everything else runs on the laptop.
The laptop needs the `openstack` CLI with the cloud `PCP-RCSFMPD-dc3-a` in `~/.config/openstack/clouds.yaml`
(override with `OS_CLOUD`).

## What already exists

| Resource | Name | Notes |
| -------- | ---- | ----- |
| Volume | `ifage-data` | 200 GB `CEPH_1_perf1`, ext4 labelled `ifage-data`, holds a copy of the public bucket (~91 GB: DBs, model-input files, PDFs, OCR PDFs, weights). `delete_on_termination: false`, so it survives the VM. Billed while it exists, attached or not |
| Key pair | `laurent` | `~/.ssh/id_ed25519.pub` |
| Security group | `ssh` | port 22 in |

The VM itself is disposable: create it for a training session, delete it after.

## 1. Create the VM

```
just gpu-up
```

Creates `ifage-gpu` (`nvl4-a8-ram16-disk80-perf1`: Nvidia L4 24 GB, 8 vCPU, 16 GB RAM, 80 GB disk; image Ubuntu 24.04,
network `ext-net1`) with [gpu-init.yaml](gpu-init.yaml) as cloud-init, then attaches `ifage-data`. Cloud-init mounts the
volume by label on `/mnt/data`, links `~/ifage-data` to it, installs the NVIDIA driver and reboots. After a few minutes:

```
ssh ubuntu@<ip> nvidia-smi        # lists the L4
```

## 2. Bootstrap

From the laptop, at the repo root (the SSH agent must hold a key with access to the GitLab repo):

```
scp infra/gpu-setup.sh .env ubuntu@<ip>:
ssh -A ubuntu@<ip> bash gpu-setup.sh
```

`gpu-setup.sh` installs `git`, `sqlite3`, `tmux`, `uv`, `just` and `rclone`, clones the repo into `~/bcul-ifage`, moves
`~/.env` there with `IFAGE_DATA_DIR=~/ifage-data` (the volume), runs `uv sync` in `training/` and checks that torch sees
the GPU. Running it again pulls the repo and resyncs.

## 3. Train

```
ssh -A -L 6006:localhost:6006 ubuntu@<ip>
tmux new -s train
cd ~/bcul-ifage
just training run baseline 2>&1 | tee ~/baseline.log
```

- `run` pulls the source DB and the export's model-input files (files already on the volume are verified, not
  downloaded again), trains, evaluates on val, test and the config's `outside` exports, and uploads the run to
  `ifage_public:$IFAGE_PUBLIC_BUCKET/weights/<run>`.
- Detach with `Ctrl-b d`, reattach with `tmux attach -t train`; the run survives a dropped connection.
- Curves: `just training tensorboard` in a second tmux window, then http://localhost:6006 on the laptop.
- Score an intermediate epoch while the run goes on: `just training eval-checkpoint baseline <step> baseline-e1`
  (waits for the checkpoint, scores it on val, uploads it). The step is a multiple of the steps per epoch printed at
  the start of training.
- Before a run, tag the commit it uses (`<date>-<source>-<export>`, see the root README) and push the tag.

## 4. Stop paying

```
just gpu-down ubuntu@<ip>
```

Stops tmux and TensorBoard, shreds the `.env` on the VM, unmounts the volume and deletes the VM. `ifage-data` stays
`available` for the next `just gpu-up`. Run it only once `run` has uploaded the weights (or after
`just training weights-push <run>`); anything else on the VM's own disk is lost.

Billing is hourly and depends on the state:

| State | Billed |
| ----- | ------ |
| VM running | GPU, disk, IPv4 |
| VM shut off | GPU (still reserved), disk, IPv4 |
| VM shelved | disk image, IPv4; GPU freed, not guaranteed on unshelve |
| VM deleted, volume kept | the 200 GB volume only |

Delete the volume too (`openstack volume delete ifage-data`) once no more training is planned; the bucket keeps
everything it holds.

## Seeding a new volume

Only needed if `ifage-data` is deleted. Create a 200 GB volume, attach it to a small VM (`a2-ram4-disk50-perf1`),
format it with `sudo mkfs.ext4 -L ifage-data /dev/<disk>`, mount it on `/mnt/data`, copy the bucket with
`rclone copy ifage_public:$IFAGE_PUBLIC_BUCKET /mnt/data` (91 GB in about 15 minutes on 2026-12-15), unmount, detach
and delete the small VM.
