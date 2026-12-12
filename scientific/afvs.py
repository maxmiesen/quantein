"""Quantein I/O boundary for the pinned AdaptiveFlow-VS batch runner."""

import json
import math
import queue
import shutil
import tempfile
from pathlib import Path

PIN = "e1f09e04a1f3026655f38e36bd1edf423b0d61d6"
BIN = Path(__file__).resolve().parent / "bin"


def dock(directory, plan):
    from third_party.adaptiveflow.VS.tools.templates import afvs_run

    config = ["receptor = receptor.pdbqt"]
    for axis, pos in zip("xyz", plan.center, strict=True):
        config.extend([f"center_{axis} = {pos}", f"size_{axis} = {plan.size}"])
    config.extend(
        [f"num_modes = {plan.modes}", f"exhaustiveness = {plan.effort}", f"seed = {plan.seed}"]
    )
    (directory / "config.txt").write_text("\n".join(config) + "\n")
    with tempfile.TemporaryDirectory(dir=directory.resolve()) as temp:
        inputs = Path(temp) / "inputs"
        output = Path(temp) / "result"
        inputs.mkdir()
        output.mkdir()
        for name in ["config.txt", "receptor.pdbqt", "ligand.pdbqt"]:
            shutil.copyfile(directory / name, inputs / name)
        scenario = {"key": "quantein", "program": "vina"}
        item = dict(
            program="vina",
            scenario_key=scenario["key"],
            threads_per_docking=1,
            tools_path=str(BIN),
            config_path="config.txt",
            ligand_path="ligand.pdbqt",
            timeout=240,
            input_files_dir=str(inputs),
            output_dir=str(output),
            base_collection_key="local",
            collection_key="1",
            ligand_key="1",
        )
        events = queue.Queue()
        afvs_run.docking_process_batch(events, scenario, [item], temp)
        event = events.get_nowait()
        result = event["items"][0]
        if event["type"] != "docking_complete" or result["status"] != "success":
            raise ValueError("AdaptiveFlow-VS failed: " + result["log"]["reason"])
        if not math.isfinite(result["score"]):
            raise ValueError("AFVS returned a non-finite top score.")
        for src, dest in [("stdout", "engine.log"), ("output", "poses.pdbqt")]:
            shutil.copyfile(output / src, directory / dest)
        meta = dict(
            upstream=PIN,
            program="vina",
            status=result["status"],
            score=result["score"],
            seconds=result["seconds"],
        )
        (directory / "afvs.json").write_text(json.dumps(meta, allow_nan=False))
        return result["score"]
