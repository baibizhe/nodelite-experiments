"""
Generate ICML 2027 publication-quality vector PDF figures for NodeLite directly from real JSON logs.
Outputs into:
  /Users/xingkunyin/Documents/GitHub/pl/project 01 进行中/[ICML 2027] 网页 Agent RL 系统/ICML 2027 Paper/figures/
"""
from __future__ import annotations
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

PAPER_DIR = Path("/Users/xingkunyin/Documents/GitHub/pl/project 01 进行中/[ICML 2027] 网页 Agent RL 系统/ICML 2027 Paper")
RES_DIR = PAPER_DIR / "exp_results"
FIG_DIR = PAPER_DIR / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans", "Helvetica", "Arial"],
    "font.size": 8.5,
    "axes.titlesize": 9.5,
    "axes.labelsize": 8.5,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 7.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})

C_NAVY = "#1B365D"
C_TEAL = "#0D9488"
C_CORAL = "#E05A47"
C_AMBER = "#D97706"
C_SLATE = "#64748B"
C_BLUE = "#2563EB"
C_LIGHT = "#F1F5F9"


def make_fig1_arch():
    fig, ax = plt.subplots(figsize=(10.5, 3.3))
    ax.set_xlim(0, 10.5)
    ax.set_ylim(0, 3.3)
    ax.axis("off")

    def box(x, y, w, h, title, body="", fc="#FFFFFF", ec=C_NAVY, title_color=C_NAVY, lw=1.2, fontsize=7.6):
        p = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05,rounding_size=0.08",
                                   facecolor=fc, edgecolor=ec, linewidth=lw)
        ax.add_patch(p)
        if body:
            ax.text(x + w/2, y + h - 0.22, title, ha="center", va="top", fontweight="bold", fontsize=fontsize+0.3, color=title_color)
            ax.text(x + w/2, y + h/2 - 0.14, body, ha="center", va="center", fontsize=fontsize-0.4, color="#1E293B", linespacing=1.25)
        else:
            ax.text(x + w/2, y + h/2, title, ha="center", va="center", fontweight="bold", fontsize=fontsize, color=title_color)

    def arrow(x1, y1, x2, y2, color="#334155", ls="-"):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="-|>,head_width=0.18,head_length=0.25", color=color, lw=1.2, ls=ls))

    # Panel 1: Prepared View Capture & P2 Pipeline
    ax.add_patch(patches.FancyBboxPatch((0.1, 0.15), 3.15, 3.0, boxstyle="round,pad=0.04,rounding_size=0.1",
                                        facecolor="#F8FAFC", edgecolor="#CBD5E1", linewidth=1.0))
    ax.text(1.675, 2.98, "(A) Pipelined Native Prep (P2)", ha="center", va="top", fontweight="bold", fontsize=8.8, color=C_NAVY)
    box(0.25, 2.15, 2.85, 0.62, "Task Queue + Profile Key κ(p)", "repo, commit, Node/ABI, PM/ver,\n{root_r, lock_r, cmd_r}", fc="#EFF6FF", ec=C_BLUE, title_color=C_BLUE)
    box(0.25, 1.25, 1.35, 0.68, "FG Builder", "1st profile sync\n(zero barrier)", fc="#FFF7ED", ec=C_AMBER, title_color=C_AMBER)
    box(1.75, 1.25, 1.35, 0.68, "k=2 BG Workers", "Native one-pass\nnpm/yarn/pnpm", fc="#ECFDF5", ec=C_TEAL, title_color=C_TEAL)
    box(0.25, 0.28, 2.85, 0.72, "Immutable Prepared View V(κ)", "roots/*/node_modules (RO)\n+ overlay/ (build artifacts) + manifest", fc="#F0FDFA", ec=C_TEAL, title_color=C_TEAL, lw=1.4)
    arrow(1.0, 2.15, 0.92, 1.94, C_NAVY)
    arrow(2.3, 2.15, 2.42, 1.94, C_NAVY)
    arrow(0.92, 1.25, 1.25, 1.02, C_TEAL)
    arrow(2.42, 1.25, 2.15, 1.02, C_TEAL)

    # Panel 2: CoW OverlayFS Sandbox
    ax.add_patch(patches.FancyBboxPatch((3.5, 0.15), 3.65, 3.0, boxstyle="round,pad=0.04,rounding_size=0.1",
                                        facecolor="#F8FAFC", edgecolor="#CBD5E1", linewidth=1.0))
    ax.text(5.325, 2.98, "(B) CoW OverlayFS Sandbox (O(1) Attach)", ha="center", va="top", fontweight="bold", fontsize=8.8, color=C_NAVY)
    box(3.68, 2.18, 3.28, 0.58, "Shared Read-Only Lower Layer", "Node 18/20/22 + PMs + V(κ) node_modules\n(Zero-copy shared page cache)", fc="#F0FDFA", ec=C_TEAL, title_color=C_TEAL)
    box(3.68, 1.22, 1.54, 0.72, "Rollout #1 (Private)", "XFS reflink repo\nOverlay upperdir (RW)", fc="#FFFFFF", ec=C_NAVY)
    box(5.42, 1.22, 1.54, 0.72, "Rollout #N (Private)", "XFS reflink repo\nOverlay upperdir (RW)", fc="#FFFFFF", ec=C_NAVY)
    box(3.68, 0.28, 3.28, 0.72, "Dual Privilege Isolation Modes", "Privileged: mount -t overlay + unshare --pid\nRootless: bwrap --overlay-src/--overlay (0 root)", fc="#EEF2FF", ec=C_NAVY, title_color=C_NAVY, lw=1.3)
    arrow(3.12, 0.65, 3.66, 2.45, C_TEAL)
    arrow(4.45, 2.18, 4.45, 1.95, C_TEAL)
    arrow(6.19, 2.18, 6.19, 1.95, C_TEAL)
    arrow(4.45, 1.22, 4.75, 1.01, C_NAVY)
    arrow(6.19, 1.22, 5.95, 1.01, C_NAVY)

    # Panel 3: End-to-End RL Integration
    ax.add_patch(patches.FancyBboxPatch((7.4, 0.15), 2.98, 3.0, boxstyle="round,pad=0.04,rounding_size=0.1",
                                        facecolor="#F8FAFC", edgecolor="#CBD5E1", linewidth=1.0))
    ax.text(8.89, 2.98, "(C) Decoupled RL & Eval", ha="center", va="top", fontweight="bold", fontsize=8.8, color=C_NAVY)
    box(7.58, 2.08, 2.62, 0.68, "GPU RL Trainer (A100)", "On-Policy GRPO Policy\nMulti-turn SWE Agent", fc="#FEF2F2", ec=C_CORAL, title_color=C_CORAL, lw=1.3)
    box(7.58, 1.18, 2.62, 0.64, "Unified Execution API", "HTTPS (port 443, ~46ms RTT)\nbatch/create, exec, evaluate", fc="#FFFFFF", ec=C_SLATE, title_color=C_NAVY)
    box(7.58, 0.28, 2.62, 0.68, "Verifiable Test Rewards", "Mocha / Jest JSON Parser\nOfficial Docker Parity Check", fc="#ECFDF5", ec=C_TEAL, title_color=C_TEAL)
    arrow(8.89, 2.08, 8.89, 1.83, C_CORAL)
    arrow(8.89, 1.83, 8.89, 2.08, C_CORAL)
    arrow(8.89, 1.18, 8.89, 0.97, C_TEAL)
    arrow(7.58, 1.50, 6.98, 1.50, C_NAVY)
    arrow(6.98, 1.62, 7.58, 1.62, C_NAVY)

    fig.tight_layout(pad=0.2)
    fig.savefig(FIG_DIR / "fig_arch.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_arch.pdf")


def make_fig2_timeline_and_rl():
    p0_path = RES_DIR / "exp4_p0_events.json"
    p2_path = RES_DIR / "exp4_p2_events.json"
    rl_nl_path = RES_DIR / "exp2_grpo_nodelite.json"
    rl_dk_path = RES_DIR / "exp2_grpo_docker.json"

    has_rl = rl_nl_path.is_file() and rl_dk_path.is_file()
    has_gantt = p0_path.is_file() and p2_path.is_file()
    if not (has_rl or has_gantt):
        print("Skipping fig_timeline.pdf (missing inputs)")
        return

    nrows = (1 if has_rl else 0) + (1 if has_gantt else 0)
    fig, axes = plt.subplots(nrows, 1, figsize=(5.2, 2.6 * nrows))
    if nrows == 1:
        axes = [axes]
    ax_idx = 0

    if has_rl:
        ax = axes[ax_idx]; ax_idx += 1
        d_nl = json.loads(rl_nl_path.read_text())
        d_dk = json.loads(rl_dk_path.read_text())
        s_nl = [x["step"] for x in d_nl["steps_log"]]
        r_nl = [x["mean_reward"] for x in d_nl["steps_log"]]
        s_dk = [x["step"] for x in d_dk["steps_log"]]
        r_dk = [x["mean_reward"] for x in d_dk["steps_log"]]
        # Rolling 3-step smooth + raw dots
        def smooth(arr):
            return [np.mean(arr[max(0, i-2):i+1]) for i in range(len(arr))]
        ax.plot(s_dk, smooth(r_dk), color=C_CORAL, lw=2.0, label=f"Docker (Avg step {d_dk['avg_step_wall_s']:.1f}s)")
        ax.plot(s_nl, smooth(r_nl), color=C_TEAL, lw=2.0, label=f"NodeLite (Avg step {d_nl['avg_step_wall_s']:.1f}s)")
        ax.scatter(s_dk, r_dk, color=C_CORAL, s=14, alpha=0.35)
        ax.scatter(s_nl, r_nl, color=C_TEAL, s=14, alpha=0.35)
        ax.set_title("On-Policy GRPO Training Reward Trajectory (32 Envs / Step)", fontweight="bold")
        ax.set_xlabel("RL Update Step")
        ax.set_ylabel("Mean Verifiable Reward")
        ax.grid(axis="y", ls="--", alpha=0.35)
        ax.legend(frameon=False, loc="lower right")

    if has_gantt:
        ax = axes[ax_idx]
        p0 = json.loads(p0_path.read_text())
        p2 = json.loads(p2_path.read_text())

        def plot_lane(events, y_prep, y_exec, label_prefix):
            starts = {}
            for e in events:
                if e["event"] == "view_prepare_start":
                    starts[("p", e["profile"])] = e["ts_s"]
                elif e["event"] == "view_prepare_end":
                    t0 = starts.pop(("p", e["profile"]), e["ts_s"])
                    dur = max(0.5, e["ts_s"] - t0)
                    col = C_TEAL if e.get("bg") else C_AMBER
                    ax.barh(y_prep, dur, left=t0, height=0.34, color=col, edgecolor="white", lw=0.4, alpha=0.9)
                elif e["event"] == "exec_start":
                    starts[("e", e["idx"])] = e["ts_s"]
                elif e["event"] == "exec_end":
                    t0 = starts.pop(("e", e["idx"]), e["ts_s"])
                    dur = max(0.3, e["ts_s"] - t0)
                    ax.barh(y_exec, dur, left=t0, height=0.34, color=C_NAVY, edgecolor="white", lw=0.3, alpha=0.85)

        plot_lane(p0["events"], 2.35, 1.85, "P0-R")
        plot_lane(p2["events"], 0.85, 0.35, "P2-R")
        ax.axvline(p0["full_s"], color=C_CORAL, ls="--", lw=1.1)
        ax.axvline(p2["full_s"], color=C_TEAL, ls="--", lw=1.1)
        ax.text(p0["full_s"] - 4, 2.62, f"P0-R: {p0['full_s']:.1f}s", ha="right", fontsize=7.5, color=C_CORAL, fontweight="bold")
        ax.text(p2["full_s"] + 4, 1.12, f"P2-R: {p2['full_s']:.1f}s ({p0['full_s']/p2['full_s']:.2f}x)", ha="left", fontsize=7.5, color=C_TEAL, fontweight="bold")
        ax.set_yticks([0.35, 0.85, 1.85, 2.35])
        ax.set_yticklabels(["P2-R Exec", "P2-R Prep\n(k=2 BG)", "P0-R Exec", "P0-R Prep\n(Sync)"])
        ax.set_xlabel("Elapsed Wall-Clock Time (s)")
        ax.set_title("W30 Cold-Start FIFO Timeline: Sync On-Demand vs. P2 Pipelined", fontweight="bold")
        ax.set_ylim(0, 2.9)
        ax.grid(axis="x", ls="--", alpha=0.3)
        leg_patches = [
            patches.Patch(color=C_AMBER, label="Sync Prep"),
            patches.Patch(color=C_TEAL, label="BG Prep (k=2)"),
            patches.Patch(color=C_NAVY, label="FG Test Exec"),
        ]
        ax.legend(handles=leg_patches, frameon=False, ncol=3, loc="upper right", fontsize=7.2)

    fig.tight_layout(pad=0.6)
    fig.savefig(FIG_DIR / "fig_timeline.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_timeline.pdf")


def make_fig3_concurrency_and_breakdown():
    c32_path = RES_DIR / "exp3_concurrency_32c.json"
    c4090_path = RES_DIR / "exp3_rootless_bwrap_concurrency.json"
    if not c32_path.is_file():
        print("Skipping fig_breakdown.pdf (missing exp3_concurrency_32c.json)")
        return
    d32 = json.loads(c32_path.read_text())
    rows = d32["rows"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.2))

    # Left: Scaling curve (Batch Wall-Clock vs N_env)
    for method, col, mk, lbl in [
        ("Docker-Official", C_CORAL, "s", "Official Docker (32c)"),
        ("MiniSandbox-JS-Tarball", C_AMBER, "^", "MiniSandbox-JS Tarball (32c)"),
        ("NodeLite-OverlayFS", C_TEAL, "o", "NodeLite OverlayFS (32c)"),
    ]:
        sub = sorted([r for r in rows if r["method"] == method and r.get("ok", 0) > 0], key=lambda x: x["n_env"])
        if sub:
            ax1.plot([r["n_env"] for r in sub], [r["batch_wall_s"] for r in sub],
                     color=col, marker=mk, lw=2.0, ms=5.5, label=lbl)

    if c4090_path.is_file():
        d4 = json.loads(c4090_path.read_text())
        sub_bw = sorted([r for r in d4["rows"] if r["method"] == "NodeLite-Rootless-bwrap" and r["n_env"] <= 128], key=lambda x: x["n_env"])
        if sub_bw:
            ax1.plot([r["n_env"] for r in sub_bw], [r["batch_wall_s"] for r in sub_bw],
                     color=C_NAVY, marker="D", ls="--", lw=1.6, ms=4.8, label="NodeLite Rootless bwrap (64c)")

    ax1.set_title("Concurrent Batch Wall-Clock vs. Parallelism", fontweight="bold")
    ax1.set_xlabel("Concurrent Sandboxes ($N_{env}$)")
    ax1.set_ylabel("Batch Wall-Clock Time (s)")
    ax1.set_xticks([16, 32, 64, 128])
    ax1.grid(axis="y", ls="--", alpha=0.35)
    ax1.legend(frameon=False, loc="upper left", fontsize=7.4)

    # Right: Stacked Latency Breakdown at N=64
    r_ov = next((r for r in rows if r["method"] == "NodeLite-OverlayFS" and r["n_env"] == 64), None)
    r_tb = next((r for r in rows if r["method"] == "MiniSandbox-JS-Tarball" and r["n_env"] == 64), None)
    r_dk = next((r for r in rows if r["method"] == "Docker-Official" and r["n_env"] == 64), None)
    if r_ov and r_tb and r_dk:
        labels = ["NodeLite\n(OverlayFS)", "Official\nDocker", "MiniSandbox-JS\n(Tarball)"]
        y = np.arange(len(labels))
        # Components: Repo/Overlay, nm_mount/unpack, Init/Daemon, Cleanup
        c_repo = np.array([r_ov["avg_repo_s"] + r_ov["avg_overlay_s"], 0.0, r_tb["avg_repo_s"] + r_tb["avg_overlay_s"]])
        c_nm   = np.array([r_ov["avg_nm_s"], 0.0, r_tb["avg_nm_s"]])
        c_init = np.array([r_ov["avg_init_s"], r_dk["avg_prep_s"], r_tb["avg_init_s"]])
        c_cln  = np.array([r_ov["avg_clean_s"], r_dk["avg_clean_s"], r_tb["avg_clean_s"]])

        ax2.barh(y, c_repo, height=0.48, color=C_BLUE, label="Repo Reflink / Overlay")
        ax2.barh(y, c_nm, left=c_repo, height=0.48, color=C_AMBER, label="node_modules Unpack/Mount")
        ax2.barh(y, c_init, left=c_repo+c_nm, height=0.48, color=C_CORAL, label="Container / NS Init")
        ax2.barh(y, c_cln, left=c_repo+c_nm+c_init, height=0.48, color=C_SLATE, label="Cleanup / Teardown")
        totals = c_repo + c_nm + c_init + c_cln
        for yi, tot in zip(y, totals):
            ax2.text(tot + max(totals)*0.015, yi, f"{tot:.2f}s", va="center", fontsize=8, fontweight="bold", color=C_NAVY)
        ax2.set_yticks(y)
        ax2.set_yticklabels(labels)
        ax2.set_xlabel("Mean Per-Sandbox Non-Test Overhead (s) at $N_{env}=64$")
        ax2.set_title("Per-Rollout Overhead Breakdown ($N_{env}=64$)", fontweight="bold")
        ax2.set_xlim(0, max(totals) * 1.22)
        ax2.grid(axis="x", ls="--", alpha=0.35)
        ax2.legend(frameon=False, loc="lower right", fontsize=7.2)

    fig.tight_layout(pad=0.8)
    fig.savefig(FIG_DIR / "fig_breakdown.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_breakdown.pdf")


def make_fig4_case_study():
    p = RES_DIR / "exp5_eval_fidelity.json"
    if not p.is_file():
        print("Skipping fig_case_study.pdf (missing exp5_eval_fidelity.json)")
        return
    d = json.loads(p.read_text())
    tr = d.get("transcripts", [])[:3]
    if not tr:
        return
    fig, axes = plt.subplots(len(tr), 2, figsize=(10.2, 2.15 * len(tr)))
    if len(tr) == 1:
        axes = [axes]
    for i, item in enumerate(tr):
        for j, (side, title_col, key) in enumerate([("Official Docker", C_CORAL, "docker_raw"), ("NodeLite OverlayFS", C_TEAL, "nodelite_raw")]):
            ax = axes[i][j]
            ax.set_facecolor("#0F172A")
            for sp in ax.spines.values():
                sp.set_visible(True)
                sp.set_color(title_col)
                sp.set_linewidth(1.1)
            ax.set_xticks([]); ax.set_yticks([])
            meta = item["docker"] if j == 0 else item["nodelite"]
            ax.set_title(
                f"{side} — {item['repo']} ({item['mode']}, rc={meta.get('rc')}, pass={meta.get('passes')}, fail={len(meta.get('fails',[]))}, {meta.get('wall_s')}s)",
                fontsize=7.8, fontweight="bold", color=title_col, loc="left", pad=3
            )
            txt = (item.get(key) or "").replace("\r", "")
            lines = [ln[:88] for ln in txt.splitlines() if ln.strip()][:9]
            ax.text(0.02, 0.94, "\n".join(lines), transform=ax.transAxes,
                    va="top", ha="left", family="monospace", fontsize=6.2, color="#E2E8F0", linespacing=1.22)
    fig.tight_layout(pad=0.6)
    fig.savefig(FIG_DIR / "fig_case_study.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_case_study.pdf")


if __name__ == "__main__":
    make_fig1_arch()
    make_fig2_timeline_and_rl()
    make_fig3_concurrency_and_breakdown()
    make_fig4_case_study()
