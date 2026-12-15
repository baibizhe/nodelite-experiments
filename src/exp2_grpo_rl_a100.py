"""
Exp 2 (Tables 2 & 3 + Fig. RL Reward Curve):
Real End-to-End On-Policy GRPO RL Training on cluster-a100 (A100-80GB, bf16 + LoRA),
interacting with live remote JS/TS sandboxes on 119.8.164.136:443 under IDENTICAL seeds & hyperparameters
for BOTH:
  - backend="nodelite" (Kernel OverlayFS CoW + XFS reflink + unshare --pid)
  - backend="docker"   (Official swebench/swesmith.x86_64.* containers)

Each RL step runs B=4 tasks x G=8 rollouts = 32 CONCURRENT live sandboxes:
  1. POST /batch/create  (real sandbox startup + bug patch apply) -> Env Prepare Time
  2. Multi-turn Agent Loop (max 2 turns):
       - Turn 0: Live test execution & source inspection inside sandbox -> Env Step Time
       - Agent generates <bash>...</bash> or <edit file="..."><<<SEARCH\n...\n===\n...\n>>>REPLACE</edit> -> Agent Time
       - Live edit & test verification inside sandbox -> Env Step Time
  3. POST /batch/evaluate (official Mocha/Jest test suite) -> Reward Time & verifiable reward
  4. POST /batch/close    (clean teardown)
  5. Real On-Policy GRPO Clipped Surrogate + KL Policy Gradient Update on A100!

After training, evaluates Base, Docker-RL, and NodeLite-RL checkpoints strictly inside
the OFFICIAL DOCKER EVALUATOR on the held-out JS/TS test split (zero leakage),
and saves all generated patches for Exp. 5 real-LLM-patch fidelity cross-check!
"""
from __future__ import annotations
import argparse, copy, json, math, os, random, re, time
from pathlib import Path
import requests
import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig, get_peft_model

SERVER = os.environ.get("NL_SERVER", "http://127.0.0.1:443")
TOKEN = os.environ.get("NL_AUTH_TOKEN", "CHANGE_ME")
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

SYS_PROMPT = (
    "You are an expert JavaScript/TypeScript software engineer fixing a real bug in a live repository sandbox.\n"
    "You are given the issue description, the failing test output from the sandbox, and the relevant source file.\n"
    "Respond concisely with a brief diagnosis followed by ONE exact search-and-replace edit block in this format:\n"
    "<edit file=\"RELATIVE_FILE_PATH\">\n"
    "<<<SEARCH\n"
    "exact lines from the source file\n"
    "===\n"
    "fixed replacement lines\n"
    ">>>REPLACE\n"
    "</edit>\n"
    "If you want to run a shell command first to inspect code before editing, emit <bash>command</bash>.\n"
    "Ensure the SEARCH block matches the source file verbatim."
)

EDIT_RE = re.compile(
    r'<edit\s+file=["\']([^"\']+)["\']\s*>\s*<<<SEARCH\n(.*?)\n===\n(.*?)\n>>>REPLACE\s*</edit>',
    re.DOTALL,
)
BASH_RE = re.compile(r"<bash>(.*?)</bash>", re.DOTALL)

def post_json(path: str, payload, timeout: int = 300):
    r = requests.post(f"{SERVER}{path}", headers=HEADERS, json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()

def make_node_edit_cmd(file_path: str, search: str, replace: str) -> str:
    payload = json.dumps({"f": file_path, "s": search, "r": replace})
    # Escape single quotes safely for sh -c
    b64 = __import__("base64").b64encode(payload.encode()).decode()
    return (
        f"node -e \"const fs=require('fs');"
        f"const d=JSON.parse(Buffer.from('{b64}','base64').toString('utf8'));"
        f"if(!fs.existsSync(d.f)){{console.error('NO_FILE');process.exit(2);}}"
        f"let t=fs.readFileSync(d.f,'utf8');"
        f"if(!t.includes(d.s)){{console.error('NO_MATCH');process.exit(3);}}"
        f"fs.writeFileSync(d.f,t.replace(d.s,d.r),'utf8');"
        f"console.log('EDIT_OK');\""
    )

def truncate_file_around_bug(content: str, max_chars: int = 5500) -> str:
    if len(content) <= max_chars:
        return content
    return content[:max_chars] + "\n... [truncated]"

def build_turn0_prompt(tokenizer, task: dict, fail_snippet: str, file_snippets: dict[str, str]) -> str:
    parts = [
        f"Repository: {task['repo']}",
        f"Issue Description:\n{task['problem_statement'][:1500]}",
        f"Failing Test Files: {', '.join(task['test_files'])}",
        f"Failing Tests: {', '.join(task['FAIL_TO_PASS'][:5])}",
        f"Live Test Output Snippet:\n{fail_snippet[:1000]}",
    ]
    for fp, code in file_snippets.items():
        parts.append(f"--- File: {fp} ---\n{truncate_file_around_bug(code, 4500)}")
    user_msg = "\n\n".join(parts)
    msgs = [
        {"role": "system", "content": SYS_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    return tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)

def append_turn_prompt(tokenizer, prev_prompt: str, assistant_reply: str, obs_text: str) -> str:
    # Qwen2.5 chat template continuation
    return (
        f"{prev_prompt}{assistant_reply}<|im_end|>\n"
        f"<|im_start|>user\nSandbox observation:\n{obs_text[:1500]}\n"
        f"Now provide the corrected <edit file=\"...\"> block to fix the bug.<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )

@torch.no_grad()
def generate_batch(model, tokenizer, prompts: list[str], max_new_tokens: int, temperature: float, do_sample: bool, chunk_size: int = 16) -> tuple[list[str], list[list[int]], list[list[int]]]:
    model.eval()
    texts, prompt_ids_list, gen_ids_list = [], [], []
    tokenizer.padding_side = "left"
    for i in range(0, len(prompts), chunk_size):
        chunk = prompts[i:i + chunk_size]
        enc = tokenizer(chunk, return_tensors="pt", padding=True, truncation=True, max_length=3200).to(model.device)
        in_len = enc["input_ids"].shape[1]
        gen_kwargs = {
            "max_new_tokens": max_new_tokens,
            "pad_token_id": tokenizer.pad_token_id,
            "eos_token_id": tokenizer.eos_token_id,
            "do_sample": do_sample,
        }
        if do_sample:
            gen_kwargs["temperature"] = temperature
            gen_kwargs["top_p"] = 0.95
        out = model.generate(**enc, **gen_kwargs)
        for j in range(len(chunk)):
            # Strip left padding from prompt
            attn = enc["attention_mask"][j]
            p_ids = enc["input_ids"][j][attn == 1].tolist()
            g_ids = out[j, in_len:].tolist()
            # Trim after eos
            if tokenizer.eos_token_id in g_ids:
                g_ids = g_ids[:g_ids.index(tokenizer.eos_token_id) + 1]
            texts.append(tokenizer.decode(g_ids, skip_special_tokens=True))
            prompt_ids_list.append(p_ids)
            gen_ids_list.append(g_ids)
    return texts, prompt_ids_list, gen_ids_list

def seq_logprobs(model, prompt_ids: list[int], gen_ids: list[int], device) -> torch.Tensor:
    if not gen_ids:
        return torch.zeros(1, device=device)
    full = torch.tensor([prompt_ids + gen_ids], dtype=torch.long, device=device)
    out = model(input_ids=full)
    logits = out.logits[0, len(prompt_ids) - 1 : len(prompt_ids) + len(gen_ids) - 1, :]
    logp = F.log_softmax(logits.float(), dim=-1)
    tgt = torch.tensor(gen_ids, dtype=torch.long, device=device)
    return logp.gather(-1, tgt.unsqueeze(-1)).squeeze(-1)

def run_rollout_batch(
    model, tokenizer, tasks: list[dict], backend: str, group_size: int,
    max_turns: int, max_new_tokens: int, temperature: float, do_sample: bool,
    step_tag: str,
) -> dict:
    # Build N = len(tasks) * group_size concurrent sandbox requests
    flat_tasks = []
    create_reqs = []
    for ti, t in enumerate(tasks):
        for g in range(group_size):
            flat_tasks.append((ti, g, t))
            create_reqs.append({
                "backend": backend,
                "profile_id": t["profile_id"],
                "bug_patch": t["patch"],
                "session_tag": f"{step_tag}_t{ti}_g{g}",
            })
    n_tot = len(flat_tasks)

    # 1. Create N sandboxes concurrently
    t_prep0 = time.perf_counter()
    cres = post_json("/batch/create", create_reqs, timeout=360)
    prep_wall_s = time.perf_counter() - t_prep0
    sessions = [r.get("session_id") for r in cres["results"]]
    prep_times = [r.get("env_prepare_s", 0.0) for r in cres["results"]]

    rollout_start_t = time.perf_counter()
    env_step_s_total = 0.0
    agent_s_total = 0.0
    timeouts = 0
    trajs = [{"turns": [], "edited": False, "edit_ok": False, "patch_diff": ""} for _ in range(n_tot)]

    try:
        # 2. Initial sandbox read: fetch source file(s) & live failing test snippet ONCE per task (via first rollout of each task)
        init_reqs = []
        init_map = []
        for idx, (ti, g, t) in enumerate(flat_tasks):
            sid = sessions[idx]
            if not sid:
                continue
            if g == 0:
                pf = t["patch_files"][0]
                cmd = f"cat '{pf}'"
                init_reqs.append({"session_id": sid, "cmd": cmd, "timeout": 30})
                init_map.append((ti, "file", pf))
                # Also run quick targeted test snippet in live sandbox
                tf0 = t["test_files"][0]
                if t["repo"] in ("dayjs", "pdfkit", "emotion", "redux-saga"):
                    tcmd = f"./node_modules/.bin/jest '{tf0}' --ci --runInBand --no-color 2>&1 | head -n 45"
                else:
                    tcmd = f"./node_modules/.bin/mocha '{tf0}' --timeout 20000 --exit --no-color 2>&1 | head -n 45"
                init_reqs.append({"session_id": sid, "cmd": tcmd, "timeout": 45})
                init_map.append((ti, "test", tf0))

        t_s0 = time.perf_counter()
        ires = post_json("/batch/exec", init_reqs, timeout=180)["results"] if init_reqs else []
        env_step_s_total += time.perf_counter() - t_s0

        task_files_content: dict[int, dict[str, str]] = {ti: {} for ti in range(len(tasks))}
        task_fail_snip: dict[int, str] = {ti: "" for ti in range(len(tasks))}
        for (ti, kind, key), res in zip(init_map, ires):
            if res.get("timed_out"):
                timeouts += 1
            if kind == "file":
                task_files_content[ti][key] = res.get("stdout", "")
            else:
                task_fail_snip[ti] = (res.get("stdout", "") + "\n" + res.get("stderr", "")).strip()

        prompts = [
            build_turn0_prompt(tokenizer, t, task_fail_snip[ti], task_files_content[ti])
            for ti, g, t in flat_tasks
        ]
        active = [sessions[i] is not None for i in range(n_tot)]

        # 3. Multi-turn Agent <-> Live Sandbox Loop
        for turn in range(max_turns):
            act_idxs = [i for i in range(n_tot) if active[i]]
            if not act_idxs:
                break
            act_prompts = [prompts[i] for i in act_idxs]
            t_a0 = time.perf_counter()
            texts, p_ids_list, g_ids_list = generate_batch(
                model, tokenizer, act_prompts,
                max_new_tokens=max_new_tokens, temperature=temperature, do_sample=do_sample,
            )
            agent_s_total += time.perf_counter() - t_a0

            exec_reqs = []
            exec_meta = []
            for k, idx in enumerate(act_idxs):
                txt = texts[k]
                trajs[idx]["turns"].append({"prompt_ids": p_ids_list[k], "gen_ids": g_ids_list[k], "text": txt})
                m_edit = EDIT_RE.search(txt)
                m_bash = BASH_RE.search(txt)
                if m_edit:
                    fp, srch, repl = m_edit.group(1).strip(), m_edit.group(2), m_edit.group(3)
                    trajs[idx]["edited"] = True
                    cmd = make_node_edit_cmd(fp, srch, repl)
                    exec_reqs.append({"session_id": sessions[idx], "cmd": cmd, "timeout": 30})
                    exec_meta.append((idx, "edit", txt))
                elif m_bash and turn < max_turns - 1:
                    bcmd = m_bash.group(1).strip()[:500]
                    exec_reqs.append({"session_id": sessions[idx], "cmd": bcmd, "timeout": 30})
                    exec_meta.append((idx, "bash", txt))
                else:
                    # No valid edit/bash -> if another turn remains, prompt retry
                    if turn < max_turns - 1:
                        prompts[idx] = append_turn_prompt(
                            tokenizer, prompts[idx], txt,
                            "No valid <edit file=\"...\"> block found. Emit a valid SEARCH/REPLACE edit matching the file exactly.",
                        )
                    else:
                        active[idx] = False

            if exec_reqs:
                t_s0 = time.perf_counter()
                eres = post_json("/batch/exec", exec_reqs, timeout=180)["results"]
                env_step_s_total += time.perf_counter() - t_s0
                # For successful edits on non-final turns, verify with quick test or mark done
                verify_reqs = []
                verify_meta = []
                for (idx, kind, txt), res in zip(exec_meta, eres):
                    if res.get("timed_out"):
                        timeouts += 1
                    if kind == "edit":
                        if res.get("rc") == 0 and "EDIT_OK" in res.get("stdout", ""):
                            trajs[idx]["edit_ok"] = True
                            # Quick smoke check if another turn exists; else done!
                            if turn < max_turns - 1:
                                t = flat_tasks[idx][2]
                                tf0 = t["test_files"][0]
                                if t["repo"] in ("dayjs", "pdfkit", "emotion", "redux-saga"):
                                    vcmd = f"./node_modules/.bin/jest '{tf0}' --ci --runInBand --no-color 2>&1 | tail -n 30"
                                else:
                                    vcmd = f"./node_modules/.bin/mocha '{tf0}' --timeout 20000 --exit --no-color 2>&1 | tail -n 30"
                                verify_reqs.append({"session_id": sessions[idx], "cmd": vcmd, "timeout": 45})
                                verify_meta.append((idx, txt))
                            else:
                                active[idx] = False
                        else:
                            err = (res.get("stderr", "") + " " + res.get("stdout", "")).strip()
                            if turn < max_turns - 1:
                                prompts[idx] = append_turn_prompt(
                                    tokenizer, prompts[idx], txt,
                                    f"Edit failed ({err[:200]}). Ensure the SEARCH text matches the file verbatim.",
                                )
                            else:
                                active[idx] = False
                    else:
                        obs = (res.get("stdout", "") + "\n" + res.get("stderr", "")).strip()
                        prompts[idx] = append_turn_prompt(tokenizer, prompts[idx], txt, obs)

                if verify_reqs:
                    t_s0 = time.perf_counter()
                    vres = post_json("/batch/exec", verify_reqs, timeout=180)["results"]
                    env_step_s_total += time.perf_counter() - t_s0
                    for (idx, txt), vr in zip(verify_meta, vres):
                        if vr.get("timed_out"):
                            timeouts += 1
                        if vr.get("rc") == 0:
                            active[idx] = False  # Already passes! Stop early!
                        else:
                            obs = (vr.get("stdout", "") + "\n" + vr.get("stderr", "")).strip()
                            # Revert failed attempt before Turn 2 retry so SEARCH still matches clean buggy file
                            post_json("/session/exec", {"session_id": sessions[idx], "cmd": "git checkout -- .", "timeout": 20}, timeout=40)
                            trajs[idx]["edit_ok"] = False
                            prompts[idx] = append_turn_prompt(
                                tokenizer, prompts[idx], txt,
                                f"Your edit applied, but the test still failed:\n{obs[:1000]}\nThe repo was reverted to the buggy state. Try a corrected edit.",
                            )

        # Grab git diff for edited rollouts (for logging / Exp 5 cross-check)
        diff_reqs = [{"session_id": sessions[i], "cmd": "git diff", "timeout": 20} for i in range(n_tot) if sessions[i] and trajs[i]["edit_ok"]]
        diff_idxs = [i for i in range(n_tot) if sessions[i] and trajs[i]["edit_ok"]]
        if diff_reqs:
            dres = post_json("/batch/exec", diff_reqs, timeout=120)["results"]
            for i, dr in zip(diff_idxs, dres):
                trajs[i]["patch_diff"] = dr.get("stdout", "")

        # 4. Official Verifiable Reward Evaluation in Sandbox
        eval_reqs = [
            {
                "session_id": sessions[i] or "missing",
                "test_files": flat_tasks[i][2]["test_files"],
                "f2p_tests": flat_tasks[i][2]["FAIL_TO_PASS"],
                "timeout": 90,
            }
            for i in range(n_tot)
        ]
        t_r0 = time.perf_counter()
        evres = post_json("/batch/evaluate", eval_reqs, timeout=360)
        reward_wall_s = time.perf_counter() - t_r0
        rewards = []
        resolved_flags = []
        for i, er in enumerate(evres["results"]):
            if er.get("timed_out"):
                timeouts += 1
            res_ok = bool(er.get("resolved", False))
            resolved_flags.append(res_ok)
            if res_ok:
                r = 1.0
            elif trajs[i]["edit_ok"]:
                r = 0.15  # Valid applied edit partial credit for GRPO signal
            else:
                r = 0.0
            rewards.append(r)
    finally:
        # 5. Clean teardown of all N sandboxes
        close_reqs = [{"session_id": sid} for sid in sessions if sid]
        if close_reqs:
            try:
                post_json("/batch/close", close_reqs, timeout=180)
            except Exception:
                pass

    total_rollout_wall_s = time.perf_counter() - rollout_start_t
    return {
        "n_rollouts": n_tot,
        "prep_wall_s": round(prep_wall_s, 3),
        "avg_prep_s": round(sum(prep_times) / max(1, len(prep_times)), 3),
        "agent_s": round(agent_s_total, 3),
        "env_step_s": round(env_step_s_total, 3),
        "reward_wall_s": round(reward_wall_s, 3),
        "rollout_wall_s": round(prep_wall_s + total_rollout_wall_s, 3),
        "timeouts": timeouts,
        "rewards": rewards,
        "resolved": resolved_flags,
        "trajs": trajs,
        "flat_tasks": [(ti, g, t["instance_id"], t["repo"]) for ti, g, t in flat_tasks],
    }

def grpo_update(model, optimizer, batch: dict, group_size: int, clip_eps: float = 0.2, kl_beta: float = 0.02) -> dict:
    """Real On-Policy GRPO Policy Gradient Step with LoRA (reference logprobs via disable_adapter!)."""
    rewards = batch["rewards"]
    trajs = batch["trajs"]
    n_tot = len(rewards)
    n_groups = n_tot // group_size
    advantages = []
    for g_idx in range(n_groups):
        grp = rewards[g_idx * group_size : (g_idx + 1) * group_size]
        mu = sum(grp) / len(grp)
        var = sum((x - mu) ** 2 for x in grp) / len(grp)
        std = math.sqrt(var)
        for x in grp:
            advantages.append((x - mu) / (std + 1e-4) if std > 1e-6 else 0.0)

    # Precompute old_logprobs & ref_logprobs (with adapter disabled = exact frozen base reference!)
    model.eval()
    turn_items = []
    with torch.no_grad():
        for i, adv in enumerate(advantages):
            if abs(adv) < 1e-6:
                continue
            for t in trajs[i]["turns"]:
                if not t["gen_ids"]:
                    continue
                old_lp = seq_logprobs(model, t["prompt_ids"], t["gen_ids"], model.device).detach()
                with model.disable_adapter():
                    ref_lp = seq_logprobs(model, t["prompt_ids"], t["gen_ids"], model.device).detach()
                turn_items.append((t["prompt_ids"], t["gen_ids"], adv, old_lp, ref_lp))

    if not turn_items:
        return {"loss": 0.0, "kl": 0.0, "n_updated_turns": 0}

    model.train()
    optimizer.zero_grad()
    total_loss = 0.0
    total_kl = 0.0
    scale = 1.0 / len(turn_items)
    for p_ids, g_ids, adv, old_lp, ref_lp in turn_items:
        new_lp = seq_logprobs(model, p_ids, g_ids, model.device)
        ratio = torch.exp(torch.clamp(new_lp - old_lp, -10.0, 10.0))
        adv_t = torch.tensor(adv, dtype=torch.float32, device=model.device)
        surr1 = ratio * adv_t
        surr2 = torch.clamp(ratio, 1.0 - clip_eps, 1.0 + clip_eps) * adv_t
        # Schulman unbiased KL estimator: exp(ref - new) - (ref - new) - 1
        diff = torch.clamp(ref_lp - new_lp, -10.0, 10.0)
        kl = (torch.exp(diff) - diff - 1.0).mean()
        loss = (-torch.min(surr1, surr2).mean() + kl_beta * kl) * scale
        loss.backward()
        total_loss += loss.item()
        total_kl += kl.item() * scale

    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    optimizer.step()
    optimizer.zero_grad()
    return {"loss": round(total_loss, 5), "kl": round(total_kl, 5), "n_updated_turns": len(turn_items)}

def eval_on_official_docker(model, tokenizer, eval_tasks: list[dict], max_turns: int, max_new_tokens: int, tag: str) -> dict:
    """Evaluate checkpoint strictly inside Official Docker Evaluator (greedy Pass@1 + sampled Pass@4, chunked to <=32 containers)."""
    # Pass@1 greedy
    b1 = run_rollout_batch(
        model, tokenizer, eval_tasks, backend="docker", group_size=1,
        max_turns=max_turns, max_new_tokens=max_new_tokens, temperature=0.0, do_sample=False,
        step_tag=f"eval1_{tag}",
    )
    pass1_hits = sum(1 for x in b1["resolved"] if x)
    pass1 = pass1_hits / max(1, len(eval_tasks))
    # Pass@4 sampled (temp=0.6) in chunks of 8 tasks (=32 containers at a time)
    pass4_hits = 0
    patches_out = []
    wall_p4 = 0.0
    for start in range(0, len(eval_tasks), 8):
        sub = eval_tasks[start : start + 8]
        b4 = run_rollout_batch(
            model, tokenizer, sub, backend="docker", group_size=4,
            max_turns=max_turns, max_new_tokens=max_new_tokens, temperature=0.6, do_sample=True,
            step_tag=f"eval4_{tag}_c{start}",
        )
        wall_p4 += b4["rollout_wall_s"]
        for ti, t in enumerate(sub):
            grp_res = b4["resolved"][ti * 4 : (ti + 1) * 4]
            if any(grp_res):
                pass4_hits += 1
            for g in range(4):
                idx = ti * 4 + g
                if b4["trajs"][idx]["patch_diff"].strip():
                    patches_out.append({
                        "instance_id": t["instance_id"],
                        "repo": t["repo"],
                        "test_files": t["test_files"],
                        "FAIL_TO_PASS": t["FAIL_TO_PASS"],
                        "bug_patch": t["patch"],
                        "llm_patch": b4["trajs"][idx]["patch_diff"],
                        "docker_resolved": b4["resolved"][idx],
                    })
    pass4 = pass4_hits / max(1, len(eval_tasks))
    return {
        "tag": tag,
        "n_eval": len(eval_tasks),
        "pass_at_1_pct": round(100.0 * pass1, 2),
        "pass_at_1_hits": pass1_hits,
        "pass_at_4_pct": round(100.0 * pass4, 2),
        "pass_at_4_hits": pass4_hits,
        "eval_docker_wall_s": round(b1["rollout_wall_s"] + wall_p4, 2),
        "llm_patches": patches_out,
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-Coder-3B-Instruct")
    ap.add_argument("--backend", choices=["nodelite", "docker"], required=True)
    ap.add_argument("--tasks-json", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--steps", type=int, default=16)
    ap.add_argument("--prompts-per-step", type=int, default=4)
    ap.add_argument("--group-size", type=int, default=8)
    ap.add_argument("--max-turns", type=int, default=2)
    ap.add_argument("--max-new-tokens", type=int, default=512)
    ap.add_argument("--lr", type=float, default=1.5e-5)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--skip-base-eval", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)

    split = json.loads(Path(args.tasks_json).read_text())
    train_tasks = split["train_tasks"]
    eval_tasks = split["eval_tasks"]
    print(f"=== Exp 2 GRPO RL [{args.backend}] model={args.model} steps={args.steps} B={args.prompts_per_step}xG={args.group_size} (N={args.prompts_per_step*args.group_size}) train={len(train_tasks)} eval={len(eval_tasks)} ===", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    base_model = AutoModelForCausalLM.from_pretrained(
        args.model, dtype=torch.bfloat16, device_map="cuda", attn_implementation="sdpa", trust_remote_code=True,
    )
    lora_cfg = LoraConfig(
        r=32, lora_alpha=64, lora_dropout=0.0,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(base_model, lora_cfg)
    model.enable_input_require_grads()
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)

    base_eval = None
    if not args.skip_base_eval:
        print("Evaluating Base model on Official Docker Evaluator...", flush=True)
        base_eval = eval_on_official_docker(model, tokenizer, eval_tasks, args.max_turns, args.max_new_tokens, f"base_{args.backend}")
        print(f"BASE EVAL (Docker): Pass@1={base_eval['pass_at_1_pct']}% ({base_eval['pass_at_1_hits']}/{base_eval['n_eval']}) | Pass@4={base_eval['pass_at_4_pct']}% ({base_eval['pass_at_4_hits']}/{base_eval['n_eval']})", flush=True)

    # Deterministic step task schedule (identical across Docker & NodeLite!)
    rng = random.Random(args.seed)
    step_logs = []
    t_train0 = time.perf_counter()
    for step in range(1, args.steps + 1):
        batch_tasks = [train_tasks[(step * args.prompts_per_step + j) % len(train_tasks)] for j in range(args.prompts_per_step)]
        t_step0 = time.perf_counter()
        b = run_rollout_batch(
            model, tokenizer, batch_tasks, backend=args.backend, group_size=args.group_size,
            max_turns=args.max_turns, max_new_tokens=args.max_new_tokens, temperature=0.85, do_sample=True,
            step_tag=f"{args.backend}_s{step}",
        )
        t_upd0 = time.perf_counter()
        upd = grpo_update(model, optimizer, b, group_size=args.group_size)
        upd_s = round(time.perf_counter() - t_upd0, 3)
        step_wall_s = round(time.perf_counter() - t_step0, 3)

        mean_r = round(sum(b["rewards"]) / len(b["rewards"]), 4)
        res_rate = round(100.0 * sum(1 for x in b["resolved"] if x) / len(b["resolved"]), 2)
        rec = {
            "step": step,
            "mean_reward": mean_r,
            "resolve_rate_pct": res_rate,
            "resolved_count": sum(1 for x in b["resolved"] if x),
            "n_rollouts": b["n_rollouts"],
            "prep_wall_s": b["prep_wall_s"],
            "avg_prep_s": b["avg_prep_s"],
            "agent_s": b["agent_s"],
            "env_step_s": b["env_step_s"],
            "reward_wall_s": b["reward_wall_s"],
            "rollout_wall_s": b["rollout_wall_s"],
            "update_s": upd_s,
            "step_wall_s": step_wall_s,
            "timeouts": b["timeouts"],
            "loss": upd["loss"],
            "kl": upd["kl"],
            "n_updated_turns": upd["n_updated_turns"],
        }
        step_logs.append(rec)
        print(
            f"[{args.backend:8s} step {step:02d}/{args.steps}] R={mean_r:.3f} res={res_rate:5.1f}% "
            f"prep={b['prep_wall_s']:5.2f}s agent={b['agent_s']:5.2f}s env={b['env_step_s']:5.2f}s "
            f"rew={b['reward_wall_s']:5.2f}s upd={upd_s:4.1f}s total={step_wall_s:5.1f}s to={b['timeouts']}",
            flush=True,
        )
        # Incremental save
        (out_dir / f"progress_{args.backend}.json").write_text(json.dumps({"steps": step_logs}, indent=2))

    train_wall_s = round(time.perf_counter() - t_train0, 2)
    print(f"Evaluating Trained [{args.backend}] model on Official Docker Evaluator...", flush=True)
    final_eval = eval_on_official_docker(model, tokenizer, eval_tasks, args.max_turns, args.max_new_tokens, f"rl_{args.backend}")
    print(f"FINAL EVAL [{args.backend}] (Docker): Pass@1={final_eval['pass_at_1_pct']}% ({final_eval['pass_at_1_hits']}/{final_eval['n_eval']}) | Pass@4={final_eval['pass_at_4_pct']}% ({final_eval['pass_at_4_hits']}/{final_eval['n_eval']})", flush=True)

    # Aggregate Table 2 summary
    def mean_k(k): return round(sum(s[k] for s in step_logs) / len(step_logs), 3)
    summary = {
        "model": args.model,
        "backend": args.backend,
        "steps": args.steps,
        "concurrent_rollouts_per_step": args.prompts_per_step * args.group_size,
        "total_trajectories": args.steps * args.prompts_per_step * args.group_size,
        "train_wall_s": train_wall_s,
        "mean_reward_all": mean_k("mean_reward"),
        "mean_reward_first4": round(sum(s["mean_reward"] for s in step_logs[:4]) / min(4, len(step_logs)), 4),
        "mean_reward_last4": round(sum(s["mean_reward"] for s in step_logs[-4:]) / min(4, len(step_logs)), 4),
        "avg_prep_wall_s": mean_k("prep_wall_s"),
        "avg_rollout_wall_s": mean_k("rollout_wall_s"),
        "avg_agent_s": mean_k("agent_s"),
        "avg_env_step_s": mean_k("env_step_s"),
        "avg_reward_wall_s": mean_k("reward_wall_s"),
        "avg_update_s": mean_k("update_s"),
        "avg_step_wall_s": mean_k("step_wall_s"),
        "total_timeouts": sum(s["timeouts"] for s in step_logs),
        "base_eval_docker": {k: v for k, v in base_eval.items() if k != "llm_patches"} if base_eval else None,
        "final_eval_docker": {k: v for k, v in final_eval.items() if k != "llm_patches"},
        "steps_log": step_logs,
    }
    (out_dir / f"exp2_grpo_{args.backend}.json").write_text(json.dumps(summary, indent=2))
    # Save generated patches separately for Exp 5 real-LLM-patch fidelity!
    all_patches = (base_eval["llm_patches"] if base_eval else []) + final_eval["llm_patches"]
    (out_dir / f"llm_patches_{args.backend}.json").write_text(json.dumps(all_patches, indent=2))
    print(f"=== EXP2_GRPO_{args.backend.upper()}_DONE ===", flush=True)

if __name__ == "__main__":
    main()
