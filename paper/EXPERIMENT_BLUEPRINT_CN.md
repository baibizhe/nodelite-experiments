# NodeLite ICML 2027 论文实验框架与表格设计蓝图

本文件与 [nodelite_icml2027.tex](nodelite_icml2027.tex)（已编译为 [nodelite_icml2027.pdf](nodelite_icml2027.pdf)）严格 1:1 对应。

**蓝色标注约定**：论文中所有尚未在最终统一协议（OverlayFS CoW + Docker 对照 + RL 训练）下实测的预期数字，全部使用 `\expval{...}` 宏渲染为 **蓝色**；图位使用 `\figplaceholder{...}` 蓝色框占位。后续每跑完一项实验，直接用真实数据覆盖对应的 `\expval{...}` 并去掉宏包裹（提交前全局搜索 `\expval{` 清零即可）。

---

## 一、论文整体结构（对标 ICML 2026 SWE-MiniSandbox，正文严格 8 页）

| 章节 | 页码 | 核心内容 | 对标 SWE-MiniSandbox |
|---|---:|---|---|
| **Abstract** | P1 | 一句话讲清 JS/TS 痛点 + NodeLite（Prepared View + CoW OverlayFS / Rootless `bwrap` + P2 流水线）+ 4 个核心数字（标蓝） | 对标 Abstract |
| **1. Introduction** | P1–2 | 拆解 Python MiniSandbox 迁到 JS/TS 的 3 大死穴（多 PM/多 root/构建产物、`node_modules` 碎文件解压 I/O 墙、冷准备与无 root 集群权限）+ 4 点贡献 | 对标 Sec. 1 |
| **2. Related Work** | P2–3 | SWE Agent/RL 框架、SWE 环境扩展与容器替代方案 | 对标 Sec. 2 |
| **3. Preliminaries & JS/TS Challenges** | P3 | 形式化 profile 键 $\kappa(p)$（含多 root、锁哈希、安装命令），解释 JS/TS 为什么不能直接套 Python `venv` tarball | 对标 Sec. 3 |
| **4. Method: NodeLite** | P3–5 | 4.1 不可变 Prepared View 捕获；4.2 CoW OverlayFS 沙箱（特权 `mount -t overlay` + 无 root `bwrap --overlay`）；4.3 一遍原生流水线 P2（附为何不用 CAS/复杂调度）；4.4 SWE-Rex/SkyRL 接入与跨机 HTTPS 执行服 | 对标 Sec. 4（补齐了 MiniSandbox 缺的 OverlayFS CoW、Rootless 与冷准备流水线） |
| **5. Experiments** | P5–8 | **5 大实验、6 张主表、3 张主图**（详见下表） | 对标 Sec. 5 & 6 |
| **6. Discussion & Limitations** | P7–8 | 容器回退边界（DB/浏览器/内核模块）、多 commit monorepo 下 RG/CostDB 的适用条件 | 对标 Sec. 6/7 |
| **7. Conclusion + Statements + Refs** | P8–9 | 总结、ICML 2027 必备 `AI Use Statement` & `Impact Statement`、参考文献 | 对标 Sec. 7 |
| **Appendix A–C** | P10 | Table 7（RL 超参与服务器配置）、5 项写隔离专项审计、特殊 case / reference drift（如 axios）透明清单、Fig. 4 单步输出等价案例 | 对标 Appendix A.1–A.3 |

---

## 二、5 大实验 × 6 张主表 × 4 张图总览

| 实验 | 对应图表 | 要回答的核心问题 | 对比方法 | 运行机器 | 性质 |
|---|---|---|---|---|---|
| **Exp. 1** | **Table 1**（存储占用） | 相对 Docker 镜像，NodeLite 省了多少磁盘？相对 Tarball-JS 的空间换 I/O 代价多大？ | Docker (One2One / Reuse) vs MiniSandbox-JS (Tarball) vs **NodeLite**（SWE-smith 64 profiles / 11.1k tasks + Eval 300 tasks） | **`119.8.164.136`**（纯 CPU） | 纯 CPU，可立刻跑 |
| **Exp. 2** | **Table 2**（RL 总效果与效率）<br>**Table 3**（RL 分段耗时拆解） | 接进真实 On-Policy GRPO RL 训练后，NodeLite 能不能让训练明显变快，同时 Reward 曲线与官方容器评测不掉点？ | `Qwen2.5-Coder-3B` & `7B` ×（Official Docker vs **NodeLite**），800 任务 / 100 steps / 64 并发，官方容器统一评测 | **GPU 机（`4090` 调试 / `A100` 或 `5090` 正式）** + **`119.8.164.136`:443**（统一环境服） | **GPU + CPU 分离**（ICML 关键门票） |
| **Exp. 3** | **Table 4**（高并发压测）<br>**Fig. 2**（Rollout & P2 时间轴）<br>**Fig. 3**（环境准备耗时拆解） | 并发升到 16 / 32 / 64 / 128 时，为什么 Tarball-JS 会撞 `node_modules` I/O 墙而 NodeLite OverlayFS 不崩？无 root `bwrap` 性能掉不掉？ | Docker vs MiniSandbox-JS (Tarball) vs **NodeLite (OverlayFS 32c)** vs **NodeLite (Rootless `bwrap` 64c)** | **`119.8.164.136`**（32c 主压测）+ **`cluster-4090`**（64c 无 root `bwrap` 验证） | 纯 CPU（RL step 50 图取自 Exp. 2） |
| **Exp. 4** | **Table 5**（4 组消融：A1/A2/B1/B2） | 1) 冷启动下 P2 相对按需复用省多少？<br>2) 为什么 CTDP CAS/代理（P6/P7/P8）跑不赢原生一遍 P2？<br>3) RG 和 CostDB 为什么在当前分布无增量？<br>4) 缓存紧张且可重排时局部性值多少？ | **A1**：W30 冷启动 P0-R / P2-R / P3-R / P6 / P7 / P8<br>**A2**：W500（64 profiles × 3 seeds）Docker / P0-R / P2-R<br>**B1**：FIFO 下 J1 / J2(+RG) / J3(+CostDB)<br>**B2**：容量 2 可重排下 C0 / C3 / C4 | **`119.8.164.136`**（纯 CPU） | 纯 CPU（A1/B1/B2 已有旧硬链接实测锚点，需在统一 CoW 下重测并补 A2 W500） |
| **Exp. 5** | **Table 6**（评测一致性 + 5 项隔离专项）<br>**Fig. 4**（Appendix 单步等价案例） | NodeLite 当评测器与官方 Docker 是否 100% 一致？OverlayFS 是否真正堵死了 `node_modules` 写污染？ | 300 个 JS/TS 评测题（2 个模型生成补丁）对比 `Verify-c` (Docker) vs `Verify-n` (NodeLite)，报 `TN / FP / Exception` + 5 项隔离专项 | 补丁由 GPU/API 离线生成；评测全部在 **`119.8.164.136`** 纯 CPU 跑 | 纯 CPU（解耦） |

---

## 三、每一张表的具体预期数据来源与设计逻辑

1. **Table 1（存储）**：
   - 预期：SWE-smith 64 个 JS/TS Docker 镜像合计约 `218 GB`（按 ~3.4 GB/镜像估），NodeLite 64 套 Prepared View 约 `18.5 GB`（基于 W30 8 套视图实测 `3.01 GB`，均摊 ~0.38 GB/套 × 64 去掉重复基础层 ≈ 18–24 GB），存储压缩至 Docker 的 **~8.5%**；MiniSandbox-JS 压缩包略小（`14.2 GB`），但每次 rollout 要解压。
2. **Table 2 & Table 3（RL 主表 & 耗时拆解）**：
   - 预期：参考 SWE-MiniSandbox 的比例（Env Prep 88.9s→23.6s，Reward 15s→10s），JS/TS 上 Docker 64 并发约 `64s`，NodeLite OverlayFS 无需解压预期压到 `13–14s`（**~4.8×**），总 Avg Rollout 降 `26%–30%`，官方评测分数与 Docker 持平（`Reward MD` 在 ±0.03 内）。
3. **Table 4（并发压测）**：
   - 预期核心剧情：16 并发时 MiniSandbox-JS（`19.2s`）快于 Docker（`38.4s`），但 128 并发时 MiniSandbox-JS 因 `node_modules` 海量碎文件解压 I/O 饱和飙到 `134.9s`（反超 Docker `108.6s`），而 NodeLite OverlayFS 仅 `24.8s`——**正面呼应并解决 SWE-MiniSandbox 原文 Table 4 与 Section 7 遗留问题**。
4. **Table 5（消融总表）**：
   - 预期值直接锚定我们已经在 5090 上实跑过的硬数据：W30 上 `P0-R (386s) → P2-R (276s, 1.40×)`、`P6 (549s)`、`P7 (384s)`、`P8 (282s)`、`J1≈J2≈J3`、`C0 (540s) → C3 (270s, 2.00×) vs C4 (277s)`；正式实验把挂接统一升级为 **OverlayFS CoW**，并把 A2 扩到 **500 任务 / 64 profiles / 3 个独立到达 seeds**（对比暖 Docker 基线）。
5. **Table 6（评测一致性 & 隔离专项）**：
   - 预期：`TN = 0`、`Exception = 0`，极少数外网抖动用例（类似我们之前抓到的 `axios` 102→14）像 MiniSandbox 那样在 Appendix B 透明建档；5 项隔离专项（重点新增 **真实 `node_modules` 原地写污染测试**）全部 `5/5 PASS`。

---

## 四、推荐实验执行顺序（CPU 与 GPU 并行推进）

1. **Phase 1（`119.8.164.136` 纯 CPU，约 1–1.5 周）**：挂载 2 TB XFS 盘 → 装 Docker → 实现 `OverlayFS Prepared-View + P2 + 5 项隔离专项` → 跑完 **Table 1（存储）+ Table 5（A1/A2/B1/B2 消融）**，第一时间把论文里的蓝色预期值替换掉一半。
2. **Phase 2（`119.8.164.136` + `cluster-4090`，约 1 周）**：实现 `MiniSandbox-JS (Tarball)` 对照和 `bwrap --overlay` 适配 → 跑完 **Table 4（并发压测）+ Fig. 2/3**；同步用已有模型/API 生成 300 题补丁跑完 **Table 6（Verify-c vs Verify-n 一致性）**。
3. **Phase 3（GPU 机 + `119.8.164.136`:443，约 1.5–2 周）**：在 `119.8.164.136:443` 起 HTTPS SWE-Rex 执行服（同时支持 Docker 与 NodeLite 后端）→ 先在 `cluster-4090` 调通 `Qwen2.5-Coder-3B` GRPO → 切到 `cluster-a100`（清盘后）或 `cluster-5090`（空卡后）跑完 **Table 2 & Table 3（3B + 7B Docker vs NodeLite RL 完整对比）**。
4. **Phase 4（收尾检查）**：全局搜索 `\expval{` 确保所有蓝色预期数字全部被真实实验数据覆盖，替换 4 张真实高清 PDF/PNG 图，检查页数严格 ≤ 8 页正文。
