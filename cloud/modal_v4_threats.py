# SPDX-License-Identifier: MIT
"""M2 pilot: Gen 5 + a threat branch (NXNN v4), cloud only.

The network is Gen 5's exact geometry (hidden 1024, one input bucket, no mirror, one output bucket) with the
NXNN v4 threat branch (16-wide) added. The warm start copies Gen 5's piece weights and output columns and seeds
the branch; the branch output columns are zero, so step 0 evaluates exactly like Gen 5 and the only thing that
changes is what the branch learns. This is the approved pilot from docs/nnue-v4.md.

Runs on the second Modal account (iphonetoredmagicuser), which has the 24-file gen5/ corpus subset (~408M
positions: selfplay, graded and lichess), not the 28-file Gen 5 corpus. That is enough for a fine-tune pilot; a
control arm and the full corpus can follow if the screen is ambiguous.

  modal run --detach --profile iphonetoredmagicuser cloud/modal_v4_threats.py --run m2-2026-12-06 --minutes 45

Output (weights, .nnue, logs) goes to trident-m2-output/<run>/.
"""
import json
import os
import subprocess
import tempfile

import modal

CODE = "/home/mark/projects/trident"
# Gen 5 winner (v1 h1024). Trainer weights, not the .nnue export.
WARM = "/home/mark/projects/trident-nnue/build-nets/archive/g5ab-2026-12-03/ab-B.pt"
TAR = os.path.join(tempfile.gettempdir(), "trident-v4-code.tar")

if modal.is_local():
    subprocess.run(
        ["tar", "-C", CODE, "-cf", TAR, "--exclude=build-nets", "--exclude=.git", "--exclude=__pycache__",
         "--exclude=engine", "--exclude=nets", "--exclude=experiments", "trainer", "tools"],
        check=True,
    )

app = modal.App("trident-m2-threats")
inp = modal.Volume.from_name("trident-proof-input")
out = modal.Volume.from_name("trident-m2-output", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("torch==2.15.0", "numpy")
    .add_local_file(TAR, "/root/code.tar")
    .add_local_file(WARM, "/root/g5-ab-B.pt")
)


@app.function(image=image, gpu="L40S", cpu=8.0, memory=16384, timeout=6 * 3600,
              volumes={"/data": inp, "/out": out})
def train(run: str, minutes: int, epochs: int, save_steps: int, block_hidden: int, lr: float) -> dict:
    import glob
    import threading

    subprocess.run(["mkdir", "-p", "/repo"], check=True)
    subprocess.run(["tar", "-xf", "/root/code.tar", "-C", "/repo"], check=True)
    os.makedirs(f"/out/{run}", exist_ok=True)

    # Every 32-byte record file under gen5/ (selfplay, graded, lichess). Skip anything that is not a whole number
    # of records or is too small to matter (there is a 111-byte index file under gen5/lichess).
    files = sorted(f for f in glob.glob("/data/gen5/**/*.bin", recursive=True)
                   if os.path.getsize(f) % 32 == 0 and os.path.getsize(f) >= (1 << 20))
    positions = sum(os.path.getsize(f) for f in files) // 32
    if not files:
        raise SystemExit("no usable gen5 data files")
    print(f"data: {len(files)} files, {positions:,} positions", flush=True)

    stop = threading.Event()

    def commit():
        while not stop.wait(60):
            try:
                out.commit()
            except Exception:
                pass

    threading.Thread(target=commit, daemon=True).start()

    cmd = [
        "python", "-I", "/repo/trainer/train.py",
        "--data", *files,
        "--out", f"/out/{run}/g5-threats.nnue",
        "--hidden", "1024",
        "--block", "threats", "--block-hidden", str(block_hidden),
        "--init-from", "/root/g5-ab-B.pt",
        "--batch", "8192", "--lr", str(lr), "--wdl", "0.4",
        "--stream", "16000000", "--epochs", str(epochs),
        "--time-budget", str(minutes), "--save-steps", str(save_steps),
        "--device", "auto",
    ]
    print(" ".join(cmd), flush=True)
    proc = subprocess.run(cmd, check=False)
    stop.set()
    out.commit()
    return {"run": run, "exit": proc.returncode}


@app.local_entrypoint()
def main(run: str = "m2-2026-12-06", minutes: int = 45, epochs: int = 20, save_steps: int = 20000,
         block_hidden: int = 16, lr: float = 0.0002):
    print(json.dumps(train.remote(run, minutes, epochs, save_steps, block_hidden, lr), indent=1))
