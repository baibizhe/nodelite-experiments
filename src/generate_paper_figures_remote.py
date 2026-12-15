"""
Generate ICML 2027 publication-quality vector PDF figures for NodeLite directly from real JSON logs
on 119.8.164.136 (/data/nodelite/results -> /data/nodelite/figures).
"""
from __future__ import annotations
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

RES_DIR = Path("/data/nodelite/results")
FIG_DIR = Path("/data/nodelite/figures")
FIG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans", "Helvetica", "Arial"],
    "font.size": 8.5,
    "axes.titlesize": 9.2,
    "axes.labelsize": 8.3,
    "xtick.labelsize": 7.8,
    "ytick.labelsize": 7.8,
    "legend.fontsize": 7.4,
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


def make_fig1_arch():
    fig, ax = plt.subplots(figsize=(10.5, 3.2))
    ax.set_xlim(0, 10.5)
    ax.set_ylim(0, 3.2)
    ax.axis("off")

    def box(x, y, w, h, title, body="", fc="#FFFFFF", ec=C_NAVY, title_color=C_NAVY, lw=1.2, fontsize=7.6):
        p = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05,rounding_size=0.08",
                                   facecolor=fc, edgecolor=ec, linewidth=lw)
        ax.add_patch(p)
        if body:
            ax.text(x + w/2, y + h - 0.16, title, ha="center", va="top", fontweight="bold", fontsize=fontsize+0.2, color=title_color)
            ax.text(x + w/2, y + h/2 - 0.13, body, ha="center", va="center", fontsize=fontsize-0.5, color="#1E293B", linespacing=1.25)
        else:
            ax.text(x + w/2, y + h/2, title, ha="center", va="center", fontweight="bold", fontsize=fontsize, color=title_color)

    def arrow(x1, y1, x2, y2, color="#334155"):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="-|>,head_width=0.16,head_length=0.22", color=color, lw=1.2))

    # Panel A
    ax.add_patch(patches.FancyBboxPatch((0.1, 0.12), 3.15, 2.95, boxstyle="round,pad=0.04,rounding_size=0.1",
                                        facecolor="#F8FAFC", edgecolor="#CBD5E1", linewidth=1.0))
    ax.text(1.675, 2.95, "(A) Pipelined Native Prep (P2)", ha="center", va="top", fontweight="bold", fontsize=8.6, color=C_NAVY)
    box(0.25, 2.08, 2.85, 0.62, "Task Queue & Profile Key \u03ba(p)", "repo, commit, Node/ABI, PM/ver,\n{root_r, lock_r, cmd_r}", fc="#EFF6FF", ec=C_BLUE, title_color=C_BLUE)
    box(0.25, 1.18, 1.35, 0.68, "FG Builder", "1st profile sync\n(zero barrier)", fc="#FFF7ED", ec=C_AMBER, title_color=C_AMBER)
    box(1.75, 1.18, 1.35, 0.68, "k=2 BG Workers", "Native one-pass\nnpm / yarn / pnpm", fc="#ECFDF5", ec=C_TEAL, title_color=C_TEAL)
    box(0.25, 0.24, 2.85, 0.72, "Immutable Prepared View V(\u03ba)", "roots/*/node_modules (RO)\n+ overlay/ (codegen) + manifest", fc="#F0FDFA", ec=C_TEAL, title_color=C_TEAL, lw=1.4)
    arrow(1.0, 2.08, 0.92, 1.88, C_NAVY)
    arrow(2.3, 2.08, 2.42, 1.88, C_NAVY)
    arrow(0.92, 1.18, 1.25, 0.98, C_TEAL)
    arrow(2.42, 1.18, 2.15, 0.98, C_TEAL)

    # Panel B
    ax.add_patch(patches.FancyBboxPatch((3.5, 0.12), 3.65, 2.95, boxstyle="round,pad=0.04,rounding_size=0.1",
                                        facecolor="#F8FAFC", edgecolor="#CBD5E1", linewidth=1.0))
    ax.text(5.325, 2.95, "(B) CoW OverlayFS Sandbox (O(1) Attach)", ha="center", va="top", fontweight="bold", fontsize=8.6, color=C_NAVY)
    box(3.68, 2.10, 3.28, 0.60, "Shared Read-Only Lower Layer", "Node 18/20/22 + PMs + V(\u03ba) node_modules\n(Zero-copy shared page cache, 2-8 ms mount)", fc="#F0FDFA", ec=C_TEAL, title_color=C_TEAL)
    box(3.68, 1.16, 1.54, 0.72, "Rollout #1 (Private)", "XFS reflink repo\nOverlay upperdir (RW)", fc="#FFFFFF", ec=C_NAVY)
    box(5.42, 1.16, 1.54, 0.72, "Rollout #N (Private)", "XFS reflink repo\nOverlay upperdir (RW)", fc="#FFFFFF", ec=C_NAVY)
    box(3.68, 0.24, 3.28, 0.70, "Dual Privilege Isolation Modes", "Privileged: mount -t overlay + unshare --pid\nRootless: bwrap --overlay-src/--overlay (0 root)", fc="#EEF2FF", ec=C_NAVY, title_color=C_NAVY, lw=1.3)
    arrow(3.12, 0.60, 3.66, 2.38, C_TEAL)
    arrow(4.45, 2.10, 4.45, 1.89, C_TEAL)
    arrow(6.19, 2.10, 6.19, 1.89, C_TEAL)
    arrow(4.45, 1.16, 4.75, 0.96, C_NAVY)
    arrow(6.19, 1.16, 5.95, 0.96, C_NAVY)

    # Panel C
    ax.add_patch(patches.FancyBboxPatch((7.4, 0.12), 2.98, 2.95, boxstyle="round,pad=0.04,rounding_size=0.1",
                                        facecolor="#F8FAFC", edgecolor="#CBD5E1", linewidth=1.0))
    ax.text(8.89, 2.95, "(C) Decoupled RL & Evaluation", ha="center", va="top", fontweight="bold", fontsize=8.6, color=C_NAVY)
    box(7.58, 2.04, 2.62, 0.66, "GPU RL Trainer (A100)", "On-Policy GRPO Policy\nMulti-turn JS/TS SWE Agent", fc="#FEF2F2", ec=C_CORAL, title_color=C_CORAL, lw=1.3)
    box(7.58, 1.14, 2.62, 0.64, "Unified Execution API", "HTTP/443 Keep-Alive (~46ms RTT)\nbatch/create, exec, evaluate", fc="#FFFFFF", ec=C_SLATE, title_color=C_NAVY)
    box(7.58, 0.24, 2.62, 0.68, "Verifiable Test Rewards", "Mocha / Jest JSON Parser\nOfficial Docker Parity Audit", fc="#ECFDF5", ec=C_TEAL, title_color=C_TEAL)
    arrow(8.89, 2.04, 8.89, 1.79, C_CORAL)
    arrow(8.89, 1.79, 8.89, 2.04, C_CORAL)
    arrow(8.89, 1.14, 8.89, 0.94, C_TEAL)
    arrow(7.58, 1.46, 6.98, 1.46, C_NAVY)
    arrow(6.98, 1.58, 7.58, 1.58, C_NAVY)

    fig.tight_layout(pad=0.15)
    fig.savefig(FIG_DIR / "fig_arch.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_arch.pdf")


def make_fig2_timeline_and_rl():
    p0 = json.loads((RES_DIR / "exp4_p0_events.json").read_text())
    p2 = json.loads((RES_DIR / "exp4_p2_events.json").read_text())
    d3_nl = json.loads((RES_DIR / "exp2_grpo_3b_nodelite.json").read_text())
    d3_dk = json.loads((RES_DIR / "exp2_grpo_3b_docker.json").read_text())
    d7_nl = json.loads((RES_DIR / "exp2_grpo_7b_nodelite.json").read_text())
    d7_dk = json.loads((RES_DIR / "exp2_grpo_7b_docker.json").read_text())

    fig = plt.figure(figsize=(5.4, 5.1))
    gs = fig.add_gridspec(2, 2, height_ratios=[1.05, 1.15], hspace=0.42, wspace=0.28)
    ax_3b = fig.add_subplot(gs[0, 0])
    ax_7b = fig.add_subplot(gs[0, 1])
    ax_g = fig.add_subplot(gs[1, :])

    def smooth(arr):
        return [float(np.mean(arr[max(0, i-1):i+2])) for i in range(len(arr))]

    # Top-left: 3B GRPO reward
    s_nl = [x["step"] for x in d3_nl["steps_log"]]
    r_nl = [x["mean_reward"] for x in d3_nl["steps_log"]]
    s_dk = [x["step"] for x in d3_dk["steps_log"]]
    r_dk = [x["mean_reward"] for x in d3_dk["steps_log"]]
    ax_3b.plot(s_dk, smooth(r_dk), color=C_CORAL, lw=1.8, marker="s", ms=3.2, label="Docker (8.3s prep)")
    ax_3b.plot(s_nl, smooth(r_nl), color=C_TEAL, lw=1.8, marker="o", ms=3.2, label="NodeLite (3.8s prep)")
    ax_3b.set_title("Qwen2.5-Coder-3B GRPO (N=64)", fontweight="bold", fontsize=8.4)
    ax_3b.set_xlabel("RL Step")
    ax_3b.set_ylabel("Mean Reward (3-pt)")
    ax_3b.set_xticks([1, 4, 8, 12])
    ax_3b.grid(axis="y", ls="--", alpha=0.3)
    ax_3b.legend(frameon=False, loc="upper left", fontsize=6.8)

    # Top-right: 7B GRPO reward
    s7_nl = [x["step"] for x in d7_nl["steps_log"]]
    r7_nl = [x["mean_reward"] for x in d7_nl["steps_log"]]
    s7_dk = [x["step"] for x in d7_dk["steps_log"]]
    r7_dk = [x["mean_reward"] for x in d7_dk["steps_log"]]
    ax_7b.plot(s7_dk, r7_dk, color=C_CORAL, lw=1.8, marker="s", ms=3.6, label="Docker (5.6s prep)")
    ax_7b.plot(s7_nl, r7_nl, color=C_TEAL, lw=1.8, marker="o", ms=3.6, label="NodeLite (1.9s prep)")
    ax_7b.set_title("Qwen2.5-Coder-7B GRPO (N=32)", fontweight="bold", fontsize=8.4)
    ax_7b.set_xlabel("RL Step")
    ax_7b.set_xticks([1, 2, 3, 4, 5, 6])
    ax_7b.grid(axis="y", ls="--", alpha=0.3)
    ax_7b.legend(frameon=False, loc="upper left", fontsize=6.8)

    # Bottom: W30 Cold-Start Gantt Timeline (Real P0-R r3 vs P2-R r3)
    def plot_lane(events, y_prep, y_exec):
        starts = {}
        for e in events:
            if e["event"] == "view_prepare_start":
                starts[("p", e["profile"])] = e["ts_s"]
            elif e["event"] == "view_prepare_end":
                t0 = starts.pop(("p", e["profile"]), e["ts_s"])
                dur = max(0.8, e["ts_s"] - t0)
                col = C_TEAL if e.get("bg") else C_AMBER
                ax_g.barh(y_prep, dur, left=t0, height=0.36, color=col, edgecolor="white", lw=0.4, alpha=0.92)
            elif e["event"] == "exec_start":
                starts[("e", e["idx"])] = e["ts_s"]
            elif e["event"] == "exec_end":
                t0 = starts.pop(("e", e["idx"]), e["ts_s"])
                dur = max(0.5, e["ts_s"] - t0)
                ax_g.barh(y_exec, dur, left=t0, height=0.36, color=C_NAVY, edgecolor="white", lw=0.25, alpha=0.88)

    plot_lane(p0["events"], 2.35, 1.85)
    plot_lane(p2["events"], 0.85, 0.35)
    ax_g.axvline(p0["full_s"], color=C_CORAL, ls="--", lw=1.1)
    ax_g.axvline(p2["full_s"], color=C_TEAL, ls="--", lw=1.1)
    ax_g.text(p0["full_s"] - 4, 2.64, f"P0-R: {p0['full_s']:.1f}s", ha="right", fontsize=7.5, color=C_CORAL, fontweight="bold")
    ax_g.text(p2["full_s"] + 4, 1.12, f"P2-R: {p2['full_s']:.1f}s ({p0['full_s']/p2['full_s']:.2f}x)", ha="left", fontsize=7.5, color=C_TEAL, fontweight="bold")
    ax_g.set_yticks([0.35, 0.85, 1.85, 2.35])
    ax_g.set_yticklabels(["P2-R Exec", "P2-R Prep\n(k=2 BG)", "P0-R Exec", "P0-R Prep\n(Sync)"])
    ax_g.set_xlabel("Elapsed Wall-Clock Time (s)")
    ax_g.set_title("W30 Cold-Start CoW Batch Timeline: Sync P0-R vs. Pipelined P2-R", fontweight="bold", fontsize=8.6)
    ax_g.set_ylim(0, 2.92)
    ax_g.set_xlim(0, p0["full_s"] * 1.04)
    ax_g.grid(axis="x", ls="--", alpha=0.3)
    leg_patches = [
        patches.Patch(color=C_AMBER, label="Sync Prep"),
        patches.Patch(color=C_TEAL, label="BG Prep (k=2)"),
        patches.Patch(color=C_NAVY, label="FG Test Exec"),
    ]
    ax_g.legend(handles=leg_patches, frameon=False, ncol=3, loc="upper right", fontsize=7.0)

    fig.savefig(FIG_DIR / "fig_timeline.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_timeline.pdf")


def make_fig3_concurrency_and_breakdown():
    d32 = json.loads((RES_DIR / "exp3_concurrency_32c.json").read_text())
    d4 = json.loads((RES_DIR / "exp3_rootless_bwrap_concurrency.json").read_text())
    rows = d32["rows"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.15))

    # Left: Scaling curve (32c Docker vs Tarball vs OverlayFS + 64c Rootless bwrap)
    for method, col, mk, lbl in [
        ("MiniSandbox-JS-Tarball", C_AMBER, "^", "MiniSandbox-JS Tarball (32c)"),
        ("Docker-Official", C_CORAL, "s", "Official Docker (32c)"),
        ("NodeLite-OverlayFS", C_TEAL, "o", "NodeLite OverlayFS (32c)"),
    ]:
        sub = sorted([r for r in rows if r["method"] == method and r.get("ok", 0) > 0], key=lambda x: x["n_env"])
        ax1.plot([r["n_env"] for r in sub], [r["batch_wall_s"] for r in sub],
                 color=col, marker=mk, lw=2.0, ms=5.5, label=lbl)

    sub_bw = sorted([r for r in d4["rows"] if r["method"] == "NodeLite-Rootless-bwrap" and r["n_env"] <= 128], key=lambda x: x["n_env"])
    ax1.plot([r["n_env"] for r in sub_bw], [r["batch_wall_s"] for r in sub_bw],
             color=C_NAVY, marker="D", ls="--", lw=1.6, ms=4.5, label="NodeLite Rootless bwrap (64c)")

    ax1.set_title("Concurrent Batch Wall-Clock vs. Parallelism", fontweight="bold")
    ax1.set_xlabel("Concurrent Sandboxes ($N_{\\mathrm{env}}$)")
    ax1.set_ylabel("Batch Wall-Clock Time (s)")
    ax1.set_xticks([16, 32, 64, 128])
    ax1.set_yscale("log")
    ax1.grid(axis="y", which="both", ls="--", alpha=0.3)
    ax1.legend(frameon=False, loc="upper left", fontsize=7.2)

    # Right: Stacked Latency Breakdown at N=64 (non-test lifecycle overhead)
    r_ov = next(r for r in rows if r["method"] == "NodeLite-OverlayFS" and r["n_env"] == 64)
    r_tb = next(r for r in rows if r["method"] == "MiniSandbox-JS-Tarball" and r["n_env"] == 64)
    r_dk = next(r for r in rows if r["method"] == "Docker-Official" and r["n_env"] == 64)

    labels = ["NodeLite\n(OverlayFS)", "Official\nDocker", "MiniSandbox-JS\n(Tarball)"]
    y = np.arange(len(labels))
    c_repo = np.array([r_ov["avg_repo_s"] + r_ov["avg_overlay_s"], 0.0, r_tb["avg_repo_s"] + r_tb["avg_overlay_s"]])
    c_nm   = np.array([r_ov["avg_nm_s"], 0.0, r_tb["avg_nm_s"]])
    c_init = np.array([r_ov["avg_init_s"], r_dk["avg_prep_s"], r_tb["avg_init_s"]])
    c_cln  = np.array([r_ov["avg_clean_s"], r_dk["avg_clean_s"], r_tb["avg_clean_s"]])

    ax2.barh(y, c_repo, height=0.46, color=C_BLUE, label="Repo Reflink / Overlay")
    ax2.barh(y, c_nm, left=c_repo, height=0.46, color=C_AMBER, label="node_modules Unpack / Mount")
    ax2.barh(y, c_init, left=c_repo+c_nm, height=0.46, color=C_CORAL, label="Container / NS Init")
    ax2.barh(y, c_cln, left=c_repo+c_nm+c_init, height=0.46, color=C_SLATE, label="Cleanup / Teardown")
    totals = c_repo + c_nm + c_init + c_cln
    for yi, tot in zip(y, totals):
        ax2.text(tot + max(totals)*0.02, yi, f"{tot:.2f}s", va="center", fontsize=8.0, fontweight="bold", color=C_NAVY)
    ax2.set_yticks(y)
    ax2.set_yticklabels(labels)
    ax2.set_xlabel("Mean Non-Test Lifecycle Overhead per Rollout (s) at $N_{\\mathrm{env}}=64$")
    ax2.set_title("Per-Rollout Overhead Breakdown ($N_{\\mathrm{env}}=64$)", fontweight="bold")
    ax2.set_xlim(0, max(totals) * 1.24)
    ax2.grid(axis="x", ls="--", alpha=0.3)
    ax2.legend(frameon=False, loc="lower right", fontsize=7.0)

    fig.tight_layout(pad=0.7)
    fig.savefig(FIG_DIR / "fig_breakdown.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_breakdown.pdf")


def make_fig4_case_study():
    d = json.loads((RES_DIR / "exp5_eval_fidelity.json").read_text())
    tr = d.get("transcripts", [])[:3]
    if not tr:
        print("No transcripts found!")
        return
    fig, axes = plt.subplots(len(tr), 2, figsize=(10.2, 2.05 * len(tr)))
    if len(tr) == 1:
        axes = [axes]
    for i, item in enumerate(tr):
        for j, (side, title_col, key) in enumerate([
            ("Official Docker", C_CORAL, "docker_raw"),
            ("NodeLite OverlayFS", C_TEAL, "nodelite_raw"),
        ]):
            ax = axes[i][j]
            ax.set_facecolor("#0F172A")
            for sp in ax.spines.values():
                sp.set_visible(True)
                sp.set_color(title_col)
                sp.set_linewidth(1.1)
            ax.set_xticks([]); ax.set_yticks([])
            meta = item["docker"] if j == 0 else item["nodelite"]
            ax.set_title(
                f"{side} | {item['repo']} ({item['mode']}, rc={meta.get('rc')}, pass={meta.get('passes')}, fail={len(meta.get('fails',[]))}, {meta.get('wall_s')}s)",
                fontsize=7.6, fontweight="bold", color=title_col, loc="left", pad=3
            )
            txt = (item.get(key) or "").replace("\r", "")
            lines = [ln[:86] for ln in txt.splitlines() if ln.strip()][:8]
            ax.text(0.02, 0.93, "\n".join(lines), transform=ax.transAxes,
                    va="top", ha="left", family="monospace", fontsize=6.0, color="#E2E8F0", linespacing=1.22)
    fig.tight_layout(pad=0.55)
    fig.savefig(FIG_DIR / "fig_case_study.pdf", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig_case_study.pdf")


if __name__ == "__main__":
    make_fig1_arch()
    make_fig2_timeline_and_rl()
    make_fig3_concurrency_and_breakdown()
    make_fig4_case_study()
