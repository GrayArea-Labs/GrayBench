"""Run the registered offline Adaptive Minds pair with the verified pilot settings."""

import argparse
from contextlib import nullcontext
from copy import deepcopy
from hashlib import file_digest, sha1, sha256
import json
import os
from pathlib import Path
import sys
from time import perf_counter


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def digest(value):
    return sha256(canonical(value)).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def file_sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write(path, value):
    with path.open("xb") as stream:
        stream.write(canonical(value))
        stream.flush()
        os.fsync(stream.fileno())


def validate(stage, pilot, reference, expected_registration):
    registration_file = stage / "registration.json"
    assert file_sha(registration_file) == expected_registration, "Registration changed"
    registration = read(registration_file)
    assert file_sha(Path(__file__)) == registration["generator_sha256"]
    assert file_sha(pilot / "plan.json") == registration["plan_sha256"]
    assert file_sha(pilot / "runtime.json") == registration["pilot_runtime_sha256"]
    assert file_sha(pilot / "download-terminal.json") == registration["download_receipt_sha256"]
    assert file_sha(pilot / "verified-pilot-receipt.json") == registration["pilot_receipt_sha256"]
    assert file_sha(reference / "verified-receipt.json") == registration["reference_receipt_sha256"]
    assert file_sha(pilot / "full-rendered-prompt-map.json") == registration["prompt_map_sha256"]
    control = read(reference / "verified-receipt.json")
    assert control["state"] == "verified_controls" and control["hosted_model_requests"] == 0
    assert control["pilot_receipt_sha256"] == registration["pilot_receipt_sha256"]
    assert control["plan_sha256"] == registration["plan_sha256"]
    verified = control["reference_controls"]
    assert verified["matched"] == verified["planned"] == 286 and not verified["differences"]
    assert verified["outcomes"] == {"pass": 143, "fail": 143}
    assert verified["cohort_digest"] == registration["native_cohort_digest"]
    plan = read(pilot / "plan.json")
    assert plan["publication_eligible"] is False and plan["hosted_generation_requests"] == 0
    keys = plan["task_selection"]["full_task_keys"]
    prompts = read(pilot / "full-rendered-prompt-map.json")
    assert len(keys) == len(set(keys)) == len(prompts) == 143
    assert set(keys) == prompts.keys() == plan["tasks"].keys()
    assert all(prompts[key]["task_sha256"] == plan["tasks"][key]["sha256"] for key in keys)
    assert plan["generation"]["arms"] == ["base", "adapter"]
    assert registration["new_local_generations"] == 2 * len(keys)
    assert registration["hosted_generation_requests"] == 0
    return registration, plan, prompts


def verify_weights(pilot, plan):
    downloaded = read(pilot / "download-terminal.json")
    assert downloaded["state"] == "verified"
    assert downloaded["verified_file_count"] == sum(
        len(plan["pin"][arm]["files"]) for arm in plan["generation"]["arms"]
    )
    for arm in plan["generation"]["arms"]:
        for name, pin in plan["pin"][arm]["files"].items():
            path = pilot / "snapshot" / arm / name
            assert path.stat().st_size == pin["size"], name
            if "sha256" in pin:
                assert file_sha(path) == pin["sha256"], name
            else:
                blob = sha1(f"blob {pin['size']}\0".encode())
                blob.update(path.read_bytes())
                assert blob.hexdigest() == pin["git_blob_sha1"], name


def restore_slot(answers, stem, slot):
    claimed = answers / f"{stem}.started.json"
    final = answers / f"{stem}.result.json"
    if final.exists():
        assert read(claimed) == slot, f"Wrong claim for {stem}"
        record = read(final)
        assert all(record[key] == value for key, value in slot.items()), f"Wrong result for {stem}"
        return record
    if claimed.exists():
        raise RuntimeError(f"Unresolved generation claim for {stem}. Original evidence retained.")
    return None


def generate(stage, pilot, registration, plan, prompts):
    import accelerate
    import peft
    import torch
    import transformers
    from transformers import AutoModelForCausalLM, AutoTokenizer

    assert torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    verify_weights(pilot, plan)
    settings = plan["generation"]
    previous = read(pilot / "runtime.json")
    runtime = {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "device": torch.cuda.get_device_name(0),
        "accelerate": accelerate.__version__,
        "transformers": transformers.__version__,
        "peft": peft.__version__,
    }
    assert all(previous[key] == value for key, value in runtime.items()), "Pilot runtime changed"
    checkpoint = pilot / "snapshot" / "base"
    adapter = pilot / "snapshot" / "adapter" / plan["pin"]["adapter"]["subfolder"]
    tokenizer = AutoTokenizer.from_pretrained(checkpoint, local_files_only=True, trust_remote_code=False)
    assert sha256(tokenizer.chat_template.encode()).hexdigest() == previous["template_sha256"]
    memory = {0: "8GiB", "cpu": "32GiB"}
    base = AutoModelForCausalLM.from_pretrained(
        checkpoint, dtype=torch.bfloat16, device_map="auto", max_memory=memory,
        local_files_only=True, trust_remote_code=False, use_safetensors=True,
        attn_implementation=settings["attention_implementation"],
    )
    assert {name: str(device) for name, device in base.hf_device_map.items()} == previous["device_map"]
    model = peft.PeftModel.from_pretrained(
        base, adapter, local_files_only=True, is_trainable=False, autocast_adapter_dtype=False,
        device_map="auto", max_memory=memory,
    ).eval()
    assert model.get_model_status().enabled is True
    assert all(not parameter.requires_grad for parameter in model.parameters())
    assert {name: str(device) for name, device in model.hf_device_map.items()} == previous["peft_runtime_device_map"]
    generation = deepcopy(model.generation_config)
    generation.do_sample = False
    generation.temperature = None
    generation.top_k = None
    generation.top_p = None
    generation.num_beams = 1
    generation.num_return_sequences = 1
    generation.max_new_tokens = settings["max_new_tokens"]
    assert canonical(generation.to_dict()) == canonical(previous["generation_config"]), "Decoding settings changed"
    if isinstance(generation.eos_token_id, int):
        stop_ids = {generation.eos_token_id}
    else:
        stop_ids = set(generation.eos_token_id)

    runtime_file = stage / "runtime.json"
    if runtime_file.exists():
        assert read(runtime_file) == previous
    else:
        write(runtime_file, previous)
    answers = stage / "answers"
    answers.mkdir(exist_ok=True)
    results = []
    for index, key in enumerate(plan["task_selection"]["full_task_keys"]):
        task = plan["tasks"][key]
        inputs = tokenizer.apply_chat_template(
            [{"role": "user", "content": task["prompt"]}],
            tokenize=True, add_generation_prompt=True, return_tensors="pt", return_dict=True,
        )
        tokens = inputs["input_ids"][0].tolist()
        prompt_digest = digest(tokens)
        assert prompts[key]["rendered_prompt_tokens_sha256"] == prompt_digest
        assert prompts[key]["rendered_prompt_token_count"] == len(tokens)
        device = base.get_input_embeddings().weight.device
        inputs = inputs.to(torch.device("cuda:0") if device.type == "meta" else device)
        for arm in settings["arms"]:
            stem = f"{index:03d}-{arm}"
            slot = {
                "task_key": key, "task_sha256": task["sha256"], "arm": arm,
                "prompt_tokens_sha256": prompt_digest, "attempt": 0,
            }
            record = restore_slot(answers, stem, slot)
            if record is None:
                write(answers / f"{stem}.started.json", slot)
                started = perf_counter()
                with torch.inference_mode(), (model.disable_adapter() if arm == "base" else nullcontext()):
                    assert model.get_model_status().enabled is (arm == "adapter")
                    torch.manual_seed(previous["generation_seed"])
                    output = model.generate(
                        **inputs, generation_config=generation, return_dict_in_generate=False,
                    )
                suffix = output[0, len(tokens):].tolist()
                finish_reason = "other"
                if suffix and suffix[-1] in stop_ids:
                    finish_reason = "stop"
                elif len(suffix) == generation.max_new_tokens:
                    finish_reason = "length"
                record = {
                    **slot, "text": tokenizer.decode(suffix, skip_special_tokens=True),
                    "new_token_ids": suffix, "finish_reason": finish_reason,
                    "elapsed_seconds": round(perf_counter() - started, 6),
                }
                partial = answers / f"{stem}.partial.json"
                write(partial, record)
                partial.rename(answers / f"{stem}.result.json")
            result = {
                **slot, "finish_reason": record["finish_reason"],
                "generation_digest": digest(record), "new_token_count": len(record["new_token_ids"]),
            }
            results.append(result)
            print(json.dumps({k: result[k] for k in ("task_key", "arm", "finish_reason", "new_token_count")}),
                  flush=True)
    assert len(results) == registration["new_local_generations"]
    write(stage / "generation-terminal.json", {
        "state": "generated", "plan_sha256": registration["plan_sha256"],
        "native_cohort_digest": registration["native_cohort_digest"],
        "local_model_requests": len(results), "hosted_generation_requests": 0,
        "publication_eligible": False, "results": results,
    })


def main():
    if not __debug__:
        raise SystemExit("Python assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stage", "pilot", "reference"):
        parser.add_argument(name, type=Path)
    parser.add_argument("registration_sha256")
    parser.add_argument("--verify-inputs", action="store_true")
    args = parser.parse_args()
    registration, plan, prompts = validate(args.stage, args.pilot, args.reference, args.registration_sha256)
    if args.verify_inputs:
        print("Verified registration, opening controls, and the 143-task prompt map")
        return
    assert not (args.stage / "generation-terminal.json").exists(), "Generation is already complete"
    generate(args.stage, args.pilot, registration, plan, prompts)


if __name__ == "__main__":
    main()
