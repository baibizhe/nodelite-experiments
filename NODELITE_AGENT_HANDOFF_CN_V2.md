# NodeLite 实验与论文交接手册

**V2 完整执行版 · 2026-12-15**　建议仓库文件名 `NODELITE_AGENT_HANDOFF_CN_V2.md`。这份文件可单独使用。合作者可以把[附录 E 的启动语](#v2-start)连同本文件交给执行 Agent。

> **论文的三项核心创新围绕同一个问题展开。** 在一批会反复切换代码仓库、提交与依赖环境的 SWE 任务中，能否利用当前可见的任务，提前完成真正有用的准备，只构建一次可以安全共享的部分，再把有限的准备资源用在最可能拖慢整批训练的任务上？

| 三项核心贡献 | 在同一个执行过程中负责什么 | 需要独立验证什么 |
|---|---|---|
| **① CTDP / P2 并行下载与预准备** | 在当前任务执行或模型生成时，提前取回、安装或构建已可见任务需要的资源 | 提前做了多少工作，实际减少多少前台等待，是否拖慢前台或浪费带宽 |
| **② Resource Graph 与跨任务资源复用** | 把整套环境拆成有依赖关系的可验证对象，在完整环境不同的任务间找出仍能复用的部分 | 哪个新任务消费了谁的对象，实际省掉哪条命令，输入变化时能否正确失效 |
| **③ 基于 Resource Graph 与 CostDB 的联合调度** | 同时依据共享关系、在途工作和实测成本，决定准备对象、时机、执行位置，以及协议允许时的任务顺序 | 哪次派发发生了变化，为什么影响关键等待，与强启发式相比是否减少整批完成时间 |

**三者必须接到同一条真实执行路径。** Agent 的第一优先级包括跨数据集、跨语言的工作负载发现。保留所有 JS/TS 实验，同时主动进入 Python、Java/JVM、Go、Rust、C/C++，寻找同一条真实任务流里三项机制都有机会起作用的条件。最终稿围绕这三项机制及其组合展开。Prepared View、CoW、OverlayFS、隔离、保真和强基线继续承担实现与验证工作。是否有新颖性、是否加速、组合是否带来超出各自效果之和的收益，都由证据决定。

**本版如何执行。** 原版第 0–15 节、E00–E12 和附录 A–C 全部保留。新增工作包 **E13–E20 与原任务并行推进**。旧文提到“读到附录 C”“跑完 E00–E12”时，分别扩展到附录 E、E00–E20。旧版 JS/TS 限定保留在对应子实验内。第 0.2 节会优先识别新版文件，附录 B 之后继续运行[附录 D](#v2-config)。附录 C 的旧文件名和启动语仅作历史兼容。下文新增规模是冻结前的研究方案，不能充作已有结果。

[联合机制与示例](#v2-thesis) · [数据与搜索协议](#v2-data) · [跨语言实现与真实提交](#v2-adapters) · [八组消融](#v2-factorial) · [E13–E20](#v2-matrix) · [跨语言训练](#v2-rl) · [判定规则](#v2-stats) · [V2 验收](#v2-accept) · [提取配置](#v2-config) · [交接启动语](#v2-start)

**交付对象**　接手 Linux CPU/GPU 机器的研究合作者及其 coding agent  
**版本**　2026-12-15 · 基于 [node-lite/nodelite-experiments 的 c9194972](https://github.com/node-lite/nodelite-experiments/tree/c9194972ee070178a86b211f554364b541aa4eba) · 目标稿件为 ICML 2027  
**执行范围**　恢复输入、修改代码、验证正确性、运行正式实验、分析结果、改英文论文与图表、交付可复现包。本文可独立交给一个新会话，所有必要指令都在这里。

> **给执行 agent 的第一条指令**  
> 请完整阅读本文件，先执行第 0 节的本地审计，再按第 13 节的依赖顺序持续推进。你需要亲自实现、运行、验证、修复和重跑。只写计划、只提交脚本、只启动队列或只跑 smoke 均未完成。每项结论要能追到原始记录。真实负结果可以完成实验，未运行的功能不可以。中断后先读状态和证据，再接着跑。若一个后端卡住，继续其他可行工作。只使用分配给本项目的机器与权限，原作者未在本文件授权推送、发布、额外付费或清理共享主机。

<a id="v2-thesis"></a>

## V2 执行摘要　先把三项机制放进一次真实决策

### 最值得寻找的工作负载

从同一仓库多次修复、多个相邻提交、monorepo 不同模块、同一批训练的多个 task group，以及保留到达时间的持续集成队列入手。理想情形同时存在三个事实。

1. **有时间提前准备。** 当系统还在服务当前请求时，另一个任务的环境需求已经合法可见。队列里的任务可以预知，模型下一轮要改什么仍然未知。
2. **有一部分值得复用。** 两个不同任务的完整环境键不相同，但其部分依赖或构建产物具有相同的输入闭包。接入和验证对象的成本有机会低于重新构建。
3. **有选择的代价。** 可运行的动作多于立即可用的准备资源，动作成本、共享范围或就绪期限不同。最早需要的对象、最便宜的对象和能让多个任务同时受益的对象可能是三个不同的选择。

**示例仅说明如何找证据。** 前台正在测试提交 A，本批已经释放任务 B、C、D。B 很快需要一个小对象，C 与 D 需要同一个编译耗时长的依赖，各自另有私有编译步骤。两个后台工位只能先做两件事。P2 让后台在 A 测试时开始工作。资源图确认 C 和 D 对该依赖的输入闭包一致，把两次构建变成一次构建与两个消费者。调度器比较“先准备 B 和 C 的私有部分”与“先准备 B 和共享依赖”，结合剩余时间及工位占用选择可行方案。若共享依赖最终没有阻塞任何任务，省下的 CPU 时间可能完全不改变本批结束时间。这个反例也要能从日志还原。

### 三项机制怎样在执行中相互影响

下图是要实现的运行流程。虚线表示已结束动作的反馈。正式固定成本实验只记录这些反馈，等该轮结束后再分析。在线更新另开协议，以免不同方法看到不等量的校准数据。

```mermaid
flowchart TD
    Q["已经释放的任务与期限"] --> R["② Resource Graph 生成可共享的动作"]
    R --> S["③ 联合调度选择对象、时机和工位"]
    C["CostDB 中的实测成本"] --> S
    B["空闲工位与缓存预算"] --> S
    S --> P["① CTDP / P2 提前下载与构建"]
    S --> H["复用已有对象或等待在途构建"]
    P --> V["验证对象并接入私有工作区"]
    H --> V
    V --> F["运行测试、独立评分、等待本批完成"]
    V -.-> R
    F -.-> C
```

论文按 ①②③ 介绍三个研究问题。执行时先由资源图列出可以共享的动作，再由调度器选出准备顺序，最后交给 CTDP/P2 执行。对已经就绪的对象可以直接接入，对无法证明兼容的对象仍须重建。记录每一次走过的分支，尤其关注改派后共享对象是否比首次需要更早完成。

### 怎样才算把三项创新做在了一起

| 要交给作者的问题 | 证据入口 | 明确不足的情形 |
|---|---|---|
| ① 每项机制本身带来什么？ | E04–E06、E15、E16 的同块消融和开销表 | 只拿完整方法跟冷启动 Docker 比 |
| ② 三者是否在同一请求链中发生？ | E16–E17 的真实决策时间线，含可见任务、共享对象、派发、就绪、消费和 barrier | 三个互不相干的实验各有一个好数字 |
| ③ 组合是否优于任意删一项？是否存在交互？ | 第 8.5–8.6 节的八组结果和第 12.4 节的配对区间 | 只展示 F11 赢 F00，或把几个加速比相乘 |
| ④ 这种机会在自然数据里有多少？ | E13–E15 的全量分母、自然队列、低机会反例、独立留出 | 只展示按高共享挑出的队列 |
| ⑤ 最强可用系统、真实训练与跨语言结论如何？ | E07–E10、E17–E20 的原生缓存、固定轨迹、训练与独立评分 | 把单次构建变快、CI 回放或模拟预测写成 RL 提速 |

新增 Q5 贯穿 Q1–Q4。**在哪些真实负载中，提前量、可复用对象和调度选择同时存在？哪些条件会使某一项失去价值？** 研究任务包括寻找反例。原始自然队列零命中时主动扩展搜索，仍然把零命中留在主结果里。不得以发现正收益作为停止条件。

## 0. 第一小时与交付目标

### 0.1 先理解要回答的科学问题

SWE agent 的一次训练更新会同时产生多条代码修改轨迹。一组轨迹常共用初始依赖，却必须各自保留私有文件、进程和测试结果。不同任务甚至不同提交也可能共享一部分安装成果。环境准备花了多少时间、其中有多少真的让训练等待、复用已有依赖会不会改变 reward，是三件需要分开测量的事。

本轮要回答四个问题。

| 问题 | 最有说服力的对照 | 必须拿到的证据 |
|---|---|---|
| Q1 同样采用 CoW，NodeLite 还节省了什么？ | MiniSandbox-JS + OverlayFS、全工作树 OverlayFS、Reflink、Rootless Podman、优化的 Docker、相同 Prepared View 的直接接入 | 同机、同任务、同隔离级别分组的完整生命周期时间，含物化与清理 |
| Q2 已有整套缓存和 P2 后，资源图能少做哪些真实工作？ | 整套复用、平面精确键缓存、图查询但不复用、图驱动实际消费 | 不同 profile 的生产者和消费者、跳过命令、未失效部分、干净重建对照，以及真实机会分母 |
| Q3 在相同可见信息与预算下，联合调度能否再减少关键等待？ | first-need、same-profile-first、ready-first、成本启发式、只有图、只有调度、完整联合方法 | 选择真的改变，构建和前台真实执行，等待、尾延迟和 makespan 可复算 |
| Q4 最终能否让真实训练更快且不损害质量？ | 固定动作回放 + 同步 vLLM 多轮 GRPO + 相同官方评测器 + 多个配对训练种子 | 端到端训练时间、有效轨迹吞吐、GPU 时间、正式留出集、置信区间、异常和不一致清单 |

**命名约定。** “优先级 P0/P1/P2”只用于排期。历史算法 `P0-R` 是按需整套复用，`P2-R` 是按首次需要顺序后台准备。`RG` 是资源图，`CostDB` 存动作耗时。下文用 `F00/F10/F01/F11` 表示新实现的四组消融，避免把旧 J3 当成已经跑通的联合系统。

### 0.2 拿到仓库后立即做

1. 在分配的工作目录打开 [主仓库](https://github.com/node-lite/nodelite-experiments)。若还没有副本，执行 `git clone https://github.com/node-lite/nodelite-experiments.git` 后进入该目录。先检查仓库约定、当前 HEAD、分支、未提交修改及机器配额。保留已有工作。创建独立本地分支或 worktree，例如 `research/nodelite-rg-v2`。交接文件本身可能是后续一次提交。
2. 把下面命令放在 Bash 中运行。默认在仓库旁边建立小型工作目录。若已分配高速盘，先将 `NL_WORK` 设为该盘上项目专用的绝对路径。大规模运行前再确认空间、inode、GPU、时长和队列配额。将 `DOC` 指向本文件的实际路径。
3. 由执行 agent 先阅读并检查附录 A 的 Python 代码。下面的提取器只复制两个指定代码块，输出到专用目录。第一个只读本仓库的历史 JSON。第二个读取指定 Git 提交并校验输入，首次需要访问公开 GitHub，支持提供已有离线副本。两者不启动项目服务、不拉镜像、不跑包安装、不提交作业。

```bash
set -euo pipefail
export NL_REPO="$(git rev-parse --show-toplevel)"
cd "$NL_REPO"
export NL_WORK="${NL_WORK:-$(dirname "$NL_REPO")/nodelite-work}"
if [[ -z "${DOC:-}" && -f "$NL_REPO/NODELITE_AGENT_HANDOFF_CN_V2.md" ]]; then
  export DOC="$NL_REPO/NODELITE_AGENT_HANDOFF_CN_V2.md"
fi
export DOC="${DOC:-$NL_REPO/NODELITE_AGENT_HANDOFF_CN.md}"
export NL_BASE=c9194972ee070178a86b211f554364b541aa4eba
mkdir -p "$NL_WORK"/{bootstrap,audit,inputs,runs,reports}
git status --short
git rev-parse HEAD
git diff --stat "$NL_BASE" HEAD -- src data results paper || true
python3 - "$DOC" "$NL_WORK/bootstrap" <<'PY'
import pathlib, re, sys
body = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
for name in ("audit_legacy", "restore_w30"):
    parts = re.findall(r"^```python\n# FILE: "+name+r"\.py\n(.*?)^```[ \t]*$", body, re.M|re.S)
    if len(parts) != 1:
        raise SystemExit(f"{name}: expected one block, found {len(parts)}")
    code = parts[0]
    compile(code, name, "exec")
    dst = pathlib.Path(sys.argv[2]) / (name+".py")
    if dst.exists() and dst.read_text(encoding="utf-8") != code:
        raise SystemExit(f"existing local edits: {dst}")
    dst.write_text(code, encoding="utf-8")
PY
python3 "$NL_WORK/bootstrap/audit_legacy.py" "$NL_REPO" \
  | tee "$NL_WORK/audit/legacy.json"
python3 "$NL_WORK/bootstrap/restore_w30.py" "$NL_WORK" "$NL_REPO" \
  | tee "$NL_WORK/audit/w30.json"
```

若 HEAD 已改变历史数据，在隔离的只读基线副本对 `NL_BASE` 运行审计。保留新旧对照，不能强制把协作者工作树切回旧版。网络受限时先做离线审计，另在获准联网的机器准备归档，按附录 A 转移。**这两个脚本只验已有材料。后文标为“待实现”的 CLI、配置、功能与实验，均由你在此基础上完成。**

### 0.3 一开始就建立工作记录

创建 `docs/handoff/STATUS.md`、`docs/handoff/DECISIONS.md` 和 `$NL_WORK/registry/jobs.sqlite`。第一条状态报告写明基线 SHA、当前 SHA、两份审计输出、资源上限、下一步可执行命令。后续每次里程碑更新已完成数、失败数、运行中 job ID、剩余预算、最近有效 checkpoint 和恢复命令。严禁在状态文件里写 token、真实内网地址或密码。

| 优先级 | 需要交付的结果 | 正文位置 |
|---|---|---|
| P0 | 复原输入、核对原始数字、统一评测、解决历史差异及异常、阻止训练标签污染 | 第 1–6 节 |
| P0 | 实现跨任务和跨 profile 复用、真实资源图、CostDB 与联合调度，公平拆分贡献 | 第 7–8 节 |
| P0 | 运行强基线、vLLM 高并发端到端训练、长周期多种子与独立质量检验 | 第 9–12 节 |
| P1 | 两个外部 benchmark、固定动作、GPU 监控、k/命中率/负载/容量扫描 | 第 4、10–12 节 |
| P2 | 进一步的隔离、故障恢复、开源材料与第三方复现 | 第 6、13–15 节 |
| 收尾 | 对每个新结论给证据，删除无支撑结论，生成可编译英文稿和中文交接摘要 | 第 14–15 节 |

排期不等于安全依赖。执行外部仓库、原生安装脚本或模型发出的命令之前，先满足第 6 节的最小隔离条件。其余加强项随后完成。

### 0.4 第一次启动时的最小交付

- 在仓库根读到此文件后，先执行第 0.2 节和附录 B。缺网络时至少得到离线审计和训练预览。将原始数据与新代码输出分开，缺一种输入时查第 2 节，避免整批从零重做。
- 第一组真实端到端检查从 dayjs、axios、redux-saga 开始。三题分别用独立官方参考和 NodeLite 测 buggy/golden，检查安装、挂接、测试、判分和清理。通过后加上 audiobookshelf 的两个根，以及真实 TS 项目。TS 初筛可从 inventory 的 G6（pnpm）、gitbook 与 OpenCut（Bun）开始，先核实运行要求。
- 第一次报告附一条原始任务事件、一条图对象发布与消费记录，或明确写出尚未出现可复用对象的原因。再附一个 2×2 轨迹的训练 smoke 状态、整套预算和后续 job 清单。不能等全部长跑结束才第一次报告问题。
- 上下文不足时，保留本文件路径、Git SHA、冻结协议、运行登记库、状态文件及各工作包对应章节。恢复后先校验已完成产物，避免重复提交训练。若某工具不能一次读完整文件，按章节分段读取直至附录 C。

**快速导航**　[历史审计](#audit) · [输入来源](#inputs) · [正确性](#fidelity) · [资源图](#graph) · [联合调度](#scheduler) · [强基线](#baselines) · [实验矩阵](#matrix) · [GRPO](#rl) · [运行与续跑](#ops) · [验收](#accept) · [可执行附录](#bootstrap)

### 0.5 V2 首日并行任务

- 第 0.2 节后在同一 Bash 环境执行附录 B、D。检查 `DOC` 实际指向 V2，记下两个协议提案的摘要。原始审计、历史输入恢复和新数据下载分别登记，某一项网络失败时继续其余可行工作。
- 在第一次状态报告中增加 `docs/handoff/WORKLOAD_SEARCH.md`。列出第 4.5 节每个入口的版本、划分权限、可读取数量、已检查仓库数、下一条命令与阻碍。先交一份非 JS/TS 真实项目的独立参考执行记录，或给出正在修复的具体失败。将首批未调参的留出仓库封存。
- 从第 7.5 节任取一个已定位的非 JS/TS 父子提交，对照精确构建输入，做第一组真实构建与失效验证。初次只发现 L0 或原生缓存已经消掉全部重复工作时照实记账，按第 4.7 节继续扩展。
- 每次续跑同时检查 E00–E12、E13–E20 两个清单。若上下文有限，先读本页、附录 E、`STATUS.md`、冻结协议与目标章节，再补读其余章节，原版附录 C 后还有附录 D、E。

<a id="audit"></a>

## 1. 基线审计与需要纠正的结论

下面是交接前从仓库静态核对出的历史事实。它们是回归测试和排错入口，不能变成新实验的目标数值。建议把对应小节直接转换成 `tests/test_legacy_audit.py` 和 `reports/legacy_claims.csv`。

### 1.1 先纠正评测分母

| 原始证据 | 可重算的事实 | 必须采取的行动 |
|---|---|---|
| [Exp.5 汇总](https://github.com/node-lite/nodelite-experiments/blob/c9194972ee070178a86b211f554364b541aa4eba/results/exp5_eval_fidelity.json) 与 `logs/server_32c/exp5_eval_fidelity.log` | 120 个任务各有 buggy、golden 两个状态。两端同时通过 111，同时有效失败 93，Docker 单独通过 4，NodeLite 单独通过 0。两端各有 32 条异常标记。旧脚本计 204/240 = 85.00%，`n_disagreements=36`，仅保存前 30 条，`transcripts` 为空 | 不把未执行、无测试、无法解析都判成相同失败。逐行恢复 240 对，分开报告有效覆盖和条件一致率。旧汇总的 204/208 ≈ 98.08% 仅为历史有效判定的条件比例 |
| [旧模型补丁记录](https://github.com/node-lite/nodelite-experiments/blob/c9194972ee070178a86b211f554364b541aa4eba/results/exp5_llm_patch_fidelity.json) | 65 行的 pass 布尔值都相等，其中 8 行双方 `*_exc=true`，3B 占 6 条、7B 占 2 条。剩下 57 条双方都没有异常标记，仍须查 patch 是否应用和测试是否实际执行 | 输出 `bool_equal`、`both_valid`、`verdict_equal`、`test_set_equal` 四个不同字段。历史 65/65 不能直接支持 100% 有效验证 |
| `data/llm_patches_{3b,7b}_{docker,nodelite}.json` | 按旧规则 `(instance_id, llm_patch.strip())` 去重，NodeLite 文件为 42、23，Docker 文件为 25、9。四个文件合计 119 行，按模型分别合并去重为 63、28，共 91 个模型内唯一对，跨模型去重为 89 | 65 行的模型及实例频数与 NodeLite 文件相符，缺 patch 哈希，不能断言逐条身份。先恢复历史候选，再执行四文件全集。新账本保留原始字节哈希和每个来源 |
| `data/w30_verified_rl_split.json` | 74 train + 24 eval 共 98。现有异常明细与 train 已可交叉找到 `hkrzgdnu`、`e70z5zup`、`4l739azq` 三个 buggy 样本。旧筛选用“没有通过”接纳了异常 | 冻结旧 split 仅作对照。依据独立 Docker 参考、明确断言和稳定性重新定资格，不能靠两端恰好一致挑选样本 |
| `src/exp5_eval_fidelity.py` 的 `map_task_to_test_files` 和 `main` | 旧版靠测试名子串，最多选 3 个文件，P2P 只保存前 5 项。旧候选顺序还依赖数据集行序、排序、集合迭代和 seed | 先复现旧选样再修测试，完整实例从上游恢复。保存新旧任务 ID 差集、完整测试选择及理由 |

旧汇总的 exact failure set = 97.08% 可能包含两端都没有有效结果的空集合。不得直接引用为断言级保真度。`TN` 在旧论文和两份脚本中含义不同。新表明确使用 Docker 为 reference 的标准 TP/TN/FP/FN 和单列的 invalid。

### 1.2 再纠正性能口径

| 对象 | 已有证据 | 新实验需要排除的混淆 |
|---|---|---|
| Exp.1 存储 | 64 个镜像、11,105 个任务，旧口径 Docker 104.09 GB，虚拟大小合计 124.49 GB，NodeLite 约 48.5 GB | `du -sb` 统计表观字节。脚本从镜像复制 `/testbed` 并拆出依赖，不是对 64 个 profile 全量原生重建。`rglob("*")` 也统计目录。必须区分逻辑大小、物理增量、峰值、可用率和真正原生验证范围 |
| Exp.2 3B | 12 步 × 64。平均 rollout 338.567→297.067 秒，差 41.500 秒。生成时间 276.015→239.770 秒，差 36.245 秒。准备只差 4.506 秒。更新反而从 38.808 增至 47.287 秒 | 生成差占观测到的 rollout 差约 87.3%，仅作时间分解。不能把 12.3% 全归于 sandbox。必须固定动作、报告 token 量与真实训练总时间 |
| Exp.2 7B | 6 步 × 32。训练墙钟 1091.67→1083.60 秒，约下降 0.74%。末次 Docker 评测 Pass@4 是 3/24 与 5/24。两份 Docker 训练 JSON 的 base eval 都是 null | 同一个 base 模型可以共享一次有哈希的独立评测。旧结果不能解释为有统计把握的质量提升。两模型要跑新种子和更长训练 |
| Exp.3 并发 | 32 核测 4 个 profile，64 核 rootless 只含 dayjs、axios。32 核 N=64 的 Docker 与 NodeLite 平均准备 3.256、0.528 秒，整批 wall 11.371、8.114 秒 | 平均单环境准备比约 6.17×，整批仅约 1.40×。分开报平均、尾部、整批 wall、有效吞吐，不可跨机器跨任务算加速 |
| Exp.4 W30 | 旧 CoW 三轮配对的 P0-R/P2-R 中位 437.197、277.492 秒。每轮对原参考为 29/30，六批彼此一致 30/30。另一个历史硬链接实验是 358.758→246.920 秒 | 一致、符合旧参考、测试全部通过分别计算。旧代理测试、旧 joint pilot、当前 CoW 三套数据有不同实现和机器，禁止相乘或拼成一次消融 |
| Exp.4 A2 | 默认 90 项由 30 条任务按批打乱后重复，seed 101/202/303。warm NodeLite 的独立文件只记录 seed 101。两边 `ok_cnt` 在调用后直接加一 | 重新保存 patch 返回码、断言、清理状态、三个种子的 warm 双端结果。另建 500 条独立任务流，保留 90 项复现实验 |
| Exp.5 隔离 | 历史 `exp5_isolation_suite.json` 有五项，rootless 脚本另有特定写入检查 | 每个后端逐项留可核验日志，不能把一个布尔值扩写成所有后端全套通过 |

**一个额外的泛化问题。** 找回的 W30 manifest 中 8 个 profile 的 `language` 全是 `javascript`，9 个安装根，包管理器只有 npm 与 Yarn。历史 64-profile inventory 为 JS 34、TS 30，npm 33、Yarn 17、pnpm 12、Bun 2，只有 audiobookshelf 标注两个安装根。分别核对上游语言标签和实际执行，优先补上真正的 TypeScript、pnpm、Bun 和异构布局。64 份存储计量不能替代 64 份可执行验证。

### 1.3 老代码的具体改造点

所有路径以固定快照的仓库根为基准。先复制行为测试，再改实现。文件行号会变，用函数名定位。

| 文件与入口 | 现状与修改要求 |
|---|---|
| `src/build_profile_catalog.py`、`inspect_profiles.py`、`pull_and_measure_docker_64.py` | 主要做发现、检查、拉取。补齐可重复导出器、版本锁与失败表，清除硬编码的路径、主机及任何对共享镜像的删除动作 |
| `src/nodelite_core.py` 的 `node_bin_for`、`pm_bin_for`、`build_env` | Node 按大版本选，未知值退回 18，npm 路径不保证命中指定版本。按实际可执行文件、二进制摘要和精确版本选。缺失显式报错。环境改为白名单，清理继承的凭据和用户 PM 设置 |
| `compute_profile_key`、`snap_non_nm`、`ViewStore.ensure_view` | 旧键截成 16 位十六进制，只取第一份存在的锁。快照忽略 symlink、删除与部分元数据。`extra_locks` 按源文件名注入，`ws_package-lock.json` 可能未落到 npm 识别的 `package-lock.json`。按第 7 节重构并验证实际被读取 |
| `ViewStore.get_ready`、`OverlaySandbox.start/exec/cleanup` | 旧版只查 manifest 存在，单飞限同一进程，旧目录可能被移除。`cp --reflink=auto` 会退化。单独的 PID namespace 不能证明完整隔离。清理必须验证挂载已消失再回收目录 |
| `src/setup_w30_and_isolation.py`、`run_bwrap_concurrency.py` | 部分脚本导入即建目录或跑负载，旧 bwrap 暴露主机根的只读视图。改成无副作用的库与显式 main，受限文件树。完整测试同时覆盖 privileged 和 rootless |
| `src/test_runner.py`、`exp5_eval_fidelity.py`、`exp5_llm_patch_fidelity.py` | 收敛为唯一的测试解析和判定库。解析失败不再返回可被误解的 `([],0)`。LLM 脚本原来读两个不存在的文件名，新实现显式接受四个仓库文件和新产物 |
| `src/nodelite_env_server.py` 的 `load_state/_create_one/_eval_one` | 禁用按 repo 短名覆盖多提交视图。用完整键查找，注册真实 planner，不能只读取预热目录。全局线程池为 64，压力实验需测有效在途数。服务与训练端现有 0.1 与 0.15 奖励逻辑统一 |
| `src/exp2_grpo_rl_a100.py` 的 `generate_batch/run_rollout_batch/grpo_update/main` | 目前是 HF generate、固定取模取题、每步循环更新。`rng` 没有用来决定采样序列。生成改为可核验的 vLLM，保存更新、同步、行为概率、原始轨迹与续训状态 |
| `exp3_concurrency_32c.py`、`exp4_w30_cow.py`、`exp4_panel_a2_scaled.py` | 使用公共 runner。禁止缺镜像时悄悄少跑项目。P2 等待 future 后的 `hit=True` 不代表到达时已命中。P0 旧等待值为 0 也不能解释为没有阻塞 |
| `src/generate_paper_figures*.py`、`paper/nodelite_icml2027.tex`、`paper/EXPERIMENT_BLUEPRINT_CN.md` | 图表改成从审计过的结果自动生成。旧蓝图中“预期”永不作为测量，图中案例需有逐条原始输出。旧论文把 RG 列成负结果和未来工作，整篇要随新实验重新核对 |

<a id="inputs"></a>

## 2. 恢复原始材料，建立可迁移的输入快照

### 2.1 可信起点和版本

下列是可直接读取的版本入口。只在本地引入需要的文件，保留出处和许可证。不要将整份外部仓库、模型权重或上游数据重新推入主仓库。

| 材料 | 固定入口 | 用法 |
|---|---|---|
| 本次主代码 | [c9194972ee070178a86b211f554364b541aa4eba](https://github.com/node-lite/nodelite-experiments/tree/c9194972ee070178a86b211f554364b541aa4eba) | 修改基准，旧 `data/`、`logs/`、`results/` 均只读保留 |
| 历史输入、pilot 和原始结果 | [node-lite/experiment_result @ eadaef53](https://github.com/node-lite/experiment_result/tree/eadaef5357ec2981aede6e609f80e4fafe03663f) | 附录 A 已锁定完整 SHA。包含主仓缺失的 W30 清单 |
| 依赖发现和缓存 | [node-lite/CTDP @ 93e64fc0](https://github.com/node-lite/CTDP/tree/93e64fc06dbeb13c0c16622735efa56c12548bd6) | 看 `src/nodelite_deps/{discovery,resolution,cas,adapters,toolchain}` 与 64 个项目 ID。单独衡量下载去重 |
| 调度与测量 | [node-lite/NodeLite-Schduler @ be8b8f50](https://github.com/node-lite/NodeLite-Schduler/tree/be8b8f5015cccb2d3f4c06098879f50b3b4b9b50) | 仓库名拼写确为 `Schduler`。读 `nodelite_bench/`、资源图规范、测量工具和导出器。校准数据在新机器重测 |
| SWE-smith 上游 | [SWE-bench/SWE-smith @ 9b74ac08](https://github.com/SWE-bench/SWE-smith/tree/9b74ac08118a85c39c356802f7961893af73e07f) | 对照 `swesmith/profiles/javascript.py`、`typescript.py` 和 `swesmith/harness/{eval,grading,valid}.py`。固定 profile 来源后核对镜像实际兼容性 |
| 数据 | [SWE-smith-js](https://huggingface.co/datasets/SWE-bench/SWE-smith-js) 和 [SWE-smith-ts](https://huggingface.co/datasets/SWE-bench/SWE-smith-ts) | 用可追溯 revision 获取所有所需 split。历史代码使用本地 `swe_smith_js.jsonl`、`swe_smith_ts.jsonl`。先锁 revision、行序与哈希，再统一转换 |

**历史归档的相对路径。** 以下位置均相对于 `experiment_result`，不要到主仓库里盲找。

- `20261127-CTDP-p6-fresh-state/input/` 下有 `profile_manifest.jsonl`、`task_order.json`、`task_manifest.jsonl`、`selected_tasks.json` 与 `precheck.json`。按 order 选取 30 条任务。selected 文件里有 36 个候选，不能把所有候选都跑成 W30。
- `phase1/ctdp/inventory.json` 有 64 个 profile，字段是 `dependency_roots`。W30 文件使用 `roots`。转换器保留原始记录，明确映射，禁止默认为单根。`phase1/ctdp/resolution.json` 仅提供依赖解析线索。
- `20261127-P2-RG-CostDB-joint-pilot/` 的 [run_joint.py](https://github.com/node-lite/experiment_result/blob/eadaef5357ec2981aede6e609f80e4fafe03663f/20261127-P2-RG-CostDB-joint-pilot/code/run_joint.py)、`joint_lib.py`、`inputs/reference_drift.json`、`analysis/table3_reuse.csv`、`analysis/table4_decisions.csv`、`calibration/costdb.json` 与 `raw/` 用于理解旧算法和复查归因。J2 在记录里写死 `hit=False`，J3 使用独立派发器，没有消费 J2 的对象。旧结果无法回答细粒度复用和真正联合调度的效果。
- `20261126-components-speedup-test/analysis/scheduler_results.csv` 保留了容量为 2 的 C0–C4。C3 同 profile 优先曾用约 270.37 秒，C4 约 277.27 秒，两者都只安装 8 次。**新算法必须直接对比 C3**。只和 FIFO 比不足以归因。
- `20261127-CTDP-p6-fresh-state/code/run_clean.py`、`20261127-CTDP-p7-per-profile/code/run_p7.py`、`20261127-CTDP-p8-one-pass/code/{run_p8,proxy_registry}.py` 提供旧 provider 语义。旧硬链接实现只用于考证，不直接作为新沙箱。

### 2.2 W30 环境恢复清单

下表是历史输入配置。正式保真对照以逐个镜像内实测的 Node、PM 和系统库版本为依据，记录与旧配置的差值。短 SHA 只用于识别，checkout 使用附录导出的完整 commit。

| profile | commit 前缀 | 历史安装动作 | 运行器与检查 |
|---|---|---|---|
| dayjs | `c8a26460` | npm install | Jest，记录 TZ、ICU、tzdata 与 DST |
| axios | `ef36347f` | npm install | Mocha，重点复核 HTTP、fetch、Blob、代理和网络 |
| redux-saga | `a4ace10d` | Yarn 1.22.22 install --frozen-lockfile | Jest，检查 workspace 软链接 |
| emotion | `b882bcba` | Yarn 3.2.3 install | Jest，检查 linker、install-state、插件与仓库配置 |
| async | `23dbf76a` | npm install | Mocha，排查文件选择、零测试 |
| pdfkit | `d0108157` | Yarn 4.10.3 install | Jest，检查字体、二进制与生成物 |
| audiobookshelf | `626596b1` | 根 npm ci，随后在 client 执行 npm ci 和 npm run generate | Mocha，多根及生成文件。分开记录 install 和 generate 依赖 |
| ws | `726c3732` | npm install，源码没有随附锁 | Mocha，显式管理补充锁及 npmrc |

**ws 的专项处理。** [历史锁的来源记录](https://github.com/node-lite/experiment_result/blob/eadaef5357ec2981aede6e609f80e4fafe03663f/20261126-CTDP-p6-view-reuse/input/lockfile_provenance.jsonl) 给出 npm 10.9.8 和 SHA-256 `3cfce1d3360d443b2bb3078f7b3eda107b7749b98d2dba3271c1253b7d484e51`。这条记录属于旧实验，不能直接假定 CoW 机器使用相同字节。先校验授权副本或归档里的候选锁。若找不到同哈希锁，在隔离的准备区按锁定的 Node/npm、registry 快照和参数一次性解析，保留实际文件与 sha256，标记 `portable-new-lock`。将它以 `package-lock.json` 放入临时构建根，检查 `npm config get package-lock` 及解析结果，所有对照使用同一份。禁止假冒旧锁或每种方法自行解新版本。

### 2.3 落到新机器的统一布局

| 路径 | 必有内容 |
|---|---|
| `$NL_WORK/inputs/w30/` | 附录 A 导出的四个文件和 `inventory.json`，只读 |
| `$NL_WORK/inputs/datasets/` | 原始 snapshot、revision、split、转换后的 JS/TS JSONL、逐行 ID 与哈希索引 |
| `$NL_WORK/inputs/sources/<repo>/<commit>/` | 精确 HEAD 的干净源树，检查 submodule、LFS、symlink 和本地补丁。任务看不到上层 Git 历史 |
| `$NL_WORK/inputs/locks/`、`toolchains/`、`images/` | 真实锁、工具版本、内容摘要、镜像 digest、镜像内环境指纹、镜像来源和许可 |
| `$NL_WORK/inputs/frozen/<protocol_id>/` | split、队列、patch hash、测试计划、参考状态、arrival、资源预算、方法矩阵、随机种子与签名清单 |
| `$NL_WORK/calibration/`、`registry/` | 校准原始轨迹及 CostDB 版本，作业登记及全局租约。校准与正式运行独立 |
| `$NL_WORK/runs/<run_id>/attempt-<n>/` | 本次私有 cache、staging、rollouts、事件与结果。跨方法不共用可写 cache |
| `$NL_WORK/checkpoints/`、`reports/`、`repro/` | 模型状态、聚合结果和复现包，按实验版本隔离。大文件留在获准的持久盘 |

**所有路径都从一次解析的配置传递。** 不依赖 `/data/nodelite`、`/data/tmp`、原作者 home、旧 IP、旧集群、旧端口或目录软链接。禁止让旧 `sys.path.insert` 偷偷覆盖本地模块。记录实际 import 路径，确保 CPU 服务和 GPU 训练器读的是同一份代码与协议。

## 3. 主机探测、容量规划与工程改造

### 3.1 只读检查

先运行下面的只读命令。保留原始结果于受控目录，公开版本做脱敏。不要向仓库提交用户名称、私有挂载、主机名、GPU 序列号或环境变量全集。

```bash
mkdir -p "$NL_WORK/audit"
{
  date -u
  uname -srmo
  python3 --version
  git --version
  lscpu
  free -h
  df -h "$NL_WORK"
  df -i "$NL_WORK"
  findmnt -T "$NL_WORK" -o FSTYPE,OPTIONS
  ulimit -Sn
  ulimit -Hn
  for f in cpu.max memory.max pids.max cpuset.cpus.effective; do
    if test -r "/sys/fs/cgroup/$f"; then printf '%s ' "$f"; cat "/sys/fs/cgroup/$f"; fi
  done
  for tool in node npm pnpm yarn bun docker podman bwrap fuse-overlayfs nvidia-smi; do
    command -v "$tool" || true
  done
  nvidia-smi --query-gpu=index,name,memory.total,driver_version --format=csv || true
  docker version --format '{{.Server.Version}}' || true
  podman info --format '{{.Host.Security.Rootless}} {{.Store.GraphDriverName}}' || true
  bwrap --help 2>&1 | grep -E 'overlay|unshare' || true
} > "$NL_WORK/audit/host-private.txt" 2>&1
```

另做小型 capability probe，只在专用工作区使用合成文件。真实测试普通复制、`cp -a --reflink=always`、OverlayFS、rootless bwrap overlay、rootless Podman，检查改写后源哈希不变，记录后台驱动、userns、subuid/subgid、cgroup、可用 inode、磁盘吞吐和清理效果。不要仅凭软件存在判断能用。缺少功能则转向已有许可的其他节点，或写 `UNSUPPORTED` 和确切原因，不自行改主机策略。

### 3.2 如何用好更强的 CPU 与 GPU

- 先读取实际分配的核心、内存、GPU、配额、网络、最大 walltime。优先把高 I/O 沙箱与工作树放本地 SSD/NVMe，快照、日志和 checkpoint 异步同步至持久盘。避免在慢共享盘上比较某一组与其他本地盘组。
- **资源分工。** CPU 节点跑镜像与数据恢复、沙箱、执行器、回放和评测。GPU 负责 trainer、rollout engine 及只读评测。单机也可，需隔离 CPU 核和 I/O。多 GPU 可让 trainer 与 vLLM 用不相交卡组，或经验证后共置。所有比较维持相同卡型、卡数、并行度、网络拓扑和 CPU 配额。
- 首先测空 RPC RTT、批请求开销、空 session、固定命令、完整测试的 p50/p95。把网络延迟分开报告。单机/跨机、特权/rootless、XFS/ext4 等结果各自成组。
- **资源预算来自 pilot。** 取不同 profile 的实测 disk peak、inode peak、FD、RSS、进程数及显存峰值，按最重并发组合加至少 20% 余量作为初始保护值。为缓存保留、staging、解压临时树、upper、日志和 checkpoint 同时计费。大并发先 1→8→16→32→64→128→256 逐层试，资源不足时不能挤占其他用户。分开记录实际提交数、就绪数、同时执行数与队列深度。
- **先估时后排队。** 用短跑测得的每一步墙钟乘以步数、每组 GPU 数、种子数和方法数，另加评测/同步/预热/失败重试的实测成本。把 CPU-hours、GPU-hours、峰值盘、预计排队时间写入 `budget.json`。使用现有配额持续跑，若超出则分期，不主动购买或使用他人资源。
- 环境隔离为 control/CPU、trainer、rollout、外部 harness 四类依赖环境。旧代码含 Python 3.12 才支持的同引号嵌套 f-string，优先 3.12，或改写并在支持的版本上验证。锁定 Python、PyTorch、CUDA、vLLM、Transformers、PEFT、tokenizer、FastAPI、Pydantic、Uvicorn、Node/PM、内核与文件系统版本。先跑 `pip check`、`python3 -m compileall -q src`，再运行无副作用的单元测试。不要把旧模块顶层代码作为环境检查调用。

### 3.3 代码组织建议与接口约束

保持主仓已有 Exp.1–5 可追溯。建议新增 `src/nodelite/`、`tools/nl.py`、`configs/`、`tests/`、`analysis/` 和 `docs/handoff/`。以下均为**待实现**。若新 HEAD 已有等价模块，复用并在 `docs/handoff/MAP.md` 写出映射。

| 模块 | 入口和不可违反的约束 |
|---|---|
| `config.py`、`catalog.py` | `resolve_config`、`freeze_inputs`、`validate_ids`。给定同一 revision 生成相同有序清单。校验未知字段，拒绝路径越界 |
| `backends/` | 一个接口提供 `probe → prepare → create → exec/edit → evaluate → close → verify_clean`。每步返回状态、资源、起止时钟、错误码。建立失败也要回收 |
| `verifier/` | 独立 reference adapter、统一目标解析器、断言状态和 reward 计算。官方与目标子集分别标注，所有后端调用一致的评分版本 |
| `graph/`、`store/` | `build_graph → plan → acquire → materialize → validate → publish → pin → release → evict`。每个运行实例都有命名空间和真实对象引用 |
| `scheduling/` | `dispatcher`、`costdb`、`policies`、`simulator`。共用同一个执行器，策略仅返回有理由的计划。决策日志可离线重算 |
| `training/` | sampling、policy sync、trajectory、advantage、update、官方评估、checkpoint、小型一致性测试。不要让 sandbox 方法切换更改训练算法 |
| `telemetry/`、`analysis/` | 追加写事件、逐条审计、配对统计、结果汇总、生成 TeX/图表、数字回查、产物验证 |

## 4. 工作负载与防泄漏划分

### 4.1 主数据流水线

1. 先清点数据集实际 revision、配置、split、字段、缺失值和每个镜像的任务数。保存原始行号与序列哈希。规范化 `instance_id, repo, commit, image_name, image_digest, problem_statement, patch, FAIL_TO_PASS, PASS_TO_PASS` 以及测试和环境元数据。兼容数组和 JSON 字符串，谨慎解析，不执行数据中的表达式。
2. 对每个镜像取不可变 digest，记录平台、工作目录、真实测试入口、Node、`process.versions`、PM 名和版本、libc、区域、TZ、Git 基础状态和锁。核对官方 task 分支与在源码上应用 bug patch 后的文件树是否等价，避免重复打 bug。保留 revision 不一致清单。不能用今天的新数据强凑 11,105。
3. 把 profiles 标为 `discovered / source_ready / image_ready / native_built / tests_valid / rl_eligible`。每个阶段都报通过数与原因。历史 64 份全走发现、构建与参考验证，按项目、语言、PM、根数、native addon、workspace、外部服务分层。真正需要容器的任务保留在 fallback 和覆盖率分母。
4. **在任何方法性能比较之前**锁定任务清单和测试命令。先由独立官方环境验证基础状态及任务可评估性。不能用 NodeLite 是否已运行成功过滤样本，也不能挑图命中高的任务替换自然分布。对存在不同测试策略的任务写清预注册规则。
5. 建两套清单。`reference_eligible` 仅由上游与独立参考确定，作为覆盖率分母。`common_executable` 是各方法可对齐的配对子集，用于解释性能。另报全请求结果，包含真实 fallback、重试、失败和被拒绝的请求。主表不得只展示第二套。

### 4.2 工作负载注册表

| 名称 | 生成方法 | 用途与禁止事项 |
|---|---|---|
| W30 | 锁定原始 30 个 ID 和顺序，8 个 profile，9 个根 | 复现 P0-R/P2-R，保留低共享的自然对照。单队列重复不能冒充独立到达 |
| W90-replay | `random.Random(seed)`，逐轮复制 W30、shuffle、拼到 90，seed 101/202/303。按旧脚本核对顺序哈希 | 重现 A2，30 个独立任务、90 次请求。另补暖态三 seed |
| W500-natural | 官方参考合格的未用于校准的样本，去重后按冻结的真实任务分布抽取 500 个不同 ID，固定集合后做 5 个到达排列。若有真实到达日志再单列原顺序 | 作为主要 CPU 实验。记录每个实际 profile、语言、PM 比例和重复使用次数。随机置换不称生产流量 |
| W500-stratified | 另取覆盖尽可能多 profile 的清单，先分配每个合格 profile 一个，再按任务数分配余量。对稀少 TS、pnpm、Bun 单列 | 泛化与尾部，报告和 natural 的样本重叠。少于 500 时用真实 N 命名并说明缺口 |
| Wpair | 两个真实提交、整套键不同、至少一个兼容子对象可独立消费。另有反向、失效和全不兼容对照 | 检查机制。真实项目提交对与 benchmark 内真实任务对分开 |
| Wmulti | 归档真实 benchmark 的同仓多提交任务，另按项目历史生成连续提交队列。记录搜索范围和全部拒绝原因 | 图和联合调度的核心工作负载，单独展示自然与机制压力分布 |
| Wstream | 固定有时间戳的任务到达序列，冻结 arrival、截止期和可见窗口 | 有限信息在线派发，不向任何方法透露尚未到达的任务 |
| Wtrace | 从真实训练/评测导出的固定多轮动作和状态，见第 10 节 | 排除生成随机性。只汇报回放指标 |
| Wtrain / Wdev / Wtest | 训练、开发、独立最终质量评估。另建 Wtest-repo 检查未见仓库 | 模型参数、调度超参、基线选择都不能利用最终评测 |
| Wpoly / Wmsb | 两个独立 benchmark 的 JS 和 TS 任务 | 跨 benchmark 验证。外部测试保留原语义，禁止转作训练或调参 |

### 4.3 训练集不能只循环原 74 题

- 保留 `legacy-74-24`，只用于检查旧行为。在完整 JS/TS 池重建 v2 split，建议首选 train ≥1,600、dev ≥200、test ≥500 个唯一实例，另设未见仓库测试。数量是计划值，不能跳过参考资格、依赖支持或功效估算。先统计资源与有效数，再冻结实际 split。
- 先隔离外部测试和跨仓库 holdout，规范化 owner/repo 别名、fork、提交和路径。检查相同 instance、bug patch、逆补丁、问题描述近重复、相同文件位置和生成模板。把同一底层 bug 的改写归为一组后再分配。保留去重报告和 split 间交集断言。按仓隔离与同仓不同任务分别报告。
- 模型输入有两档。`legacy-localized` 对齐旧版，已提供失败文件、F2P 信息和由 bug patch 选出的源码片段，须标注为定位辅助任务。`issue-only` 只提供问题和允许观察的工作区，模型自己查看代码和运行允许的测试。正式主结果优先 issue-only，另报定位辅助结果。不能把合成 bug 的已知修改文件、gold 解法、隐藏评测或失败答案泄露给 issue-only 模型。
- 旧服务在本地提交干净版本再提交 bug，容器还可能保留其他分支。为模型构造**只含 buggy 快照**的等价工作区，不暴露 clean parent、其他 ref、git object、远端凭据或原始 patch。评分器在独立进程持有参考。两端执行完全相同的信息限制，调试时做可见文件与历史清单比对。
- 训练种子决定分组、题序、采样和初始化。每步的任务 ID、组索引、候选索引、策略版本、随机数派生方案提前写入 schedule。环境重排只影响已分配任务的执行，不改变本步样本、权重及后续 curriculum。
- 校准、方法选择、计时 pilot 和最终质量评估分别锁清单。新建 test 不使用已经靠结果排查过的历史困难样例作为唯一证据。E5 历史回归与新盲测单独成表。

### 4.4 两个外部 benchmark 都要做

| 来源 | 代码入口 | 正式计划 |
|---|---|---|
| [SWE-PolyBench 固定源码](https://github.com/amazon-science/SWE-PolyBench/tree/87ffc60c120693683954d5cb45406b260c33de11) | `src/poly_bench_evaluation/run_evaluation.py`、`scoring.py`、JS/TS parsers、各实例 Dockerfile | 优先 Verified 中全部 JS/TS。再从完整 split 查找自然多提交对，去掉和 Verified 的重复项并分表 |
| [Multi-SWE-bench 固定源码](https://github.com/multi-swe-bench/multi-swe-bench/tree/24f493f8a103e72312ded4f6b9c89f081d69cb09) | `multi_swe_bench/harness/run_evaluation.py`、`repos/javascript/`、`repos/typescript/` 或该版本实际别名、实例与报告类 | 枚举锁定版本的全部 JS/TS。原生回放所有可运行任务，保留依赖服务、缺失镜像和不支持原因 |

每套先各语言 5 题 smoke，再做全量环境清点与参考重放。按原协议构造未修复、官方 gold/test patch 和真实预测三个状态。**不能把 SWE-smith 的注入 bug 流程直接套给真实 PR。** 先检查 base SHA、test patch 应用顺序、构建脚本、测试命令和官方标准。每套至少计划 100 个不同实例的冻结模型预测，语言均衡并按仓分层，可用少于 100 时测全量。冻结模型、prompt、采样和可见信息。Docker、最强可用 CoW 对照、P2、F11 对同一输入做保真、时间和回退测试。F00–F11 在有可验证机会的外部流量上重复。输出所有 ID、覆盖、排除、FP/FN、任务耗时、共享机会、实际命中、吞吐和 CI。没有自然重叠也要报零。

<a id="v2-data"></a>

### 4.5 V2 必做的数据发现清单

**执行顺序。** 在运行任何正式性能对比之前，枚举下面所有入口的可用配置和候选数量。将每个数据版本、分片、许可、训练用途、镜像与测试协议逐一登记。数据页提供发现入口，代码 SHA 帮助定位实现。代码版本、数据 revision、镜像 digest 与环境锁必须分别冻结。数据集名称里有 “RL” 或切分叫 “train” 仍需核对具体条目。存在语言适配代码也不能据此推断有多少可用任务。

| 来源与建议入口 | 候选任务和要尝试的工作负载 | 允许用途及独立参考 |
|---|---|---|
| [SWE-smith 集合](https://huggingface.co/collections/SWE-bench/swe-smith) 的 [JS](https://huggingface.co/datasets/SWE-bench/SWE-smith-js)、[TS](https://huggingface.co/datasets/SWE-bench/SWE-smith-ts) | 原 64 份、完整 JS/TS 池、多根、workspace 与多种 PM。观察同仓不同题是否实际只共享整套环境 | 保留原划分规则及全部历史复现。不要把同一注入源的变体当成独立提交 |
| 同系列的 [Python](https://huggingface.co/datasets/SWE-bench/SWE-smith-py)、[Java](https://huggingface.co/datasets/SWE-bench/SWE-smith-java)、[Go](https://huggingface.co/datasets/SWE-bench/SWE-smith-go)、[Rust](https://huggingface.co/datasets/SWE-bench/SWE-smith-rs)、[C++](https://huggingface.co/datasets/SWE-bench/SWE-smith-cpp) | 每种语言单独拉清单、核实并运行。找多模块、多根、原生扩展、编译开销差异、同库多题及多个基础提交 | 训练候选，先隔离外部测试与独立 holdout。用 [SWE-smith 固定版本](https://github.com/SWE-bench/SWE-smith/tree/9b74ac08118a85c39c356802f7961893af73e07f) 的 `swesmith/profiles/`、`harness/eval.py`、`harness/grading.py` 核对注入与评分 |
| [Multi-SWE-RL](https://huggingface.co/datasets/ByteDance-Seed/Multi-SWE-RL) | 独立清点所锁版本里真实可得的语言、仓库、base commit 数和镜像。优先查找同仓多提交修复流 | 第二个训练候选来源。逐项核对与下述评测集的来源重合、实际字段及官方构建方法。若网页预览失败，查文件清单和分片格式，保留错误与可读取比例 |
| [SWE-bench Verified](https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified) | Python 真实 issue，按仓与 base commit 枚举离散版本、依赖变化、扩展模块 | 只作独立评测。按 [SWE-bench harness](https://github.com/SWE-bench/SWE-bench/tree/02e7a74ffd0b707aab73d203fe87bdc7c76afc8e) 的 `swebench/harness/run_evaluation.py` 锁定完整评分路径 |
| [SWE-bench Multilingual](https://huggingface.co/datasets/SWE-bench/SWE-bench_Multilingual) 与[项目清单](https://www.swebench.com/multilingual) | 分语言核实 Go、Rust、Java、C++ 等项目，和 JS/TS 子集共用实验框架。按真实项目与模块区分环境 | 独立评测。冻结真实存在的语言及原生 harness，报告与其他套件重合的实例/仓库，另给去重统计 |
| [SWE-PolyBench Verified](https://huggingface.co/datasets/AmazonScience/SWE-PolyBench_Verified) 与[完整集](https://huggingface.co/datasets/AmazonScience/SWE-PolyBench) | 在第 4.4 节之外扩至 Python、Java。比较同一套 harness 下的生态差异 | 只作独立评测。Verified 和完整集去重，保留原 ID 与协议，分开报告 |
| [Multi-SWE-bench](https://huggingface.co/datasets/ByteDance-Seed/Multi-SWE-bench) | 在 JS/TS 之外检查 Java、Go、Rust、C 和 C++。将构建型任务与主要花时间在测试的任务分层 | 只作独立评测。第 4.4 节同一源码下看 `repos/java/`、`golang/`、`rust/`、`c/`、`cpp/` 以及各实例运行配置 |
| 上游 Git 历史、可获准读取的 [CI workflow runs](https://docs.github.com/en/rest/actions/workflow-runs)、本项目真实 rollout 日志 | 多提交连续测试、多个 PR 的合并队列、monorepo 模块切换、真实训练 step。优先采用确有时间戳与先后依赖的记录 | Git 序列用来验证构建/复用机制。CI 必须保留作业依赖、事件时间和矩阵。只有确有题面、合法切分与可用独立评分的样本才能进 RL |

**扫描与执行都要做。** JS/TS 的两个原始外部 benchmark 仍按第 4.4 节逐项完成。对每个新增来源的每种目标语言，先枚举元数据，再抽 5 个不同任务做独立参考 smoke，尽量来自不同仓库，少于 5 个测全量。开发、修复与演练优先用非测试材料。对于正式外部题，预检仅由独立评测流程检查基础镜像和参考协议，结果对训练与调参封存。若需要针对某题人工调试，把已看过的题与同源近重复转入审计清单，并补充独立盲测。

**正式覆盖目标。** 在原 JS/TS 之外，至少开展 Python、Java/JVM 和 Go/Rust/C/C++ 中一种编译生态的完整实验，覆盖至少两个独立外部 benchmark 家族。Go、Rust、C、C++ 其余入口也须实际尝试、登记资格与阻碍。有更多可运行生态时继续扩展。每种选入主实验的非 JS/TS 生态争取 ≥3 个独立仓库、≥2 条多提交序列。每个外部评测家族目标 100 个不同非 JS/TS 实例的真实模型预测，按语言和仓库分层，不足则用全量。只覆盖一个仓库时明确写成个案。目标数在开跑前冻结，缺口保留真实原因。

### 4.6 先定义什么是“真实”，再开始找协同

| 队列 ID | 怎样构造 | 能回答的问题与报告边界 |
|---|---|---|
| `X-live` | 记录真实训练器释放的 step/group、真实 CI 请求或获准使用的任务服务历史。保存相对到达时刻、可见窗口、依赖、取消、重试、资源竞争及并列顺序 | 实测或原时序回放。可用于自然机会与关键等待，注明流量来源。训练必须区分线上实跑与日志回放 |
| `X-natural` | 在锁定测试或开发任务母体里按来源和仓库保留自然频次，不重复复制任务。没有原始到达时间时，固定 5 个种子置换或按预注册规则切批 | 真实任务的代表性抽样。能说明该数据分布上的效果，不能称为生产到达流量 |
| `X-history` | 按项目默认分支 first-parent 或真实 PR 合并顺序选连续可复原提交，对各自测试配置做干净重建和增量运行 | 真实版本演化。缺少作业释放时间时叫提交序列回放。Git 时间本身不能证明 CI 并发 |
| `X-opportunity` | 从独立真实任务中按第 4.7 节的先验结构条件取较高机会窗口。保留窗口内原顺序，不复制相同任务凑命中 | 机制验证。展示潜在受益场景及其占整个母体的比例，单表报告 |
| `X-low` | 同来源取低共享、全暖、窗口内无选择、测试远长于准备或低到达率的真实对照，尽量匹配任务数和仓库规模 | 检验额外图开销、无预准备空间及可能减速的边界。自然没有这类窗口时，构造压力样例并单列 |
| `X-mixed` | 首选已观察到的真实多语言批次。若没有，按冻结比例将真实语言队列交错，保留各队列内部顺序和依赖 | 测同一 CPU、磁盘、带宽和缓存预算中的竞争。构造混合流一律注明构造方式，不等同于自然混合 |
| `X-train` | 仅来自通过资格和去重的训练池。保留实际释放时刻、optimizer step、group、动作及策略版本 | 真正检验组合能否影响 GRPO。回放使用 `X-trace`，不合并统计 |

**语义要分清。** 跨数据集、跨语言适用性、混合队列调度、跨语言二进制复用是四种不同的主张。即使不同语言间没有一个相同的可共享二进制，系统仍可通过各生态内部的安全复用和共同的资源调度改善混合队列。若主张跨语言直接共享，必须给出实际共同依赖、输入闭包、消费者及等价性证据。相同名称、版本字符串、工具链目录或宿主页缓存均不够。

### 4.7 工作负载发现算法与停止规则

**先登记，后筛选，再盲测。** 建立 `inputs/discovery.lock.json`，写入候选全集、检索截止点、仓库排序、每轮上限、训练资格、抽样种子、窗口宽度、测量单位与停止规则。以来源、仓库家族和底层 issue 为键做跨数据集去重。开发仓与确认仓优先完全分离。只有历史切分可用时按时间前后切分，相邻或衍生提交按簇隔离。同仓外推和未见仓外推分别报告。先排除最终测试及其近重复，再对开发数据建 CostDB。

1. **普查。** 每个数据源依次统计原始任务、唯一任务、可定位 commit、独立参考有效、具有多个不同环境键、具有相同候选对象、存在可提前时间、存在调度分歧机会的数量。每个阶段保留上一步分母及原始总分母。按 `source × revision × split × ecosystem × repo × ref_kind` 输出，不只报已支持的集合。
2. **取连续窗口。** 首轮对每个目标非 JS/TS 生态按预注册的仓库排序，取前 5 个具有可读历史和测试配方的开发仓库，每仓最多 50 个连续 first-parent 提交。保存起止 SHA、全部中间项及跳过原因。默认宽度 16，非重叠切窗，尾窗另记。自然 step 以实际 step 为界，禁止拼凑未来任务。W=1/4/64 只作敏感性分析。
3. **定义三个先验标志。** 对一个窗口中的同一候选依赖链检查 `A_possible`、`R_possible`、`S_possible`。A 表示需求在使用前已合法释放，参考流程估计有可重叠工作。R 表示至少两个不同 task、不同完整 profile 共享通过静态兼容检查的 L2/L3 候选对象。S 表示存在至少两个合法动作，资源不足以立即全做，且共享受益任务、预计代价或最晚需要时刻有差异。使用静态数据及独立 dev 估计。没有时间信息时标 `unknown`，不能自动判真。未知与确认无机会分开。
4. **要求同一条链成立。** 记录对象 `r`、受益任务集合 `U`、释放时刻 `t` 和与 `r` 争用工位的动作 `v`。只有相同可见窗口下 `r` 可提前构建、可被 U 跨 profile 消费，且在 t 有合法竞争时，才标作 `joint_possible`。分别统计 A/R/S 比例、简单交集和共享同一对象的交集。候选机会不等于命中。不得用 F11 的时间、命中结果、奖励、gold 或正式测试收益做筛选。
5. **形成三套独立清单。** 保留完整自然样本。对满足同链条件的窗口，按冻结哈希顺序选机制样本。再取低机会对照，尽量匹配来源、任务数、仓库大小和初始状态。无可用匹配时写明。对每个样本保存 `included_by` 与 `selection_probability`，确定性个案标 `case_only`。注明面板交集，避免把同一批任务当成多份独立证据。
6. **按机会不足扩展。** 若某生态首轮不足 2 个独立项目或 3 个可核验同链候选窗口，继续按冻结顺序扩至总计最多 10 个开发仓、每仓最多 100 个连续提交，再取其他数据源、真实 CI 与可训练的多提交流。已有项目在原时间段向前延伸，不反复挑有利时段。每轮完成即登记未命中的原因。后续按相同规则在预留仓/时间段确认。已知示例及调过参数的开发仓不当作独立确认。
7. **锁定并停止。** 达到预定覆盖量或达到事先注册的搜索边界即结束该轮，保留全量分母。耗尽仍有缺口时，给出可证伪的原因，例如整套键已足够、只有下载共享、操作均被原生缓存消除、没有合法提前窗口或 CPU 不竞争。若新假设值得继续，先登记新的发现轮和独立确认集。不得在已经看过的正式结果上反复换任务直到 F11 胜出。

**按证据解释结果。** 自然分布不出现协同时，照常执行主表并报告机会率。若只有真实提交的结构化子集存在协同，按其实际占比限定结论。若只有人为构造队列能触发，论文中把它放入敏感性与机制验证，明确缺少自然分布证据。

### 4.8 数据与机会证据的最小接口

| 产物，路径相对 `$NL_WORK` | 应能从哪一行追到哪一行 |
|---|---|
| `inputs/sources.lock.jsonl` | 数据来源、revision、分片 SHA-256、split、用途、许可状态、上游 harness SHA、镜像 digest、取得方式和失败记录 |
| `inputs/instances.parquet` | 全局 ID、原 ID、规范仓库、fork 家族、base tree、模块、生态、环境键、issue/补丁簇、时间、可用性、排除原因与独立参考 ID |
| `audit/leakage.csv` | 各 split 的 ID、仓库、commit、patch/逆补丁与近重复交集，处理方法与复查人或检查程序版本 |
| `inputs/windows.lock.jsonl` | 窗口来源、时间真实性、原序号、可见性、冻结 seed、初态、合法动作、可调度容量、选择依据、母体和确认集标志 |
| `audit/opportunities.parquet` | window、producer、consumer、完整键差异、candidate key、拒绝字段、A/R/S 及未知原因、同链对象、预测成本版本、候选动作 ID |
| `reports/discovery_funnel.csv`、`reports/negative_cases.md` | 每层任务数、候选窗口数、兼容率、实际消费率、代表性、未运行数及停搜原因。将自然分布与机制分布分开 |

把可以访问解答与隐藏测试的独立参考索引封存在评分端。调度器读取的 manifest 只投影已释放的任务 ID、环境与预算元数据。拆分后做反向检查，确认 scheduler、worker、模型上下文和可读目录都拿不到 gold、未来动作或测试通过标签。

<a id="fidelity"></a>

## 5. P0 评测与 reward 修复

### 5.1 恢复旧 120 题，逐条消除历史异常

执行两个不同的 pass。`legacy-replay` 解释历史数据，`corrected-v2` 在同一任务上给出修复结果。二者保留各自的命令、环境、测试计划、原始输出和失败码。

1. 优先搜索旧 `selected_exp5`、未截断原始任务与对应输出。有则逐行校验和导入。已知主仓库 `verified split ∪ disagreements` 得到 114 个唯一 ID。按每仓 15 个目标，仍缺 async 4 个、dayjs 1 个、emotion 1 个。已知 114 项全部锁定。
2. 在归档源码和数据 revision 上复刻旧 `find_test_files_for_repo → map_task_to_test_files → extract_patch_files`。按 JS 再 TS 原始行序，W30 提前、其余按排序后的 repo 顺序使用同一 `random.Random(42)` 打乱，各取前 15。记录 `PYTHONHASHSEED` 和候选同长的 tie-break。[历史日志](https://github.com/node-lite/nodelite-experiments/blob/c9194972ee070178a86b211f554364b541aa4eba/logs/server_32c/exp5_eval_fidelity.log)的映射候选为 async 233、audiobookshelf 45、axios 130、dayjs 99、emotion 98、pdfkit 404、redux-saga 153、ws 131。逐仓核对。
3. 复刻旧筛选与 `Random(2027)` 划分进行交叉检查。若不能找回 6 个原 ID 的独立证明，标为 `reconstructed`，报告 114 个已知和 6 个待确认的分层结果。优先用官方源还原，保留完整候选清单。不得为了对上旧数字枚举结果挑题。仍有缺口时另建明确标注的等规模新队列，继续执行，不宣称原始 240 对全复现。
4. 干净 reference 上对每项运行 buggy 与 golden。旧 SWE-smith 代码中 golden 为未注入 bug 的干净提交。对 candidate 先构造 buggy，再应用修复补丁。每步验证起点树、patch 退出码、终点树、测试是否真实执行和执行的精确断言集合。官方 harness 若切换到预置 bug 分支，禁止再注入一次。
5. 保存 240 对的完整记录，禁止 `[:30]` 截断。输出 `historical_recovery.csv`、`missing_ids.json`、`discordance_ledger.jsonl` 和逐例证据目录。区分同一实例的两种状态，按 ID、状态、预测字节和重复编号配对，不按完成顺序 zip。

### 5.2 有明确线索的优先处理表

| 实例后缀与状态 | 线索 | 控制实验和退出条件 |
|---|---|---|
| axios `t563ha17`、`swxldldq`，golden | `test/unit/adapters/http.js`，旧记录 Docker 113 pass，NodeLite 14 pass | 取镜像内真实 Node/ABI、fetch/Blob/DNS 能力、PM 树、代理与网络策略。逐一替换单个因素，再复测其组合。不能仅凭大版本宣布根因 |
| axios `d9wp7rb3`，golden | fetch、http 和一条 regression 文件，旧记录 132 vs 16 pass | 核对完整文件列表、顺序、超时、HTTP 本地服务与依赖解析。保存各自原始断言，修复后重新跑完整 axios |
| dayjs `yuewbuu5`，buggy | `test/timezone.test.js` 的 Add Time days 与 Diff 两项 DST | 实测容器默认 TZ、tzdata、locale 和 ICU。受控比较原状态、UTC、受 DST 影响时区。若两端对齐后 buggy 仍通过，说明任务区分度不足，不能将其列作有效 bug |
| axios `mjf5cz7g`，W30 | 原始参考 102 个失败，旧 joint pilot 改为 14，主仓 CoW 第 3 轮两方法各 3 个失败 | 固定网络模式与参考时间，统计各环境失败集合。检查上游服务、代理配置、断言与超时。事后重定的参考不作为独立真值 |
| E5 其余异常 | 两端各计 32。按仓为 async 3、audiobookshelf 5、axios 16、emotion 1、ws 7 | 逐条确认是否无测试、runner 崩溃、JSON 混入日志、文件定位错、补丁失败或真实环境问题。计数相同不能代替逐条配对 |
| 65 条旧预测中的双方异常 | 3B 后缀 `zzmbphiq/xcuqxp1w/63f0sbfq/pmek8ib1/dletfxfy/4vv4jbja`，7B 后缀 `wljssx9z/olg7yj1o` | 用附录 A 找全 instance，因旧表无 patch 摘要，重放同模型同 ID 的所有候选。不得推断某一个预测就是原异常 |

每条争议先保留原配置复测，再一次只改一个因素，最后在修复配置下至少做 **3 次独立干净重建**。不稳定者扩为 5 次成对随机顺序复测，列出每次结果。区分参考自身不稳定、输入恢复差异、环境差异、任务缺陷、解析错误、实现错误、权限和外部依赖。使用隔离的确定性服务替身时，两端使用同一 fixture，单列 modified protocol，保留原生结果。严禁禁用失败测试、改期望、延后选样或拿 NodeLite 输出覆盖参考。

### 5.3 一个评测器，三种语义

- `official` 用锁定的上游 harness、原始实例和完整测试要求产生 reference。对 SWE-smith 保存实际 `f2p_only` 参数与日志 parser 版本，主结果优先完整协议。核对官方是否支持数据 revision，不能独立跑通时明确记 `official_unavailable`，继续测冻结的自定义对照。
- `targeted` 用相同的受控 Mocha/Jest 等子集，对比两端状态，服务快速反馈。标为 “official image + custom targeted runner”。使用官方镜像并不自动成为官方评测。统计 targeted 相对 official 的偏差，不能只看两个共用自制 parser 的后端一致。
- `training_reward` 是训练约定。返回 `raw_verdict`、`resolved`、`reward`、`valid`、`reason` 和 `grader_version`。训练、离线补丁和服务调用同一实现，旧 0.1/0.15 冲突消除。模型不能修改评分器、测试计划或参考状态。

**建议统一状态。** `PASS / TEST_FAIL / INVALID_PATCH / APPLY_ERROR / NO_TESTS / MISSING_REQUIRED / PARSE_ERROR / TIMEOUT / OOM / SETUP_ERROR / INFRA_ERROR / UNSUPPORTED`。候选本身语法错误与后端无法正确应用补丁要分开。对官方定义的无效预测保留官方计分，同时单列原因，不伪装为已跑完断言的有效负例。

**断言规则。** 使用可信的新输出文件或结构化事件，逐项解析 suite、相对路径、完整标题、参数化索引、重复名与 status。保留 stdout/stderr、rc、signal、pass/fail/skip、预期和观察的 F2P/P2P。无测试、缺必需断言、输出损坏、超时、进程异常不可算通过。不要做 `t in f` 之类子串匹配，不能用“没有看到失败名”推断通过。按各上游约定处理 skipped、xfail 和既存无关失败，独立记录参考结果和更严格的可解释性检查。目标文件集合先冻结，不能切到某一结果更好看的范围。

**训练 reward 的 v2 默认。** 官方或通过验证的等价评分器判 resolved 为 1，有真实、允许、仍留在最终 diff 中的有效修改且完成评测但未解决给 0.15，其余明确模型失败给 0。另做纯二值奖励敏感性，报告部分奖励比例。纯环境故障不发正奖励，也不当作模型负例更新。重试策略见第 13 节。若 targeted 仍存在误奖，使用独立官方重验作为全组统一训练评分并计时，标清混合系统。继续排查 NodeLite 原生评分直到闭环。

### 5.4 补丁和指标验收

对历史 65 候选、四文件 91 个模型内去重对、新增至少 300 条来自 3B/7B、两种及以上训练后端的冻结预测分别报表。新增集应包含成功、有效失败、局部修改、无修改、无效补丁、超时等类别。按采样来源连续保留自然分布。额外构造边界样例单列。补丁 ID 用 `SHA256(raw_bytes)`，保留原始换行，旧 `strip` 只用于回溯。每条可溯源到模型、seed、策略版本、生成后端、task 与候选索引。

设计划配对 N，双方都完成有效判定 V，判定一致 A。给出以下量和真实分子分母，分母为零记 NA。

- 有效覆盖率 `V/N`，全请求有效一致率 `A/N`，有效对条件一致率 `A/V`。同报完整断言集合一致、失败集合一致、reward 完全一致、绝对误差和时间差。
- Docker 通过且候选通过为 TP，双方有效失败为 TN，只有候选通过为 FP，只有 Docker 通过为 FN。无效对另成状态交叉表。报告 `FP/(FP+TN)`、`FN/(TP+FN)`，另外报告官方通过的任务数。
- 对可重放的整组 GRPO 固定候选，比较 reward 向量、组内名次、优势正负翻转、全零方差组及训练 mask。避免几项误判改变整组 advantage。
- 各协议独立输出 by-repo、语言、PM、状态、模型、后端和压力层。针对正确性门槛给出未解决项全表，不能用无异常的子集代替全集。

**P0 退出条件。** 对目标直接路径追求全覆盖、零未经解释差异、零后端诱发的误奖/漏奖和零残留。每个已知案例有修复前后证据与回归测试，完整全集重跑。参考不稳定或真不支持时，留在分母、进入透明回退，分别给出直接和混合路径。若存在未解决的误奖、泄漏或错误复用，隔离相关实现并禁止用它进行正式训练。其他通过验证的实现照常推进。零观察差异不能推断总体误差为零。

## 6. 隔离、服务与恢复测试

**受信边界。** 构建脚本、上游源码、补丁和模型发出的命令都视为不可信输入。最初只在项目专用、可丢弃的隔离节点或合规作业环境里执行。原版 `nodelite_env_server.py` 支持远程命令，默认令牌 `CHANGE_ME`，绑定全部接口，使用 HTTP。**不要在新机器直接照旧 README 启动。** 原版的远程端口号不能证明使用了 TLS。

1. 服务默认只监听 loopback/Unix socket。跨机走已批准的私有认证通道，按节点和作业签发短期凭据，不允许默认 token。限制请求大小、session 归属、超时、速率、并发与最大输出。评测器、模型服务和执行环境分权，模型工作区无宿主凭据、管理 socket、训练权重或上游 git 凭据。
2. 使用受限只读基础文件树、私有工作区和临时目录，限制进程、内存、CPU、写入量及网络。安装阶段仅有必要的软件源，测试阶段按冻结策略。禁止把完整宿主根、真实用户 home、Docker socket、持久 cache 的写权限交给模型进程。避免将模型文本拼进宿主 shell。在授权的隔离边界内验证路径、命令参数和变更范围。
3. 修正 `_create_one` 返回 `ok=false` 但保留 session 的情况。批请求分配不可复用的 ID，返回结果按 ID 校验完整性、唯一性和所属作业。失败创建立即回收。部分成功、RPC 超时或客户端断线后回收所有已建项。每个 session 的变更串行，租约、心跳、TTL 与 close 幂等。多进程服务不能各自持有互不相通的字典而随机路由。
4. 终止作业后检查子进程组、私有挂载、容器、端口、工作区、锁和 pin。只清理本次租约创建且已确认安全的资源。卸载不成功时隔离目录、记录并修复，不能递归删除仍在挂载的路径。禁止执行全系统 prune、drop caches、重置 Podman、删除主机上已有镜像或替其他用户清理进程。
5. rootless 和有权限两条轨道分别记录可用能力和威胁模型。仅有 CoW 只能说明特定文件写入隔离。没有独立安全评估时，明确不声称对恶意多租户提供完整安全保证。若节点没有相应授权，转到获准的容器/隔离执行服务完成等价工作，保留差异。

### 6.1 必跑的正确性用例

每个适用后端在 N=1、并发冲突和长期循环下执行。至少 3 轮，故障注入使用本项目临时资源，保存 case ID、后端、初始/终态摘要、原始日志及断言。

| 用例组 | 操作与断言 |
|---|---|
| I01–I05 历史五项 | 同键同时构建只发布一次。就地修改真实依赖后 B 与 lower 不变。改锁失效。改 manifest 失效。构建失败无半成品且重试成功 |
| I06 文件系统语义 | 多根、同名路径、软链接、可执行位、重命名、删除和重建、目录白化、生成物、Yarn PnP、pnpm links。比较干净构建树、解析路径与测试 |
| I07 并行写隔离 | 2/16/64 个会话共用对象，同时写入各自标记，其他会话和下一批不可见。校验 upper、临时目录、HOME、Git、编译与测试缓存 |
| I08 资源隔离 | 无权限访问其他作业的受控哨兵文件，真实秘密不参与测试。网络限制、私有端口、CPU/内存/进程数和超时在授权环境生效 |
| I09 故障恢复 | 在下载、安装、发布前、发布后、执行中、清理中模拟 worker 退出、RPC 断开和取消。验证锁回收、未发布对象不可见、重试幂等 |
| I10 缓存与租约 | pinned 资源不可驱逐。容量不足、同键并发、构建者丢失、checksum 损坏、缺文件、跨进程重复创建时正确等待、失效或重建 |
| I11 评分完整性 | 非测试输出、截断 JSON、同名断言、空集合、跳过、错误 patch、旧结果文件、测试文件被改、依赖被改，均不能误发成功奖励 |
| I12 长稳态 | 每个正式后端至少 1,000 次 create/exec/eval/close，混入受控超时和取消。记录 FD、RSS、inode、进程、未回收挂载、残留 session 的时间序列与趋势 |
| I13 策略一致 | 模拟一条延迟或旧版本轨迹，阻止错误入组和更新。恢复后任务、组、策略和随机数状态可追溯，更新恰好执行一次 |

旧硬链接污染只在一次性夹具上做反例，不触碰真实共享输入。每条安全/保真失败都写最小复现，先加失败测试再修，回归通过后对受影响方法重新跑。I01–I11 中与待执行任务安全、正确性有关的用例要在正式大规模作业前完成。

<a id="graph"></a>

## 7. 恢复 Resource Graph 与跨任务实际复用

### 7.1 先把复用分成四种，独立记账

| 层级 | 可以共享什么 | 何时算一次命中 |
|---|---|---|
| L0 下载与工具 | 带 integrity 的包内容、受信 Node/PM 二进制、只读工具链 | 物理读取已有对象且免去传输，有字节、来源和请求记录。原生 PM cache 同样计量 |
| L1 相同 profile 整套视图 | 安装完成的全部根与生成物 | 完整键相同，直接接入。P0-R 和 P2-R 已具备，不能计为新增 RG 增益 |
| L2 跨 profile 安装对象 | 经输入闭包确认兼容的独立安装单元、workspace 子树、可重定位的物化产物 | 完整 profile 键不同，实际 pin/attach/consume，B 免去了本来会执行的命令，且通过独立验证 |
| L3 构建产物与可复用服务 | 仅输入闭包证明成立的 build bundle，或严格可复位的独立测试服务 | 必须单列构建跳过与服务复位。无法证明时重建/使用容器。禁止共享用户状态和可写进程数据 |

另记两类容易混淆的事件。`inflight_join` 是同一资源尚在构建时合并请求。`prefetch_ready` 是轮到任务时已有准备好的对象。二者不得同时重复计成 L2 新命中。把“同一实例的 G 条候选”“同 profile 不同任务”“不同提交”“不同仓库”进一步分栏。仅共享下载包时不能叫作跳过安装。

### 7.2 表示、输入闭包与缓存键

实现任务与资源的二部图，另维护对象依赖 DAG。每个 profile 对应一组有先后关系的动作。状态随节点、时间、租约与缓存预算更新。图供执行器和调度器共用，不能只画架构图或生成一张相似度矩阵。

| 实体 | 最小字段与语义 |
|---|---|
| Task / Group | dataset revision、instance ID、profile key、bug/candidate hash、arrival、batch/step/group、测试计划、deadline、是否允许重排 |
| Profile | repo identity、commit、源码树、精确运行时/ABI、PM 与 linker、安装根和有序安装/构建配方、环境约束、测试运行器 |
| ResourceSpec | kind、scope、规范化输入、依赖键、有序步骤、输出契约、可复用规则、版本、拒绝原因 |
| Artifact | recipe key、内容摘要、大小和 inode、manifest、生产者、所在节点、校验状态、ready_at、租约和 reference count |
| Action | fetch、install、build、materialize、attach、validate、reset、evict、cleanup、fallback。资源容量、依赖、状态与耗时 |
| Edges | task requires resource、resource depends_on resource、action produces/consumes、artifact resident_on、changes invalidate、task private_to session |

**键的最低要求。** 使用版本化规范 JSON、显式类型和完整 SHA-256。对象输入键与实际构建内容哈希分开保存，排除时间、临时目录等非语义元数据。只在语义允许时排序，对安装命令顺序、patch 和环境差异敏感。写出 `explain_key_diff(a,b)`，输出首个不同字段与全部失效对象。

- `profile_key` 绑定仓库与完整 commit、源树、精确环境、全部根、配方、依赖和生成规则。相同短名或语言不得命中。`task_id`、模型回答、私有目录不进入安全的共享键。
- `package_key` 绑定内容 integrity、来源策略、平台/变体与完整性验证。名称和版本相同不足以证明字节相同。没有可靠 integrity 或本地 file/git 依赖时先解析并固定来源。
- `install_key` 只在证明独立时允许跨 commit。包含规范相对根与布局、所有有效 lockfile 和 workspace manifests、根级/祖先配置、overrides/resolutions/patches、本地依赖、链接策略、脚本及读取的源码闭包、安装命令和 cwd、Node/PM 精确版本与 ABI、OS/arch/libc、native toolchain、flags、受控环境及配方版本。默认在同仓复用已安装对象，跨仓先做 L0，L2 必须另证。
- `build_key` 再包含源码/资产/配置、工具和依赖产物摘要、build 参数与相对路径。安装输入相同不保证生成物相同。对 `postinstall/prepare`、本地包、hoisting、跨根读取、native addon、绝对路径和非确定性构建，先默认绑定更大的闭包。必要时把耦合根合并成一个可验证的安装单元。无法证明独立时保留整套路径。
- 用受控文件访问观测、配方分析、变异测试、相对路径解析、模块解析清单与双侧 clean build 对照来缩小闭包。文件访问日志只说明这次观察到什么，未知输入不能按“没观察到”省略。拒绝不安全复用并写 `reject_reason`。
- 若 bug/candidate 修改 lock、manifest、PM 配置、install script、workspace 或影响生成物的源码，根据官方语义决定重新安装、重建、使用冻结官方依赖或回退。在所有后端使用相同协议。严禁把含 candidate 的依赖或生成文件发布到共享 store。
- 只读资源和节点缓存可共享。源码修改、upper/work、Git、HOME、tmp、浏览器上下文、DB 数据和测试输出必须私有。对浏览器或 DB 只有在真实工作负载需要且 reset 可验证时才做独立资源实验，禁止给未运行的服务虚构节省。

### 7.3 将图真正接到执行器

1. 收到请求，按完整键查 validated view。命中则 pin 后接入。未命中展开必须执行的 DAG，逐对象记录 `MISS / READY / BUILDING / INVALID / EVICTED`。
2. 先预留磁盘、inode 与并发 token。对 READY 对象获取读租约。BUILDING 注册等待或合并。MISS 先拿跨进程单飞锁，再在同文件系统的私有 staging 上执行原生 PM。每个独立构建只有一个发布者。共用 PM 缓存时遵守该 PM 的并发写协议，必要时分离写侧与只读下层。
3. 对已发布的 root 建立只读下层和 B 专属 CoW 上层。确实从执行计划移除可跳过动作。剩余 install 和 build 使用 B 的干净源码和正确 cwd。`cd client && npm ci && npm run generate` 允许拆为两个动作前，先证明保持原有目录和环境语义。避免在 `client/client` 下误运行。
4. 按需重跑生成，记录所有新建、变更、删除、权限及链接。验证不会解析到 staging 目录、其他 checkout 或可变上游。将已经验证的对象原子发布。消费者先校验 schema、输入摘要和内容，再取得 lease。不得先删仍有读者的旧目录。崩溃恢复采用租约、代次校验和可回收临时目录。
5. 通过 manifest 组合多个不可变对象，避免再复制一份依赖树。若必须 materialize，真实计时、计空间。manifest 和底层对象分开记账，按物理唯一对象计驻留量。驱逐一个 view 不能破坏其他 view 的引用。被 pin 的对象不得驱逐。
6. 输出 `plan_before`、`plan_after`、`object_events.jsonl` 与 `commands.jsonl`。在独立干净 B 上按完全相同环境重新安装，比较可运行性与断言。确定性资产比对逐文件摘要，时间戳等明确非语义噪声的归一化规则先冻结并留原始差异。非确定性不可解释时禁用该对象复用。

**一条 L2 证据必须连得起来。** `producer=A → publish(obj,digest) → consumer=B → acquire/pin → attach(path) → command_skipped(reason=obj) → actual_read/resolve → verify_against_clean_B → release`。必须同时证明 `profile_A != profile_B`、`obj_key_A == obj_key_B`，基线 B 确有对应命令。只有图上存在边、一次键查询、相同包名或“本来可能跳过”时，记 opportunity 或 lookup，不能计 confirmed hit。

### 7.4 已找好的真实提交候选，可立刻开工

两个候选均来自 [advplyr/audiobookshelf](https://github.com/advplyr/audiobookshelf)。已核对父子关系和 Git tree 中的文件 blob。**尚未在新机器安装、验证对象兼容或测量速度。** 它们属于真实项目历史案例，禁止冒充 SWE-smith 为同仓提供了两道不同提交的题。

| 候选 | 父提交 A | 子提交 B | 静态核对及要验证的动作 |
|---|---|---|---|
| Pair-A | [9c890056](https://github.com/advplyr/audiobookshelf/commit/9c8900560c8261ce885f138e3b2de5c8f77a0687) | [ac381854](https://github.com/advplyr/audiobookshelf/commit/ac381854e56b736be5b629e46bafb26fd62131cf) | 根 package.json、lock 和服务端源码变化，client 下两份依赖文件不变。尝试复用 client 安装对象，重新执行必要的 generate 和服务端安装 |
| Pair-B | [ca785217](https://github.com/advplyr/audiobookshelf/commit/ca7852171bc998a0510b0e0c0806cf1892c8f512) | [91c1f50a](https://github.com/advplyr/audiobookshelf/commit/91c1f50a510908b7457d0408414f1bce39afd6d7) | client 的 manifest、lock、样式与配置变化，根依赖文件未变。尝试复用根安装，完整重建 client |

在这两个案例里，先核对各提交自己的 Dockerfile、PM/Node、脚本和可用测试。Pair-A 不变的 client manifest/lock blob 分别是 `e8823f1be737db9db78670f3bf9ced55978d6f07` 和 `db21b43f55669fc9d3e0ebbd686092acfec13d80`。Pair-B 不变的根 manifest/lock blob 分别是 `10e54d31518197e297e94479da40fc64161541bb` 和 `b73ce8f95b3bcdf7fa2c3c7b4a775171f82b006f`。这些 Git blob ID 仅用于核对文件身份。

```bash
# 在专用的 audiobookshelf 历史源码副本中执行。这里只读 Git 对象。
for pair in \
 '9c8900560c8261ce885f138e3b2de5c8f77a0687 ac381854e56b736be5b629e46bafb26fd62131cf' \
 'ca7852171bc998a0510b0e0c0806cf1892c8f512 91c1f50a510908b7457d0408414f1bce39afd6d7'
do
  read -r A B <<< "$pair"
  test "$(git rev-parse "$B^1")" = "$A"
  git diff --name-status "$A" "$B"
  for rev in "$A" "$B"; do
    git ls-tree -r "$rev" -- package.json package-lock.json client/package.json client/package-lock.json
  done
done
```

**每对至少跑两个方向、每方向三次配对冷启动。** A 完成后 B 才到达，避免首次机制验证被乱序抢跑。对照包含完整视图、相同原生 PM 热缓存、平面 root cache、RG 部分复用与独立 clean-B。先验证 B 自己能完成。对于客户端对象，必须用会读取它的构建或测试，不能只跑无关的服务端测试。对服务端可从提交内 `test/server/finders/BookFinder.test.js` 等实际测试筛起。再做 A/B 并发到达，检验单飞与合并等待。手工改变有效 lock、PM 参数、脚本或依赖源码，验证该失效时确实重建。若两个案例都不兼容，继续扩大历史扫描，不放宽正确性条件。

**避免用两对案例概括整体。** 预先冻结历史扫描边界，例如在每个选定真实项目从固定 tip 沿 first-parent 最多扫描 200 条父子边，再补自然 benchmark 中全部同仓提交对。记录总候选、依赖文件未变、闭包合格、实际可运行、成功消费、失败及拒绝原因。按稳定哈希而非观测速度挑选可运行样本，目标至少 3 个仓库、20 对，能跑多少按实际报多少。若天然命中稀少，把案例作为机制证据，主文保留低命中与开销。

<a id="v2-adapters"></a>

### 7.5 V2 可直接追溯的三组非 JS/TS 真实提交

这三组只作**开发用机制探针**。已在上游 Git 树核对父子关系、变更文件和下列清单文件的 blob。尚未在接手机器上构建、测时或确认兼容，更未证明它们有额外收益。若项目也进入最终评测，冻结该重叠关系，剔除已见提交及其近重复，另做未见仓检验。

| 仓库与精确提交 | 已核对的变更与不变项 | 交给 Agent 的第一个检验 |
|---|---|---|
| Java · google/gson　[父 29881c5b](https://github.com/google/gson/commit/29881c5b5db028e7158b769d3c51f3d62ae7e75c) → [子 504ab55a](https://github.com/google/gson/commit/504ab55ab85f5049a7c58fd8f8deab579205f091) | `JsonPrimitive.java`、`ToNumberPolicy.java`、`TypeAdapters.java` 及相关测试变更。根 `pom.xml` 为 `c842a4afd32793eec2284b155711cfdc9fd14c46`，`gson/pom.xml` 为 `72db1b5a090b0492b87e49e989284145920b8ae9` | 用项目匹配 JDK、构建工具和配置清洁构建。解析 effective POM 与插件，重编受影响的类并执行变更测试。先量原生 Maven 本地仓库能消除多少工作，再找独立模块产物 |
| Go · gohugoio/hugo　[父 1f0c86cb](https://github.com/gohugoio/hugo/commit/1f0c86cb0d42142f415afa392e25fd6830c2b168) → [子 4a602afd](https://github.com/gohugoio/hugo/commit/4a602afd4e0cb3c0147992ef932bd73b262c7e91) | `hugolib/content_map_page_assembler.go` 和 `hugolib/rebuild_test.go` 变更。`go.mod` 为 `e957ac67ab8a6eaed86b99b08659fe54204badc9`，`go.sum` 为 `a1a0173c2d69fc12052e38f0758a3fbd9abf6872` | 根据仓库配置重建受影响包，保持相同 tags 与 cgo。保留模块及编译缓存，检查测试确有执行。将原生已命中与新增安全免编译分开 |
| Rust · tokio-rs/tokio　[父 8c208b1a](https://github.com/tokio-rs/tokio/commit/8c208b1a2bd9bb811ac89419a44b5aedeb556941) → [子 d92e3356](https://github.com/tokio-rs/tokio/commit/d92e3356a282933fa498d096f0f4cd15f2fe8185) | runtime 中 `idle.rs`、`worker.rs` 和 `tokio/tests/rt_threaded.rs` 变更。根 `Cargo.toml` 为 `2238a50d8f43657be4d723c103219e6f62d53971`，`tokio/Cargo.toml` 为 `edc47e3d97a31cda743f4994b63d62d7a2119d1a` | 核对 feature、target、profile、构建脚本和依赖解析。两棵树里都未见根 `Cargo.lock`，不得推断依赖已锁定。隔离确定可重放的解析快照，再重编变更 crate 并实际执行适用线程测试 |

在三个仓库的**专用本地镜像**已有对应对象时，可在 Bash 中运行下面的只读核对。设置 `NL_UPSTREAMS` 为三个目录 `gson`、`hugo`、`tokio` 的共同父目录。没有源码时先用经许可的上游或离线副本补齐。浅克隆缺少父对象会报错，先核对历史深度。此块不运行仓库代码。

```bash
set -euo pipefail
: "${NL_UPSTREAMS:?Set NL_UPSTREAMS to the local source mirror directory}"
check_nodelite_history_pair() {
  local repo="$1" parent="$2" child="$3" file oid
  shift 3
  test "$(git -C "$repo" rev-parse "$child^1")" = "$parent"
  git -C "$repo" diff --name-status "$parent" "$child"
  while (( $# )); do
    file="$1"
    oid="$2"
    shift 2
    test "$(git -C "$repo" rev-parse "$parent:$file")" = "$oid"
    test "$(git -C "$repo" rev-parse "$child:$file")" = "$oid"
    printf '%s %s %s\n' "$repo" "$file" "$oid"
  done
}
check_nodelite_history_pair "$NL_UPSTREAMS/gson" \
  29881c5b5db028e7158b769d3c51f3d62ae7e75c 504ab55ab85f5049a7c58fd8f8deab579205f091 \
  pom.xml c842a4afd32793eec2284b155711cfdc9fd14c46 \
  gson/pom.xml 72db1b5a090b0492b87e49e989284145920b8ae9
check_nodelite_history_pair "$NL_UPSTREAMS/hugo" \
  1f0c86cb0d42142f415afa392e25fd6830c2b168 4a602afd4e0cb3c0147992ef932bd73b262c7e91 \
  go.mod e957ac67ab8a6eaed86b99b08659fe54204badc9 \
  go.sum a1a0173c2d69fc12052e38f0758a3fbd9abf6872
check_nodelite_history_pair "$NL_UPSTREAMS/tokio" \
  8c208b1a2bd9bb811ac89419a44b5aedeb556941 d92e3356a282933fa498d096f0f4cd15f2fe8185 \
  Cargo.toml 2238a50d8f43657be4d723c103219e6f62d53971 \
  tokio/Cargo.toml edc47e3d97a31cda743f4994b63d62d7a2119d1a
```

三对都按第 7.4 节跑正向、逆向、并发、失效和 clean 对照。逆向运行属于机制检查。另从每个仓库取多个连续提交，加入另一个真实的、同时可见的竞争动作，验证是否出现第 4.7 节同链机会。人为安排的到达次序单列。不能只凭父子两次构建就推断调度带来了收益。

### 7.6 统一接口与生态专用实现

将通用图与调度器从 JS 逻辑中分离。语言适配器实现 `discover → resolve → explain_inputs → plan_actions → materialize → validate → test → reset`。每个输出都带来源、版本、可读写域和内容摘要。`resolve` 对同一调用的解析结果可重放，`plan_actions` 返回依赖边、成本特征和可取消性。通用层负责资源所有权、租约、单飞、派发、事件和容量核算。每种语言都有独立官方评分入口。

| 生态 | 优先尝试的复用单元 | 必须纳入键或重新验证的条件 | 绝不能误算的命中 |
|---|---|---|---|
| JS/TS | 独立 workspace 安装根、可重定位依赖子树、无源码副作用的生成物 | 继承 7.2–7.4 节。特别核对 hoisting、peer、native addon、链接目标及生命周期脚本 | 整套 profile 已命中、pnpm store 已省下的下载、同组复制 |
| Python | 带哈希的 wheel、依赖层、独立可验证的本地扩展构建产物 | Python 实现与 ABI、平台标签、glibc、解释器路径、extras、构建后端、系统库、环境变量、editable 路径、编译工具链 | 只缓存 wheel 下载不能算装好环境。禁止直接共享带绝对解释器路径且未验证可移植的可写 venv |
| Java/JVM | 外部 artifact、本地依赖闭包、未受影响的子模块 JAR、独立生成代码 | JDK、wrapper、effective POM、Gradle 配置、插件/处理器、profiles、源码与资源、生成器、toolchain 与测试 classpath | 本地 Maven 仓已热、Gradle 跳过测试或仅复用了测试报告 |
| Go | module、受工具链校验的包级对象、稳定的外部生成输入 | Go 版本、GOOS/GOARCH、tags、cgo、C 编译器、replace/vendor、workspace、embed、生成文件和编译参数 | 下载或 GOCACHE 原生命中。真实测试应确认没有复用上次测试结论，允许时使用 `go test -count=1`，保留编译缓存 |
| Rust | crate 源码、隔离构建的依赖产物、可证明未变的工作区子集 | rustc、target triple、features 联合、profile、RUSTFLAGS、依赖解析、build.rs、proc macro、链接器和环境输入 | 直接复用整棵可写 target、Cargo 原生 fresh、缓存旧测试二进制但未校验源码 |
| C/C++ | 第三方库、CMake/Ninja 独立目标、声明输入完整的编译单元 | 编译器、标准库、宏、头文件传递依赖、生成头、flags、sysroot、链接、构建目录、平台和 ABI | ccache/sccache 已有命中、链接旧对象造成的静默错误、CTest 无有效测试 |

**每个适配器的验收样例。** 至少有相同输入重复、仅应用代码变化、依赖变化、工具链/ABI 变化、生成脚本变化、消费者写入、并发构建和生产者中断八类测试。对受影响闭包强制失效，检查无关对象仍可用。将 `clean-B` 与 `reuse-B` 对齐到相同测试清单、有效断言、退出分类、依赖解析和任务 reward。对含非确定性时间戳的产物保留原始哈希，另用明确的等价检查。证据不足就缓存更低层或独立重建。不得为达到 L2 命中目标而忽略路径与 ABI 依赖。

### 7.7 一条可复查的跨任务证据

每次新增命中在 `events/reuse.jsonl` 保留生产者与消费者 ID、对应完整键、原始闭包键、内容摘要、真实物化路径的脱敏标识、请求与 pin 时刻、对象位置、原生缓存状态、被免去的命令、独立 clean 对照 ID、验证结果和失效证明。按下面的顺序查账。

1. 先从干净对照确认 B 本会执行该动作。若原生缓存下已不执行，归为原生收益。
2. 再确认生产者 A 和消费者 B 的完整键确实不同，B 在真实构建或测试路径中使用对象，存在读入、链接或加载证据。
3. 用 B 的干净重建与接入版本独立评分，记录验证和接入耗时。生产者成本、传输、额外存储都纳入总账。
4. 对改变输入的反例验证只重建受影响部分。回溯每个 action 的起止时间，CPU 秒、下载字节与关键路径秒分列。多消费者共享同一次构建时，物理成本只登记一次。

<a id="scheduler"></a>

## 8. Graph-aware 联合调度与 CostDB

### 8.1 联合决定什么

在同一个调度循环中决定**准备哪个对象、何时开始、由哪个可用 worker 执行、使用现有对象还是重建、保留与驱逐哪些资源、允许重排时下一个执行谁**。如果只跑单节点，节点 placement 固定，保存相同 API。若分配多台 CPU 机器，再增加跨节点 transfer 与本地命中实验，禁止把不同机器的优势混进单机对照。

主目标是在固定任务集、固定策略版本、固定资源和正确性约束下最小化队列完成时间或同步 GRPO 的批次 barrier 时间。调度不得访问 gold、reward、未来到达、未生成的后续模型动作、真实未来耗时或测试成功标签。

| 轨道 | 可见信息 | 可以改变的量 |
|---|---|---|
| FIFO-known | 已知当前批次的完整顺序 | 前台严格 FIFO。可选后台作业、构建对象、缓存和驱逐。W30 默认一个前台、两个后台 |
| Window-online | 只看已到达或训练框架确实释放的前 W 项 | 受窗口限制的前台选择、后台和缓存。未到达任务绝不进入分数 |
| Step-synchronous | 只看本次 GRPO step 已冻结的任务组和可见环境状态 | 可交错环境动作及准备，多候选归位到原索引。不得跨更新使用旧策略轨迹，所有组在 barrier 前完成 |
| Offline bound | 小规模已记录的完整队列和成本 | 仅作 oracle 上界/校验，不进入可部署方法主表 |

### 8.2 成本表要有实测基础

CostDB 按 `hardware_class × backend × action × resource_kind × input_bucket × from_state × to_state × concurrency_bucket` 索引，保存样本量、p50、p90、离散度、来源、时间戳、版本。额外区分 PM 缓存冷/暖、同对象驻留、跨节点、网络模式、在途、pin、容量与 IO 压力。`A→B` 可以不同于 `B→A`。

- 分别测 fetch、PM resolve、install、codegen、构建验证、挂接、首读、reset、evict、清理、测试与 RPC。嵌套 span 按 exclusive 时间或 DAG 的关键路径计算，禁止既累计整体安装又累计内部下载。
- 独立 calibration 队列至少每个主要桶 3 个观测，优先 5 次。冷、热、复用、等待明确分层。未见 profile 采用预冻结的层级回退，例如同 PM+文件数桶，再到同动作，再到 first-need。记录置信和回退比例。历史机器数值仅作线索。
- 主实验默认使用冻结成本表，记录校准 CPU 时间、网络、存储及分摊到 1/10/100 批的成本。在线更新是单独实验，只用在该决策前已完成的观察，按 seed 和方法重置。不得用正式运行整个 trace 训练后再回放同一条并称在线。
- 在校准外的真实 workload 检查 MAE、p90 绝对误差、对非零成本的相对误差、排序相关、预测与实际等待。只有实际执行的候选有事实耗时，其他候选的估计明确标为预测。

### 8.3 候选打分和派发的可实现版本

实现一个有界的滚动决策器。以下是本轮推荐的起始算法，允许在 dev 上调整后冻结。无需先训练一个学习式调度模型。

1. 在到达、完成、释放、失败、预算变化时，从一致的状态快照读取 `now`、当前前台进度、所有 worker 的剩余工作、已就绪对象、在途完成估计、pin、预算和可见任务。把已完成前缀移除。不能每次从任务 1 开始推演。
2. 按任务展开可用计划。整套命中直接接入，否则对图中每个对象生成 `reuse / join / build / fallback` 中合法的动作，去掉重复构建。相同对象只向一个 worker 记一次成本，所有消费者共享其完成时刻。依赖必须先就绪。记录 `ready_at[obj]`，包括在途对象的剩余时间。
3. 对每个空槽枚举可行的下一项动作或组合。先过滤权限、闭包、容量、时间限制和分配约束，再按首次需要、近期需要次数、关键依赖和已等待时长保留至多 32 个候选。队首或临近公平上限者始终入选。主配置最多前看 16 个已知请求，W30 全可见组另列。选择一个动作后立刻预留资源，再为下一个空槽打分。
4. 每个候选先放入模拟器，剩余按 first-need 做一次确定性补位。每个 worker 维护 next-free 时间、已承诺的 CPU/IO/容量和对象状态。若 A 为在途对象，预计就绪为当前时刻加非负预计剩余量，超过历史中位耗时的任务也不能直接标成 READY。使用保守剩余估计或等待事件。
5. 对单前台 FIFO，令 `a_i` 为可见到达，`r_i` 为必需资源最晚就绪，`u_i=max(a_i, finish_prev)`。令 `start_i=max(u_i,r_i)`，`wait_i=start_i-u_i`，`finish_i=start_i+attach_i+exec_i+cleanup_i`。多前台用实际被分配 slot 的可用时刻，异步清理占相应资源。同步 RL 以最晚必要组完成与 update barrier 为准，不能把并发任务的等待总和直接当作 wall。
6. 同预算优先选择预计完成时间最小的方案，依次用关键等待、驱逐后重建成本、队列年龄、原始位置、稳定 ID 破平。可设 hard fairness 约束，默认最多被后续任务越过 8 次，或等待超过开发集 p95 服务时长的 2 倍后优先处理。未 ready 时提升其依赖准备优先级。记录违反次数和原因。
7. 缓存预留默认按物理字节和 inode 双约束，扣除 pinned 和在途预留。基线统一使用 LRU。联合保留策略使用可见窗口内“若驱逐会新增的预计关键等待 / 可释放唯一字节”。避免重复给共享依赖记分。执行驱逐只作用于无租约对象，必要时 backpressure。大于总预算的不可分任务单列 bypass 或回退，禁止死锁。
8. 输出按 `decision_id` 关联的候选、状态摘要、预测、合法性、拒绝原因、实际选择、worker、调度开销与后续完成事件。决策计算应计入整批耗时。超预算回退 first-need，写明原因，报告回退率。建议 dev 初始开销上限每轮 10 ms，按实际负载重新冻结。

**实现伪代码，必须走实际执行器。**

```text
on_event(event):
    state.consume(event)
    state.release_finished_leases_and_update_reservations()
    while state.has_free_slot():
        visible = policy.visible_unfinished_requests(state)
        plans = planner.expand_and_deduplicate(visible, state)
        actions = filter_ready_dependencies_and_feasible_resources(plans, state)
        if actions is empty:
            check_for_deadlock_or_wait_for_next_event()
            break
        choice, scores = policy.choose(actions, snapshot(state), frozen_costdb)
        reservation = state.reserve_atomically(choice)
        log_decision_and_scores(choice, scores, reservation)
        executor.submit(choice, reservation, on_finish=enqueue_result)
```

**四个最小调度单测。**

- 任务 1 已完成，任务 2 环境在途，预计还需 7 秒。任务 2 无其他工作可做。若模拟报告等待为零，说明在途项未进入就绪表。修复后不能重复准备该对象。
- 两个后续 profile 共享一个未建对象，两个后台槽同时空。选中第一次构建后，第二次只能 join 或选独立动作。并发实跑发布次数应为 1。
- 一个后台槽，agent 正在执行，还剩 10 秒。下一个任务所需 A 安装需 2 秒，执行 A 需 10 秒。再下一个 B 需 15 秒准备。先 A 后 B 时，A 在第 10 秒开跑，B 在第 17 秒就绪，前台不等。先 B 后 A 时，A 到第 17 秒才可执行，多等 7 秒。这例应保留 first-need。
- **必须改变派发才更快的合成反例。** 两个空闲后台槽，当前前台还有 5 秒。后续 FIFO 为 A、B、C，三个独立准备时间分别是 2、3、10 秒，三个前台服务时间分别是 1、2、1 秒。first-need 同时发 A、B，C 最早在第 2 秒开始，前台第 8 秒轮到 C，第 12 秒才就绪，整批第 13 秒结束。先发 A、C，第 2 秒补 B，所有前台次序不变，C 在第 10 秒就绪，整批第 11 秒结束。穷举 6 种合法准备排列核验最优值。调度器至少能用第 2 个槽选到 C 并把决定真实提交给 worker。单测使用虚拟时钟，真实数据另报，不能将此例计入论文性能。

### 8.4 必跑消融和强调度对照

统一线程池、对象存储、并发限制、冷暖、资源观测、共享原生缓存、回退与测试。以下基础 2×2 中“调度开”表示使用同一滚动决策器，RG 关闭时它只看完整 profile。先固定 LRU，避免把驱逐策略混入图增益，再独立加入保留策略。

| 方法 | 资源粒度 | 后台与前台 | 识别目标 |
|---|---|---|---|
| D0 | 完整 profile | 按需，历史 P0-R | 相同视图复用下提前准备的价值 |
| F00 | 完整 profile | P2 first-need，历史 k=2 | 当前强内部基线 |
| F10 | 跨 profile 图对象 | first-need，拓扑顺序稳定 | 仅缩小复用粒度 |
| F01 | 完整 profile | CostDB 滚动决策 | 没有子对象时成本派发的增量 |
| F11 | 跨 profile 图对象 | 使用对象依赖、共享和在途估计的联合决策 | 图与调度的联合增量 |
| F11-E | 同 F11 | 加入图驱动保留与驱逐，容量一致 | 缓存策略的额外贡献 |
| Shadow | 计算图但强制完整安装 | 同 F00 | 图构建与查询开销 |
| Flat | 同一套精确兼容键，用平面 map + 固定顺序物化 | 与 F10 相同 dispatcher | 单纯哈希缓存是否足够 |
| Flat-Cost | 同 Flat | 同样成本表与窗口，使用单 profile 剩余成本，不联合展开多任务共享 DAG | 证明共享计划推演的必要性 |
| NoCost / NoJoin | 分别改用单位动作代价、去掉跨 profile 在途合并 | 其余同 F11，保留安全发布锁 | 成本信息和并发合并的贡献 |

在允许重排的轨道增加 C0 FIFO、C1 seeded random、C2 共享对象数、C3 same-profile-first、C4 最低预测切换成本、ready-first、最短预计准备时间、按首次需要的预取、按 profile 分组后 LRU。相同可见窗口、相同公平约束、总 worker 与资源配额。仅在合法候选内重排。严格 FIFO 轨道不允许拿重排算法的结果相除。小队列增加穷举或离线 oracle，作为估计上界，标注其已知未来信息。

对同一配对块令 `Txy` 为相应 wall。报告 `T00−T10`、`T00−T01`、`T10−T11`、`T01−T11`、`T00−T11`。若用“额外节省为正”的约定，交互项为 `T10+T01−T00−T11`。另报 F11 对 Flat-Cost、C3、最强合法调度对照的直接配对差。F11-E 与 F11 独立比较。图让安装次数减少而 wall 不变时，只报告少做的工作和对应开销。

<a id="v2-factorial"></a>

### 8.5 V2 主消融　把 CTDP/P2、Resource Graph、联合调度一起拆开

原 2×2 回答“已经开了 P2，图与调度各有多大用”。新增 **2×2×2** 回答三个问题。先检验单个机制，再检验给完整方法删掉一个组件，最后检验组合是否存在额外交互。所有组合都经过同一执行器、存储、计时、评分和预算接口。D0/F00 等名称表示开关语义。W30 的历史复现仍严格遵守第 10.3 节的启动顺序。新面板重新配对执行，不把历史耗时搬入新表。用三位字符串 `ARS` 记录开关，避免与 G 条 GRPO 候选和原版 F 编号混淆。

- **A，提前准备。** 0 仅处理当前已到达实际需求点的动作，不能提前下载、装包或构建未来任务。1 允许在可见范围内使用 CTDP/P2 提前发起这些动作。A=0 保留并行服务当前已请求任务的能力，不能故意把正常并发降成串行。两侧有相同总 CPU、网络、I/O、前台额度和工具实现，空余资源可按同一规则服务即时需求。记录实际占用。预准备与普通并行下载的差别另见第 8.7 节。
- **R，跨完整环境的图对象复用。** 0 仅复用整套 profile，原生包与编译缓存照常保留，不对调度器暴露跨 profile 的细粒度图。1 构建、验证、发布和消费 L2/L3 对象，外加原有 L0/L1。R=1、S=0 只能按固定拓扑与首次需要顺序处理共享节点，不允许偷用成本排序。
- **S，成本感知联合决策。** 0 按静态 first-need、稳定拓扑和固定 tie-break。1 在相同可见性与合法动作集合内使用 CostDB 规划。R=0 时计划单位只能是完整 profile。A=0 时只能选择已经产生需求的就绪动作、位置与允许重排的已请求任务。主消融固定 LRU，F11-E 单测驱逐。

| ARS | 方法 ID | 实际可以做的事 | 关键比较 |
|---|---|---|---|
| `000` | D0 | 按需，完整 profile，固定顺序 | 共同起点，保留原生缓存与整套复用 |
| `100` | F00 | P2 提前准备完整 profile，按首次需要 | 对 D0 测提前量 |
| `010` | D-R | 当前已请求任务之间按需复用图对象 | 对 D0 测没有预取的图价值 |
| `001` | D-S | 只对当前已请求的完整 profile 做成本决策 | 对 D0 测没有预取和细粒度图的调度价值 |
| `110` | F10 | P2 加图对象，固定顺序 | 完整方法去掉联合调度 |
| `101` | F01 | P2 加整套 profile 成本调度 | 完整方法去掉细粒度图 |
| `011` | D-RS | 只在已请求对象上做图与成本联合调度 | 完整方法去掉提前准备 |
| `111` | F11 | CTDP/P2、可验证复用、图与成本联合决策同时开启 | 与三个删项组、D0、F00、外部强对手全部配对 |

**不能人为制造 S 的自由度。** 单前台严格 FIFO 且同一时刻只有一个可执行动作时，部分开关语义会退化。保留该格，记录 `legal_choices=1` 和 `structural_no_choice`。实现相同的轨迹做等价性检查。主交互分析另用预先定义的真实多请求窗口或同一步多组场景，此时即便 A=0 也可能有多个当下已请求动作。若没有可识别的对照，报告不可识别或受约束策略的观测差，绝不向其中一侧额外公开未来信息。

### 8.6 从一次调度决定追到真实等待

给每个窗口生成稳定的 `block_id`，以 `request_id → group_id → action_id → artifact_id → consumer_id → barrier_id` 追踪。日志可关联到所有候选动作，不能只留下赢家。

1. 记录 release、可见任务、当前在途与剩余工作、资源容量、合法动作、关闭三个开关各自会屏蔽哪些动作。生成一次只读状态摘要，不能用后来观察到的耗时回填预测。
2. 在相同快照上**旁路计算** first-need、C3、Flat-Cost 与 F11 各自建议，保存分数与未选原因。只有本次被分配的正式方法可提交动作。旁路统一计开销，或在离线相同快照上计算。旁路只说明策略会怎样选，对手实际时间来自独立配对运行。
3. 标记提前开始、真正重叠、提前完成、按需等待、取消与未使用。用时间区间并集求重叠，区分 CPU work、资源就绪和前台阻塞。GPU 正在生成时后台繁忙不代表节省了同样长的训练时间。
4. 关联不同完整键的实际消费和被跳过动作，标记 `plan_changed`、`dispatch_changed`、`consumed`、`on_critical_path`。执行器忽略计划时前两项可能不同。多 worker 环境用有因果依赖与资源排队边的时间线重建 barrier，避免把多个同时等待的请求秒数简单相加。
5. 分开统计 `joint_possible`、`joint_exercised` 与各方法实测时间差。同链实际触发须同时出现提前动作、不同完整键的合法消费和成本/共享关系导致的真实改派，关联到同一批同一资源依赖链。该定义不要求 F11 更快。自然分布主分析仍含未触发窗口，按触发分组只作事后机制诊断。

交付至少一条同链完整时间线和一条无效或错判时间线，找不到则报告具体缺失环节。按预注册的代表性规则取例，附所有窗口索引。每条展示队列可见性、动作图、实际派发、每个消费者等待、批次完成、配对对手与额外开销。不能将图命中、调度模拟和另一批训练拼在一起。

### 8.7 单独拆开“下载得快”“做得早”“少做了一次”

CTDP 的传输和依赖发现能力与 P2 的开始时刻相关。主八组固定同一 provider、registry 快照、连接池上限与完整性检查，在 R=0 时只允许相同的 L0/L1 能力。A 衡量**什么时候开始**。另在开发确认后冻结下列传输实验，解释第一项贡献内部的来源。

| 传输 / 时机 | 即时按需 | 提前取包 | 提前取包与合法安装/构建 |
|---|---|---|---|
| 生态原生工具，合理并发和缓存 | 原生默认强对照 | 原生支持时执行 fetch-only | 有界 worker 提前做同一配方 |
| CTDP 适配，同样资源预算 | 只对当下请求并行取包 | 只提前放入可校验的包缓存 | 先下载再按 P2 开始后续动作 |

固定 R=0、S=0 做第一轮，至少在 JS/TS、一个有明确依赖下载路径的非 JS 生态上实跑。对可用的两种 provider 再固定 R=1、S=1 复核代表性窗口。对不支持纯 fetch 或 CTDP 尚未适配的实现明确列 `UNSUPPORTED`，保留原生 P2，单列已移植能力，不能把普通提前安装叫作已验证 CTDP。W30 上第 10.3 节的 P3-R/P6/P7/P8 照跑。

分别记录唯一下载字节、重试字节、解析与校验 CPU、锁等待、安装/构建次数、前置屏障、最早可执行时刻、真正重叠的时间区间、前台减速、未用预取和批次 wall。若 registry 已全热，保留负对照。若只有安装提前有价值，按实际结果写第一项贡献。

<a id="baselines"></a>

## 9. 修复弱 baseline 问题

### 9.1 两条公平比较轨道

**轨道 S，比较可部署的完整系统。** 官方容器从已下载镜像或真实冷拉取开始。每种系统用其合理优化，包含所需镜像、安装准备、隔离、首次执行、评分、清理、缓存与回退。明确安全能力差异。  
**轨道 M，比较单项机制。** 相同源码、相同已安装内容、同一 SHA 的工具链、同一资源上限、同一执行与评分边界。每次只替换物化方式或调度算法。必须有一个同样会用 CoW、缓存和预准备的基线。

| 编号 | 实现 | 需要核验的细节 |
|---|---|---|
| B0 Docker-official | 预拉官方镜像，每条轨迹独立容器，统一 create/exec/eval/close。独立冷拉取组 | 记录真实存储 driver、init、工作目录、Git 动作、测试和销毁。匹配默认镜像共享层，不以每任务复制一份虚构 Docker 存储 |
| B1 Docker-optimized | 镜像复用 + 有界并行预创建/预热池 + 每轨迹干净实例 | 预创建可以与生成重叠，池的创建、空闲、补充和回收计资源时间。只允许一次性消费或经过完整 reset 验证。按相同可见任务和预算预创建 |
| B2 Tarball-JS | 保留原实验 gzip + 解包，增加 tuned tar/zstd 组 | 同一套多根、生成物和源码。开发集调 I/O semaphore、线程、压缩级别。用相同磁盘比较，报告解压和递归删除。本组标明自制适配 |
| B3 MiniSandbox-JS | 真正移植上游 sandbox 生命周期、隔离与任务接口，替换 Python 专用环境装载与 JS/TS 测试入口 | 先在上游支持任务做原始 smoke，再用 JS/TS。列出与原版的 diff 和无法对齐项。不得把仅解 tar 的旧脚本重命名成完整上游 |
| **B4 MiniSandbox-JS + OverlayFS** | 保留 B3 的启动、目录布局、命令和隔离，仅将每次解包换成预展开的只读 lower 和私有 upper/work | 一次展开成本计入 cold，支持多根、生成物、清理。加一个 **B4-P2**，使用相同的整套预取、窗口和缓存预算。是核心强对照 |
| **B5 Rootless Podman** | 无 root 账户下使用同 digest OCI 镜像，按 rollout 创建、运行和删除。另测预热池 | 验证 rootless 状态和实际 graph driver。native overlay、fuse-overlayfs、vfs 分开，不允许把 vfs 结果贴成 OverlayFS。和 bwrap 在同节点同任务比较 |
| **B6 Reflink** | 对完整预装 workspace 或每个根执行真实 `cp -a --reflink=always`，私有可写工作区 | 必须探测同文件系统能力和写隔离，记录元数据遍历、copy-on-write、峰值和删除。失败计不支持。普通 copy 单列，不接受 `auto` 静默回退 |
| B7 Whole-tree OverlayFS | 整个已准备仓库作为一个 lower，独立 upper/work。支持和 NodeLite 一样的热缓存及 P2 | 检验 JS/TS 多根捕获与拆分的价值。完整镜像提取和原生构建的 lower 分开计时与验收 |
| B8 Direct-view | 统一的 Prepared View + 相同隔离与 CoW，关闭图、关闭成本调度 | warm 生命周期对照，连接 D0/F00。与 F11 共享 verifier 和 worker |
| B9 Rootless bwrap | 同样的源树和多根视图，使用受限 rootless overlay，另有 rootless tar 与 reflink | 还原原两项目曲线，再跑与其他方法相同的四项目、混合语言清单 |
| B10 Native-cache | PM 的正常热缓存/内容寻址 store + 每个新 profile 原生 install，保留配置过的 workspace 复用 | 专门检验 L0 收益。pnpm 和 Yarn 要用其合理缓存，禁止人为关掉对照原生去重 |

**上游入口。** [SWE-MiniSandbox 论文](https://proceedings.mlr.press/v306/yuan26l.html) 与 [固定实现](https://github.com/lblankl/SWE-MiniSandbox/blob/381ada53ab35dadb342add33ff006f3157c22fb7/sandboxdev/swesandbox/sandbox_deployment.py)。重点看 `SandboxDeployment` 的 `startup_new`、`build_env`、`create_sandbox`、`setup_env_swesmith`、`reset`、`stop`、`unmount`。分清论文原版、上游 JS 移植、本组新增 OverlayFS 和 P2。若上游无法适配，保留失败分支、补丁、日志和依赖树，继续做标明 `independent reimplementation` 的近似对照。缺真正 B4 须在验收表标缺口。

### 9.2 公平性清单

- 各后端启动前固定 profile 与任务顺序、测试计划、会话数、超时、资源限制、可见窗口、网络、初始物理缓存、盘和目录布局。核对工作区功能、测试数、实际修改和执行语义。不能让一组少跑 Git、测试、写隔离或回收。
- 统一调优预算。建议每方法在 dev 至多 12 组配置，在不损害正确性和资源上限下按有效吞吐选优，p95 和峰值资源破平。保留全部候选、落选原因和默认配置结果。不可根据 test 挑对手。
- 定义 `Bstar` 为在目标部署权限内、真正支持同一训练 API 与隔离协议、通过保真门槛的**最快非 NodeLite 强基线**。在冻结的独立 dev 高并发多轮轨迹上按三轮中位有效吞吐选，排除已经单列的 B0，明确候选集合与版本。若最强系统仅能做环境微测，先补其训练适配，再说明残余差距。Bstar 与 B4/B5/B6 是不同要求，不能选完一个就取消其他。
- 一台主机若不能同时支持全部方案，按可比硬件分块，给每块加同一锚点。主结论只来自同块直接配对。性能更好的基线也必须保留。所有引入的额外 worker、准备进程、服务与缓存都计入总预算。

### 9.3 V2 每个生态都要面对自己的强对照

原版 B0–B10 全部保留。跨生态实验另外实现下表中适用于具体仓库的原生强基线。先在该生态的独立 dev 清单上选型，再锁定并在同一台机器复测。不能将仅为 JS 移植的基线直接贴上“支持所有语言”的标签。

| 层次 | 最低可比对象 | 主要反驳的问题 |
|---|---|---|
| 环境底座 | 独立官方容器、优化容器池、相同 CoW 的整套环境、受支持的上游 MiniSandbox 或明确标注的移植、可行的 rootless/reflink | 收益是否全部来自换了沙箱或文件系统 |
| Python | 原项目安装工具的 wheel/包缓存、只读依赖层或可安全复位的完整环境池、可用时的等价优化安装器 | 热安装和整环境预备能否覆盖图收益 |
| Java | Maven 本地仓与合法并行模块构建、Gradle 依赖和构建缓存，项目允许时保留合理的 daemon 复用并计常驻开销 | 原生增量构建能否消掉大部分重复工作 |
| Go / Rust | 模块与编译缓存、隔离且可验证的构建目录，Cargo 的增量机制或适用的 sccache | 通用图能否超出工具链已有增量能力 |
| C/C++ | 原生增量构建、适用的 ccache/sccache、只读依赖层、相同并行编译线程上限 | 额外命中是否只是再次统计编译器缓存 |
| 共享与调度 | 相同精确键的 Flat 与 Flat-Cost、同 profile 聚类、ready-first、按最早需要预取、有界并行 FIFO、成本启发式 | DAG 是否胜过简单缓存与排序，调度是否胜过开销更低的策略 |

对每个可行生态加入 `Native+P2`，即把原生缓存、整套视图、相同可见窗口和提前准备同时给对手。混合训练的 `Bstar-mix` 在同一混合 dev 分布选一个可实际部署的固定后端或预先定义的路由策略。若按生态选择后端，冻结映射、路由逻辑和切换开销，并让全部方法共享同一知识边界。不得在 test 上逐任务取最快时间拼成一套系统。按语言报告未支持任务与 fallback 时间，所有方法强制重新执行评分测试。

<a id="matrix"></a>

## 10. 逐项实验矩阵与计时协议

### 10.1 通用规则

**先冻结，再跑。** 把下表与附录 B 的默认值展开成逐行 `matrix.lock.jsonl`。每行指定 `experiment_id, block_id, method, profile_set_sha, task_order_sha, seed, replicate, concurrency, k, visibility, fg_slots, capacity_bytes, capacity_inodes, initial_state_sha, hardware_class, timeout, protocol_id`。同一 block 只切换研究因素。任何削减、变更或未支持组合必须保留一行状态，不能从矩阵消失。

- `cold-deploy` 为从未拉取镜像/未准备环境进入可用状态。包括下载、展开、构建、生成图和初始化。明确源码/工具链是否已存在，另给把它们也算入的总账。
- `cold-views` 为已拥有同一组源码、工具链和受控软件源，但 PM cache、额外 CAS、root store 与整套 view 为空。镜像组若已预拉则标 warm Docker。单独呈现不同起点，不能把它们标为对等冷启动。
- `pm-warm` 只预置一致的包缓存，仍需安装。`partial` 按预冻结计划预置部分对象。`all-warm` 已持有所需正确视图或镜像。按预热成本、冷批时间、稳态批时间和累计 T 批成本分别展示。
- 系统页缓存与应用缓存是不同变量。使用独立目录和新命名空间，记录页缓存限制和运行顺序。相同 base 时可采用固定的本地 registry 只读快照以控制下载噪声，各方同样可用并单列真实 upstream 网络复核。不能将共享机器重置为全局冷状态。
- 每个微测条件先做一次不计入的 warm-up，用独立目录，正式 cold 重新建立空状态。每个配对块随机轮换顺序，两方法用 AB/BA，更多方法用平衡轮换。保留重复编号、节点、顺序、温度、其他负载和时间段，不同时运行相互争抢 CPU、GPU、磁盘或带宽的比较组。

### 10.2 工作包、规模和交付

| ID | 具体操作 | 正式规模与主输出 |
|---|---|---|
| E00 恢复与基准 | 附录 A、平台探测、原始数字重算、缺失输入确认 | `legacy.json`、`w30.json`、`capabilities.json`、数字差异与版本表 |
| E01 存储 | 64 profile 逐项清点，B0/B2/B4/B6/B7、P2、F11，报告原生与 image-extracted 两路 | 三次独立计量或受控快照差。每 profile、全体唯一物理字节、准备峰值、有效覆盖和 bytes/task |
| E02 保真 | 第 5 节的历史 240 对、65 候选、四文件并集、≥300 新预测和独立外部测试。直接与混合分开 | 保存全行。所有正式后端通过同一参考资格，分层报 FP/FN、异常、reward 与组内差异 |
| E03 沙箱并发 | 四项目固定命令、8 profile 与覆盖 JS/TS/多 PM 的新混合队列。按第 9 节跑全部适用后端 | N=1/16/32/64/128/256，每可行格 5 次。4 项/混合主结果，2 项 rootless 历史复现另列 |
| E04 P2 | W30 冷 D0/F00 三轮配对复现，W90 三个历史 seed 分别测冷/热，W500-natural 与 stratified | W500 每组 5 个独立到达序列，每序列 3 次配对。warm/cold 均给同口径强基线 |
| E05 跨任务复用 | Wpair 双向，真实 Wmulti，W30、W500 低共享对照。逐对象打点并比较完整安装 | 每真实方向至少 3 轮，Wmulti 按 5 个到达 seed × 3 次。列 lookup、consume、跳过、节省 CPU/字节、实际 wall |
| E06 联合调度 | F00/10/01/11、F11-E、Shadow、Flat、Flat-Cost、NoCost、NoJoin 和经典策略，见 10.3 | FIFO、合法重排、在线三个面板。报告配对和交互项、实际调度改变、p95 等待与资源预算 |
| E07 固定动作 | 来自 3B 和 7B 的真实多轮轨迹，全部可比后端交叉 replay | 每模型至少 512 条轨迹，回放 N=32/64/128，资源允许加 256，每格 5 次，保存首个分歧点 |
| E08 高并发 vLLM | B0、Bstar、F00、F11 同步训练，B4-P2 若没入选也跑短程。记录实际并发和饱和点 | 每模型 N=32/64/128/256 短程 10 个更新窗口，3 个配对种子。N 不可行保留失败原因，不能冒充实际并发 |
| E09 长周期质量 | 第 11 节完整训练，独立官方评估，不改训练日程 | 3B 默认 200 步 × 5 seed，7B 100 步 × 3 seed，四方法。学习曲线、最终质量、吞吐、成本及不确定性 |
| E10 外部泛化 | Wpoly 和 Wmsb，按第 4.4 节分别执行 | 外部覆盖率、三状态一致性、环境切换、官方分数、共享机会、真实耗时、fallback |
| E11 隔离与故障 | 第 6 节 I01–I13，长稳态、清理与 kill/resume | `isolation_matrix.csv`、`leaks.jsonl`、`recovery_report.md` |
| E12 复现与改稿 | 清洁目录重建，检查配对、论文数字、图、配置、许可证和脱敏 | 可运行复现材料、论文源码与 PDF、结果报告、中文交接结论 |

**扩大覆盖时的顺序。** 4 个旧项目的固定命令从 `src/exp3_concurrency_32c.py::BENCH_PROFILES` 读取，在官方镜像核实 dayjs 的 `test/display.test.js`、axios 的 `test/unit/utils/utils.js`、async 的 `test/apply.js`、pdfkit 的 `tests/unit/font.spec.js` 确实有有效断言。再加入多根、TS、pnpm、Bun。若某个运行器缺失，报告该格未覆盖并继续其他格。每种方法都必须执行相同测试量。微测不得把“退出码为 0 但零断言”计作通过。

**工作量控制。** 下文指定的切片和关键交互均要执行。不要把所有参数做无穷笛卡尔积。先做机制可用与正确性，再排定长跑。有限资源下优先把所有正式方法在同一配对块跑全，再扩规模。中断的格子保留，不允许仅跑预测有利的一侧。

### 10.3 复用、k、容量、负载的具体切片

1. **参考点。** k=2 后台工位，前台 f=1，FIFO-known，空 view 与 PM 缓存，容量足以保留当前工作集。D0 无提前准备，`k=0` 必须与 D0 语义对齐。不要把“第一个 profile 同步构建”无意改成全批预装。历史 W30 的 P2 是首个 profile 就绪后再启动后台，剩余按首次需要顺序。另加 cold-start-all-workers 作为独立策略。
2. **k 扫描。** 在 W30、W500-natural、Wmulti 上对 first-need、F10、F11 做 k=0/1/2/4/8。k=0 时禁止 prefetch，保留是否能细粒度复用这一差异。报告 CPU 争抢、磁盘队列、安装时间、测试减速、关键等待、峰值空间、浪费预取与吞吐。区分“增加工位”和“同样总核数下改分配”。
3. **命中率扫描。** 分开控制整套 view 初始覆盖、root 对象初始覆盖和原生包缓存。目标为 0/25/50/75/100%。按冻结的稳定哈希选对象，若有依赖则连同闭包预置。按 unique profile 和请求频率分别给实际初始比例。同一对象在后续运行自然命中，不伪造指定 hit rate。对整套 100% warm，图可出现净开销，保留结果。
4. **容量扫描。** 先重现历史 1/2/4/8 套完整视图的 LRU 对照，仅用于整套策略。主实验转换成字节预算 10/25/50/100% 的固定参考工作集，底数为相同请求完整、独立预装内容的唯一计量值，所有方案使用相同绝对字节上限。另计 inode 和临时工作区。遇到单对象超预算按预定义 bypass，记录阻塞。
5. **并发与负载。** 前台 f=1/4/16/32，后台 k=1/2/4。系统实验区分闭环固定在途数和开环固定到达率。用独立 dev 的 F00 在目标硬件测 `μ_ref`，固定各方法共享的 0.5/0.8/1.0/1.2 倍到达率和突发模式，记录输入、排队、拒绝、完成与排空时间。过载的测试采用固定有限请求数和统一截止，未完成标删失。
6. **可见窗口和顺序。** W=1/4/16/64/全部已知，分别测试真实/随机、同 profile 聚簇、交错轮转、Zipf 压力和突然切换工作集。合成到达分开报告。新轨道优先锁定 W=16、容量 25%、k=2、f=4 作为受限参考点，真实全局 FIFO 另作无重排对照。
7. **指定交互。** k∈{1,2,4} × 前台∈{1,16} × 初始 view 覆盖∈{0,50%,100%}，固定其余参考点。另做容量∈{25%,100%} × W∈{1,16} × 真实低/高机会队列，比较 F00、F10、F01、F11、Flat-Cost 和合法 C3。全套策略集中在参考点和受限点，其他单因素切片至少 F00、F11 及最强合法启发式。每个新切片至少 3 个配对到达 seed，主结论适用 5 seed × 3 次。
8. **历史 provider 复核。** 保留 P3-R 全局准备屏障、P6 屏障+流水、P7 分 profile 两次物化、P8 单遍缓存代理。以原脚本核对真实语义，迁移到相同 CoW 下，W30 冷启动每组 3 次。记录完整前置开销、用户首个可执行时刻和 registry 字节。若不能复原，旧数据标成历史探索并从新因果链移除。

### 10.4 存储和环境时间边界

- 在专属空镜像存储或可审计的独立卷上取前后增量。镜像 virtual sum、共享层去重、实际增量、压缩传输分别列。报告源码、PM cache、工具链、archive、workspace、manifest、lower、upper/work、生成物、日志和 peak。reflink 共享 extent 不可简单叠加 `du`。优先隔离卷空间差并用文件系统原生接口交叉核验。不能测唯一物理量时标成估计。
- 分别计 regular files、directories、symlinks、unique inode、逻辑字节、分配字节和磁盘写入量。标明 GB 或 GiB。报告存储覆盖的实际可执行任务数。未真正运行的存储推算不能冒充原生准备结果。
- 生命周期事件至少有 `arrival, admitted, queued, preparation_begin, ready, workspace_created, patch_applied, first_exec, test_end, reward_end, cleanup_end, background_drained`。所有 wall 用单机 monotonic clock。跨机总时间由协调者测量，服务端时长只用于阶段分解。保存 trace ID、时钟校准与误差，禁止直接相减不同主机的 monotonic 时间。
- `TTFE` 从统一开始时刻到首次有效执行开始，包含正式协议规定的全局准备。`TTFR` 到首个有效结果。`batch_wall` 从释放首项到最后应计清理与后台 drain 结束，异步部分单列前台关键时间。另报每个 session 的 queue/prep/test/cleanup p50/p95/p99、最慢组、有效完成数、失败率和每小时完成数。
- `blocked_wait` 同时覆盖按需同步构建和等待 future。分别报告执行关键路径等待、累积任务等待与准备 worker 工作量。并发 span 重叠不得相加冒充总时间。预取已完成但从未消费的对象，计入废弃构建、字节和时间。

### 10.5 固定 action trace 的操作细则

1. 从两个模型、多个模型状态和两个以上生成来源收集真实动作。冻结后执行所有系统的交叉回放，至少包含只读检查、成功/失败编辑、测试、反馈重试、提前结束、未产生补丁和超时。不要把已有四份最终补丁当作完整多轮轨迹。
2. 每条存 `trace_id, task_id, policy_version, model, seed, prompt_hash, turn, group, candidate, observation_hash, action_type, payload_ref, patch_sha, input/output_tokens, original_delay, cwd, expected_tree_hash, expected_test_ids, outcome`。完整 payload 在受控目录，发布时除密。记录哪些操作依赖前一步输出。
3. **环境回放**直接送相同动作，无模型、无人工 sleep，测纯 sandbox。**时间保持回放**以同样的冻结请求到达与生成间隔供给动作，观测重叠与排队。**真实训练**重新生成，允许轨迹不同。三者分表。若做真实冻结模型推理回放，必须记录实际 token 和是否真的执行 GPU 计算。
4. 每一步比对 action 的实际效果、rc、规范化 observation、树摘要和断言集合。相同初态下首次分叉立刻写 `divergence.json` 和两侧上下文。动作不再合法时停止该条反事实回放，计入分叉率、未完成数与已耗成本。禁止把参考输出注入被测后端假装成功。
5. 每个 block 的 trace hash、动作数、测试工作量和 timeout 策略必须一致。做逐条配对及整批 wall 分析。固定回放能归因环境差，真实训练能说明整体收益，不能从一个推算另一个。

<a id="v2-matrix"></a>

### 10.6 V2 新增工作包 E13–E20

E13 与 E00 一起启动。E14 在第 6 节的最低隔离与独立参考就绪后开展。E15–E19 的每个正式条件继承原实验的有效性、能力核验、超时、同机、等预算、重复与配对要求。E20 将跨语言发现和主线证据交给 E12 生成最终稿。按依赖推进，编号不代表要等到 E12 完成才开始。

| 工作包 | 最小可执行工作 | 通过验收需要提交什么 |
|---|---|---|
| **E13 数据与流量普查** | 第 4.5 节所有入口、原 JS/TS、5 个非 JS 的 SWE-smith 入口、Multi-SWE-RL、4 个外部评测入口及 Git/CI/训练记录。分来源、生态和仓库清点 | 来源锁、可训练与封存评测名单、覆盖漏斗、搜索边界、拒绝及缺失。无法读取的分片也要登记 |
| **E14 跨生态适配和保真** | 每新增来源×目标语言先 5 题参考 smoke，适配器做第 7.6 节的八类检查。能还原的正式任务跑对应原始态、修复态和冻结预测 | 分语言的 reference 结果、断言、FP/FN、异常、污染检查、隔离、fallback、独立重建差异。具体入口不可用时继续其他入口 |
| **E15 三项机会及构建验证** | 三个指定非 JS 历史对逐一尝试。各正式生态做自然序列、机制样本与反例，父子双向每方向至少三轮。执行 8.7 的下载拆分 | 总搜索量、同链机会率、实际消费、原生缓存覆盖、节省与浪费、所有未命中原因、输入变化后的失效与重建 |
| **E16 三因素主实验** | 原 JS/TS 加第 4.5 节正式非 JS 生态。主面板每个完整窗口跑八组，固定初态和预算。加入 Native+P2、Flat、Flat-Cost、C3、最强合法启发式、同机强系统 | `factorial_blocks.parquet`、`contrasts.csv`、同链事件、关键路径、费用、失效反例。只在有完整配对与合法选择的范围解释交互 |
| **E17 混合与在线队列** | 至少一条单生态自然流、一条跨生态混合流、一条低机会流。以受限点和宽松点复测，增加真实时序及第 10.3 节负载切片，保留过去和未来的可见边界 | 端到端延迟、p95/p99、排空、拒绝、慢组、错失准备、过期对象、各语言吞吐与公平性。实际与构造混合流分表 |
| **E18 独立跨 benchmark 与动作回放** | 原 E10 之外，四个外部入口按第 4.5 节做非 JS 预测与官方判分。对每个正式非 JS 生态另计划 ≥128 条不同真实多轮轨迹，N=32/128 配对回放至少三轮 | 任务级真实预测、每套上游评分、环境一致性、覆盖、回退、动作分叉、逐仓结果与去重汇总。回放不足写实数 |
| **E19 多语言真实训练** | 独立于 E09，按第 11.6 节先做混合训练资格、短程八组与强基线，再做配对多种子训练。保持测试集封存与策略同步 | 各生态实际份额、真实 release 到 barrier、GPU-hour、有效更新、同链触发与训练质量。训练不可行时保留阻碍并先完成 CPU/回放 |
| **E20 复核与改稿** | 在独立确认集复验主效应、删项、交互和边界，复算跨来源、未见仓、低机会、逐生态结果。用另一干净目录重建所有新表 | 第 14.3 节的证据及正文段落、生态支持表、`claims.csv`、强对照缺口、完整或部分完成声明。交 E12 汇编 |

### 10.7 E16/E17 的配对规模与成本控制

1. **先跑同一小块全流程。** 每个正式生态先用开发清单的一个完整窗口，运行全部八组、一种原生强基线、一种平面缓存与一个强启发式。检查 `ARS` 位、真实动作、输入哈希、退出分类、预算和计时。试跑记录只用于校准和发现工程问题。
2. **主面板。** 优先 `X-natural` 与有真实记录的 `X-live`。配套 `X-history`、`X-opportunity`、`X-low`。默认受限点 `W=16, f=4, k_max=2, 容量=25%`，初态 `cold-views`，固定 LRU。每个可置换的正式母体 5 个到达种子，每种子 3 次配对。严格时序流保序，用至多 5 个预先选定的独立时段，每段重复 3 次，不足时全报。不能给同一条历史流换 5 个名字。
3. **预算核算示例。** 一个可置换面板、一个主点仅八组就有 `8×5×3=120` 次队列执行。三种非 JS 生态加 JS/TS 合计四个面板是 480 次，另计强基线、时序与其他初态。以校准后的逐生态耗时、峰值和失败重试估算，不把示例当固定总数。附录 D 提供单面板的预览。
4. **次面板。** 宽松点为相同任务与工位、容量 100%、可见范围仍然合法。另测 pm-warm 和 all-warm。次要切片至少保留 F11、F00、D-RS、F01、F10、Native+P2、Flat-Cost、最强合法启发式。有交互结论的切片必须补全八组。原 E04–E06 切片不删减。
5. **时间线与公平性。** 每个方法用同一批次完成屏障。按实际调度成本计入解析、构图、成本查询、锁、挂接、验证和清理。记录最大和 p95 排队时间、最长旁路次数、按语言和项目的减速、低频组饥饿及超时。若吞吐提高依赖延迟少数大型环境，明确展示代价。
6. **容量不足的处理。** 按“先覆盖每个生态最小完整块，再增加独立块与技术重复，再跑次要扩展”分批排队。预算不足就输出缺格和恢复命令。已锁定却未执行的行不能消失。既有 E09 的 GPU 预约和跨语言 E19 的新增预算分账，禁止相互挪作完成数。

<a id="rl"></a>

## 11. P0 高并发 vLLM 与真实长周期 GRPO

### 11.1 先做可比较的训练器

- 保留 `legacy-hf` 用于复现。新增 `vllm-sync`，共享任务、prompt、动作解析、环境接口、终止规则、奖励、更新与计时。不要用“旧 HF + Docker”对“vLLM + NodeLite”作为环境加速结论。所有正式组都使用相同 vLLM。
- 模型使用 [Qwen2.5-Coder-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct) 和 [Qwen2.5-Coder-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct)。固定模型、tokenizer、chat template 和 generation config revision。匹配 EOS、pad、左截断策略、停止条件及上下文上限，严禁无提示截掉最后一次反馈或把 padding 算进损失。
- 可在现有 PyTorch/PEFT trainer 上改造，或使用成熟的 GRPO 框架，先把单步行为和原实现逐项对齐。不同训练后端要用相同算法和相同 microbatch 规则。参考 [vLLM 的训练接口](https://docs.vllm.ai/en/latest/training/)、[权重更新](https://docs.vllm.ai/en/latest/training/weight_updates/)、[LoRA](https://docs.vllm.ai/en/latest/features/lora/) 与 [TRL 的 vLLM 集成](https://huggingface.co/docs/trl/main/en/vllm_integration)。以实际固定版本 API 和集成测试为准，避免直接套用跨版本参数。
- 训练器和生成服务位于受控作业环境。权重与 adapter 更新接口仅训练进程可用。首选验证过的原生同步或版本化 adapter 加载。若只支持重建引擎，先做可用性对照，完整计入同步和重建时间。绝不让 rollout engine 长期停留在 base 权重。
- 将 `generate_batch` 抽象为可返回 prompt token IDs、逐 token 生成 ID 和行为 logprob、finish reason、策略版本、请求 ID、TTFT、总延迟与错误状态的接口。服务支持连续批处理，按 ID 回填，不能依赖响应顺序。请求批量 N、vLLM 实时活跃序列、同时就绪 session 和实际运行测试的数量分别采样。

### 11.2 同步语义与真实更新验收

每个逻辑 step 固定一个策略快照。执行下列顺序，记录每个 barrier。准备下一批**独立于模型输出且已向各方法公开的环境**可单设 overlap 实验，禁止提前采样下一版本模型。

1. 从版本 `v` 的 trainer 同步模型或 adapter 到所有 rollout worker，确认 ack、版本摘要和固定 probe 的 token/logprob。旧请求排空，无法确认版本立即暂停该训练组。冻结参考模型与旧策略是两个对象。
2. 取预先锁定的 B 个 prompt，每题 G 条候选，`N=B×G`。调度仅改变合法的环境准备、接入、执行顺序。相同题的初始提示如果只读取一次，所有方法均使用同一规则，读取和测试不得给候选 0 留下额外可变状态。
3. 对每一轮，记录实际 history、生成 token、环境反馈和 termination。有效动作在私有会话执行。检查编辑确实改变指定内容，处理多位置匹配、路径越界、换行与替换字符。旧版 `test ... | tail` 可返回 tail 的成功码，改为收集完整进程退出码后再截断展示。失败编辑的重试应恢复到相同 buggy 状态，保留事件。
4. 获取最终候选的真实 diff，包括允许的新文件、删除和已暂存变更。不要依赖 API 截断的 8,000 字符 stdout 或单一 `git diff`。用可信通道传输原字节、大小和摘要，逐条核对。把 candidate 在新鲜评分环境应用一次，避免模型修改测试、缓存或之前的临时文件影响判分。若只按 live 工作区评分，另做 fresh replay 检查并报告差异。
5. 统一判分后按原始 `step/prompt/group/candidate` 排列。所有组验证完成才更新。基础设施异常先在相同策略版本重试，重试/回退时间都计入。无法恢复则按冻结规则整组作废、重采或中止该 step，保留首次失败。禁止把未完成轨迹删掉后重算一个较小的组。
6. 训练前存实际行为策略的 token logprob，明确是否已应用 temperature、top-p、top-k 和采样约束。trainer 按同一 token IDs、mask 与已声明概率定义重算 old 和 ref。保存 rollout 与 trainer 的差、ratio 分布、非有限值与截断频率。若生成与训练分布不一致，选择经验证的一致策略分布或冻结版本支持的采样偏差校正，写出公式和配置。不得把 raw softmax 当作截断采样后的精确行为概率。
7. 执行真正的 backward、梯度累积、clip 和 optimizer step。对非零优势的健康组验证可训练参数有梯度并实际变化，再同步到 `v+1`，对所有 worker 校验。若整批零方差跳过更新，记录 scheduled step、applied update、原因与耗时。不得用反复补采来掩盖低信息量。
8. checkpoint、事件与状态按第 13 节原子落盘。保存当前队列、缓存模式和政策版本。最终模型交由独立官方 Docker 评测。禁止在训练期间用 test 指标选 checkpoint。

**建议的 GRPO 约定。** 先用第 5 节统一的 reward。以同题 G 个候选总体标准差计算 `A_i=(r_i−mean_group)/(sd_group+1e−4)`，零方差组 A=0。行为概率与 reference、old、current 的定义要能在代码中逐项定位。对有效模型生成 token 计算 `ρ=exp(logπ_current−logπ_old)`，使用 `min(ρA, clip(ρ,1−ε,1+ε)A)` 与明确的 KL 正则。采用旧代码估计器时记 `d=logπ_ref−logπ_current`、`KL_sample=exp(d)−d−1`。若另需行为分布校正，将其与 PPO ratio 分开记录。统一 reduction 为每条轨迹内有效生成 token 平均、再按候选/组平均，或预注册等价约定。prompt、环境反馈和 padding 不反传。若从旧“非零优势的每 turn 等权”改为按轨迹归一化，单列协议差异，保持所有主组一致。

**必须有训练单元测试。**

- 手算两组小 reward，验证正负优势、零方差、正负 clip 区间、ref 禁用 LoRA 的前提和 mask。检查混合精度下的 finite、梯度范数、KL 与学习率。单次同策略前向 ratio 接近 1 属预期，不能仅凭 clip 率宣称策略在学习。
- 有效更新前后计算可训练参数摘要，确认参考保持不变。固定 prompt 的生成服务值应与同步后 trainer 接近。容差使用相同 dtype 的已知正确副本校准并预先冻结。贪心文本相同不能单独证明权重同步。故意发送旧版本标识的合成数据，验证拒绝。
- 用 2 题 × 2 候选 × 2 轮做端到端 smoke，包含可成功修改、有失败反馈再修正、无效补丁和超时。至少连续跑 3 个非空更新。对比无中断和断点续跑的 step、组、参数摘要或数值容差。
- 消除 `--skip-base-eval` 对训练 RNG 的隐性影响。训练、开发、最终评估和调度各用独立 RNG。记录 Python/NumPy/PyTorch/CUDA/各 rank/采样器状态。题序必须随 seed 确实改变，但同一 seed 各个方法题序完全相同。

### 11.3 两阶段参数和规模

下列数值是建议起点。旧版值来自论文 Appendix A 和脚本，二者冲突时用运行日志与完整配置判断。新默认值须在资源与功效检查后、看正式结果前冻结。

| 参数 | 旧版复现 | 新正式方案 |
|---|---|---|
| 模型与精度 | Qwen2.5-Coder 3B/7B Instruct，bf16 | 相同模型、固定 revision，bf16。其他精度单列 |
| LoRA | r=32，alpha=64，dropout=0 | 相同，作用 q/k/v/o、gate/up/down projections。保存 target modules 和 trainable 参数数 |
| 优化器 | AdamW，weight decay 0.01，梯度 clip 1.0 | 两侧一致。初始 3B lr=2e−5，7B lr=1e−5，ε=0.2，β=0.02。旧代码默认 lr 不代表实际运行参数 |
| 解码 | 训练 T=0.85、top-p=0.95。2 turns，每轮 448 个新 token | 先对齐 legacy，主训练默认 4 turns、512 新 token/turn，先查多轮动作有效率。采样概率定义、上下文和偏差处理在 dev 定版 |
| 并发 | 3B 为 8×8=64，7B 为 4×8=32 | 默认 B=16、G=8、N=128。E08 另测 B=4/8/16/32、G=8。更高并发作为扩展 |
| 3B | 12 步、seed 2027 | 200 个计划 step，seed 2027/2028/2029/2030/2031 |
| 7B | 6 步、seed 2027 | 100 个计划 step，seed 2027/2028/2029。资源和功效允许优先升为 5 seed，扩展规则预先锁定 |
| 正式方法 | Docker 与旧 warm NodeLite | B0、Bstar、F00、F11。F11 固定 LRU。F11-E 若额外运行独立标注，不偷换主方法 |
| 评估 | 24 题的 Base/Final | 独立官方环境。共同 base、每 25 步 dev、统一固定末步 test。greedy Pass@1 与 T=0.6 的 sampled Pass@4 分列 |

**总量检查。** 四方法默认 `4×(5×200+3×100)=5,200` 个计划训练 step，N=128 时是 **665,600 条计划训练轨迹**，32 次训练运行（同一 seed 跨方法配对）。另计 E08、评估、重试和恢复。先做小规模试跑测预算。不把这个数当作已完成的工作量或硬件承诺。

**预算调整顺序。** 优先保留方法配对、两个模型、独立测试、真实权重同步及高并发验证。若单机不足，先采用授权的多卡分工、梯度累积或分批环境服务并明确实际并发。分阶段先完成每模型每方法 3 个 seed × 100 steps，3B 原定前 3 条可从 100 继续至 200，若调度器依赖总步数则起始配置即按 200 设置。再补余下种子和切片。N=128 无法承载时取该模型全部对照都能稳定运行的最高共同值，N=64 以下须标“未充分验证高并发”。任何缩减保留未完成清单和续跑预算。不能把短跑标成长周期完成。

### 11.4 真让图和调度进入 RL

- `warm-all` 测同样预热后的 rollout attach 能力，`natural-training` 使用真实训练数据、初态及预冻结容量，首批和稳态都计入。`constrained-training` 在统一有限容量下复测至少 3 个配对 seed 的短程或完整训练，并明确长度。主 E09 使用 natural-training，不能每步人为清空缓存。
- 所有条件都让 F00、F11 环境请求进入真实 `plan → prepare → attach` 路径。每个 step 记录不同 profile 数、整套命中、跨任务/跨提交确认命中、等待在途、错失预取、实际 dispatch 改变数、回退及关键等待。只挂载预制 W30 视图时，不能给图或调度记训练加速。
- 某个 batch 如果只包含同一个 profile 或全部 warm，单列为无机会块。训练中若跨 profile 机会为零，仍完成真实负结果。另用实际可训练、允许使用的多提交训练任务做机制补充，独立报告。严禁把 Wpoly/Wmsb 留出题拿去做训练。
- 对 3B、7B 均运行 HF/小并发参考和 vLLM 端到端对照。高并发 pilot 可同时测两种范式，即同步分阶段和同版本内流式交错。不同方法须使用相同的真实 exposure 和 overlap 权限，禁止把架构差当作图收益。

### 11.5 监控、吞吐和最终评测

每个 epoch/step 至少记录总墙钟、model load、warmup、准备、排队、prefill、decode、环境动作、等待、评分、update、权重同步、checkpoint、cleanup、重试、评测与 drain。**总计时用协调者实测**，异步 span 另画时间线。给出 train-only、包含初始化与收尾的 job wall、含定期评测和失败恢复的总成本。不得从各组件差值直接推导端到端收益。

- 以 0.2–1 秒采样 GPU utilization、显存、功耗、频率、可用时的计算活跃度，区分训练卡与推理卡。同步采 CPU、RSS、IO wait、磁盘 bytes/IOPS、inode、FD、页错误、网络、服务队列、活跃请求、prefill/decode token 和 KV 状态。记录监控开销并对各方法相同。GPU utilization 低不自动等于在等环境，用明确 barrier 事件求交集。
- 输出 scheduled/applied update 每小时、有效轨迹每秒、有效轨迹每 GPU-hour、每秒输入/输出 token、每轨迹 token 与 turn 分布、成功修复每小时、有效 step p50/p95、慢组和中断。GPU-hour 分母含分配但等待的 trainer/worker，不能只用 active 时间。
- 真实训练按相同计划步数与任务序列比较，再报告固定时间预算下的有效进度。若有预注册的开发集目标，补 time-to-target，未达到按删失报告。失败/重试不可消失。不能后看结果再选一个恰好有利的时间点。
- 同一个独立评分集对每个模型的 base 和预先指定末步评估，统一 1 次 greedy 和 4 次 sampled，保存原始预测、ID、开销和正式报告。Pass@4 在恰好 4 次时是至少一次解决的任务比例。若 n>4，按每题 `1−C(n−c,4)/C(n,4)` 聚合。单列无效生成与基础设施未判定。报告同一任务的 paired transitions 和模型学习曲线，平均训练 reward 不能代替最终质量。

<a id="v2-rl"></a>

### 11.6 E19　让三项机制真正进入跨语言 GRPO

**这条线在原 E08/E09 之外运行。** 先保证已有 JS/TS 实验可续跑，独立估算新增资源。若出现跨生态数据或算力阻碍，原任务继续推进。多语言 CPU 结果只能支撑系统层结论。要在摘要中写多语言 RL 收益，必须有真实生成、执行、评分、非零权重更新和独立留出质量。

1. **训练池资格。** 从 SWE-smith 各语言及通过许可、来源与评分核查的其他训练来源构建 `X-train`。每条都要有可用题面、合法 buggy 起点、独立的有效测试、资源闭包和隔离检查。排除所有外部评测条目、已知解答的同源变体和只含构建历史的记录。对不能提供可靠奖励的生态仅做 E14–E18，单列训练覆盖缺口。
2. **任务混合。** 主线优先保留真实训练池的自然频次，按冻结的整段抽样日程检查 JS/TS 与至少两个非 JS/TS 生态的实际覆盖。再做独立的分层机制短程，默认 JS/TS、Python、Java 和一个可用的编译生态各 4 个 prompt，每个 prompt 8 条候选。比例是人为设定的实验条件。真实池中缺少某层时，提前冻结替代层与实际比例。禁止根据候选耗时提前丢弃慢题。
3. **输入与机会。** 固定任务、prompt 信息、候选索引、策略版本、工具预算和奖励协议。调度器只能看当前 step 已释放的环境需求。未产生的编辑和测试命令不能提前推断为已知输入。记录预取发生在 prefill、decode、其他组的环境操作还是不可覆盖的空闲期。一个 task 的 8 个候选共享初始视图仅记 L1。
4. **验证同步。** 选每个入组生态至少一题，在原生环境和优化环境分别执行相同的固定补丁。核对 group 索引、奖励、组内优势、无效轨迹、策略版本、旧策略 logprob、权重更新与恢复。若有奖励错误，隔离对应生态并修复，按第 5、11 节重跑，不能通过“失败记零”制造训练信号。
5. **短程阶段。** 默认 3B，八组加 B0、Bstar-mix 各跑 3 个配对 seed × 10 个计划 step，B=16、G=8、N=128。使用上面的分层机制日程检验各开关在训练时是否真正生效，报告有效更新、实际并发、等待、改派和同链触发率。短程只支撑路径验证或短程效果。
6. **确认阶段。** 在自然混合日程上独立从共同初始检查点启动 3B，B0、Bstar-mix、F00、F11 各 3 个配对 seed × 100 个计划 step，默认 N=128，沿用第 11.3 节共同超参、每 25 步 dev 与固定末步评估。若主张某个删项对长周期训练必要，再补对应配对删项臂。7B 的跨语言扩展按独立预算预注册，不能借原 E09 的 7B 结果代替。
7. **质量与成本。** 每个生态独立用官方参考评分。训练中固定每组归一化范围，语言间禁止按观测奖励临时调权。分别报告各语言和整个混合池的宏平均、按冻结自然频次加权结果、失败/超时、学习曲线、有效更新与 GPU-hour。总体结果不能掩盖单一生态的退化。第 12.2 节的功效和非劣要求仍然适用。

**新增计划工作量。** 短程 `10×3×10=300` 个计划 step，确认 `4×3×100=1,200` 个，合计 **42 次运行、1,500 个计划 step、N=128 时 192,000 条计划轨迹**。两阶段使用不同任务日程与独立 run ID。以上未含校准、测试、故障重跑或可选扩展。若正式冻结后改变规模，用新协议重算，保留原提案与差异。

## 12. 统计计划、判定规则与不可归因条件

在 `protocol.lock.json` 记录主假设、对照、分母、剔除规则、主指标、统计单位、种子、功效检查、实用差异门槛、调参范围和停止条件。以下建议供首次锁定。调整必须发生在正式结果之前。

### 12.1 配对与置信区间

- 本地性能按同机型、节点、相同队列、到达、初态、资源和同轮配对。对完整 block 算 `speedup=T_base/T_new`、`saved_s=T_base−T_new`、`reduction_pct=100×(1−T_new/T_base)`。报每轮值、配对中位数、几何平均速度比及区间，写清究竟是配对汇总还是两组中位数之比。
- 重复同一队列的多轮是技术重复。先在队列内聚合，再对独立到达 seed 或仓库做 cluster bootstrap。建议 10,000 次，固定抽样 seed。仅 3 轮的结果给全部原始点和范围，不用几百个嵌套任务伪造显著性。报告 p95/p99 的实际样本量，小样本尾部分位标记不稳定。
- RL 的独立实验单位是配对训练 seed。给每 seed 指标、均值、标准差和配对差。保留同一 seed 的整条曲线。对评估另做配对任务/仓库分层抽样，并与 seed 层组合。同一题在各方法、各策略版本保持配对。训练步、token 或同组候选不得当独立种子。小 seed 数同时给 seed 级 t 区间或精确敏感性，不依赖一个过窄的 bootstrap。
- 评测器比对给有效与全请求两套分母，逐仓/语言误差与二项区间，聚类相关时给 cluster 结果。零错误时给单侧上界。独立 Bernoulli 假设下可用 `1−0.05^(1/n)` 作为 95% 上界，并标注独立性限制。对同一任务的两种状态、多个补丁不能简单假定独立。
- 缺失配对、OOM、超时、不同硬件、混入异常负载、回退都要保留。单列完成者时间、固定预算内有效吞吐和失败率。方法触发超时属于结果。外部故障导致一边中断时重跑整对，原 attempt 不删除。禁止只对慢的一侧换种子或按耗时删异常值。

### 12.2 “训练质量不受损”需要预先定义

1. 主质量指标建议为锁定最终检查点的官方 held-out Pass@4，Pass@1、resolve、reward、目标达成时间与未见仓库结果为配套指标。对每模型分别比较 F11−B0、F11−Bstar，F11−F00 用于内部增量。保持同一抽样模式和 token 上限。
2. 非劣界值建议先用绝对 **2 个百分点**作规划示例，必须在 dev 上根据可接受质量损失与统计功效写出理由后锁定。不能把 `0.02` 的 Pass@4 与训练 reward 差混用。若没有合理依据，报告区间，不宣称非劣。
3. 用 dev 的配对不一致率、题目簇和 seed 间变异估算功效。可先按不一致率 q、真实差近 0，用 `n≈(1.645+0.842)²×q/δ²` 做独立配对的粗规划。q=0.10、δ=0.02 时约需 1,547 个独立题对，尚未考虑多重比较和聚类。再用配对分层重采样模拟确认。500 题或 3 个 seed 不自动足够，优先增加独立题和种子，不能看完 test 再放宽 δ。
4. 对预先指定的非劣比较使用单侧 95% 下置信界，主比较多于一项时在预注册中固定 Holm 或同时区间校正。下界大于 −δ 才支持该条件下的非劣。区间跨门槛为证据不足，若上界也小于 −δ 则报告有实质退化。普通差异不显著不表示等价。
5. 如果基础模型和所有训练组几乎没有有效更新或修复率近零，即使两组相近，也只能证明了该低信号任务上的一致性。优先在 dev 修正无有效奖励、定位协议、采样、上下文或题目难度，并在冻结配置后全方法重跑。

### 12.3 哪些结果允许写进论文

| 预计结论 | 最低所需条件 | 证据不足时如何报告 |
|---|---|---|
| 准备更快 | 同一时间边界、同等功能、有效率可比、有直接配对 | 只写特定硬件/阶段的效果 |
| 系统提高训练吞吐 | 多次真实同步训练、同 GPU 预算、有效工作量和轨迹数据、配对区间 | 区间含 1 则报告不确定性。固定回放或准备速度不能替代 |
| 可跨任务复用 | 不同任务实际消费 L1/L2，分别提供证据 | 只有 L1 就只写完整 profile 复用 |
| 可跨 profile 减少重复构建 | L2 证据闭环、覆盖分母和失效反例成立 | 零消费写 `NOT_EXERCISED`。模拟命中或共用工具不计 |
| 图结构提供额外价值 | F10 对 Flat、F11 对 Flat-Cost 及同类强对照，展示收益与开销 | 平面缓存同样有效时说明图在该负载没有额外收益 |
| 联合决策缩短关键等待 | 调度选择和实际执行改变，优于同预算强启发式并解释关键路径 | 只重排没有节省则写效应有限，报告 C3 的真实表现 |
| reward 保真 | 独立有效判定、异常和覆盖完整，给 FP/FN、奖励、受影响的优势 | 仅子集成立时明确标出子集，保留差异清单 |
| 训练质量非劣 | 通过预注册非劣性检验且训练确有信号 | 不能说没有损害，可写观测差和置信区间 |
| 可泛化至 JS/TS | 两套外部 harness、真实 TS 与非 npm 环境有执行记录 | 仅报告已覆盖语言、项目和 PM，不从元数据推断执行范围 |

<a id="v2-stats"></a>

### 12.4 V2 如何判定三项贡献和协同

把三位下标 `T_ars` 定义为**同一配对块**在相同有效工作和同一截止规则下的实际秒数，越小越好。系统用批次 makespan，训练用相同更新计划的完整 wall，另报 barrier 和有效吞吐。使用加性秒数作为主交互尺度，必要时预注册 log-time 敏感性分析。下面所有差值统一规定正数代表节省时间。第 8.4 节的两位下标只针对 A=1。

| 问题 | 每个完整块内的估计量 | 怎样解释 |
|---|---|---|
| 提前准备在完整系统中贡献多少？ | `ΔA = T011 − T111` | 已有图和调度时，提前准备的增量 |
| 跨任务图复用在完整系统中贡献多少？ | `ΔR = T101 − T111` | 已有预准备与整套成本派发时，细粒度图的增量。进一步对比 Flat-Cost |
| 成本联合决策在完整系统中贡献多少？ | `ΔS = T110 − T111` | 已有图和预准备时，调度的增量。进一步对比 C3 等强启发式 |
| 三者一起的总效果 | `T000 − T111`、`T100 − T111`，以及相对 Bstar 的直接配对 | 分开与按需、成熟的 P2 和最强系统比较。三项删项差不能直接相加 |
| 开 P2 后，图与调度有没有额外收益？ | `I_RS(1) = T110 + T101 − T100 − T111` | 使用图后，调度能否多省一些时间 |
| 关 P2 后，图与调度有没有额外收益？ | `I_RS(0) = T010 + T001 − T000 − T011` | 按需状态下同一交互，保留无合法调度选择的标签 |
| 是否有独立的三阶交互？ | `I_ARS = I_RS(1) − I_RS(0) = T000 − T100 − T010 − T001 + T110 + T101 + T011 − T111` | 提前准备是否进一步增强图与调度的交互。正值表示该尺度下额外交互朝节省时间方向变化 |

同理轮换下标，给出 `A×R` 在 S=0/1、`A×S` 在 R=0/1 的条件交互。若报告平均主效应，对另外两位的四种条件差等权平均，写明目标分布。勿将平均主效应与完整方法删项差当同一个量。不得先对八组做不配对的中位数再套公式。

**分析单位与缺失。** 先算每个技术重复内的完整配对差，再在同一任务流内按锁定规则汇总。独立仓库、真实时间段、队列和训练种子的层次按第 12.1 节处理。相同题目重排只反映顺序敏感性。自然样本、机会样本、压力构造与独立确认分表。主效应族、三个删项、三阶交互和强基线比较在 dev 阶段声明主次及 Holm 或同时区间规则。报告配对数、效应量、区间、调整前后结论及实际意义阈值。

- 某方法超时、无有效测试或未完成时，保留全请求分母和该格原始状态。能算的成对比较单列配对覆盖，完整三阶交互只在满足八格共同可比性时计算。另报固定预算有效工作、删失与最差情形敏感性。不能提前删掉失败格再宣称整体优势。
- 用已知零交互的可加时间表做单测，例如 `T=100−10A−8R−5S` 时三阶项必须为 0。只给 `111` 额外减少 4 秒时，三阶项必须为 +4。若各开关均开启更慢也要保留负值。统计代码必须能够抓出位序颠倒、缺臂和重复块。
- **共同触发、删项有效、统计交互、跨生态成立、真实训练提速** 分成五条 claim。共同触发靠事件链。三个删项都支持正向增量，才能说在该条件下每项均有贡献。要说有正三阶交互，还需预注册尺度下可识别且调整后区间支持正向结果。仅三阶项为正也不能自动推出 F11 最快。
- 一次明确的非 JS 成功只支持该项目或生态。跨生态主张标明已独立确认的来源、仓库、生态和样本数。真实训练增益与质量非劣各走自己的检验。若 CPU 更快而 GPU 仍由生成主导，报告 CPU 节省和实测训练差，摘要不作 RL 加速承诺。

<a id="ops"></a>

## 13. 开发顺序、作业登记与中断续跑

### 13.1 顺序和并行安排

| 阶段 | 开始条件 | 该阶段结束时必须留下 |
|---|---|---|
| S0 固定基准 | 可读主仓 | E00，两份 JSON、Git diff、缺失材料与硬件清单 |
| S1 基础设施 | S0 | 配置与锁、统一事件、任务恢复器、独立 reference、最小隔离、单任务与回收测试 |
| S2 三条开发线 | S1 的基础接口可以使用 | CPU 线做 E01–03、异常逐条修复与所有适配器。图线做 Wpair 和调度。GPU 线在安全夹具上做同步/更新/恢复。资源互不争抢时同时推进 |
| S3 资格与校准 | 各实现有合法的 probe、单题运行和隔离证据 | E02 回归、Wpair 验证、CostDB dev、Bstar 选型、预算与功效、协议锁和 job 矩阵 |
| S4 正式实验 | 对应方法通过正确性、隔离与身份校验 | 优先起长周期 E08/E09，独立 CPU 队列完成 E04–07、E10、E11。外部任务的 reference 恢复可以更早开始 |
| S5 分析和复现 | 原始记录通过完整性校验 | 配对表、负结果、所有缺口、E12、英文稿及可复现包。完成一个块就可以先生成该块的报告 |

GPU 作业无资源时，做整套 CPU 跑通、验证器、轨迹回放准备、数据和图表生成。CPU 侧缺内核能力时，继续运行独立的官方参考与已验证的 rootless 路径。实例不兼容只隔离对应格，不把整个项目停在一个障碍上。

**V2 与既有阶段合并。** S0 建 E13 来源清单、搜索边界与评测隔离表。S1 接入多语言 adapter 和只读参考。S2 同步推进 E14、E15 与原三条线。S3 冻结机会面板、八组映射、每生态强对照、可见性、模型计划及资源分账。S4 用已通过资格的部分先跑 E16–E19。S5 执行 E20 后汇入 E12。保存每次决策及原因，禁止以“JS/TS 已经完成”关闭整个任务。

### 13.2 统一 CLI 合同，全部待实现

下列命令是你要在 `tools/nl.py` 提供的可执行接口。附录 A 以外没有假定它们已存在。先写 CLI 和 `--help`、输入检查、真实执行器、单测和 dry-run，再按顺序实跑。若采用已有框架，保留同名薄包装器。配置从附录 B 的 JSON 导出，机器私有字段另放 `$NL_WORK/site.json`，由 doctor 生成并解析真实配额。

```bash
cd "$NL_REPO"
export NL_PROTOCOL="$NL_WORK/inputs/protocol.proposed.json"
# V2 须先运行附录 B 和 D。使用合并后的协议，禁止缺文件时静默退回旧范围。
export NL_PROTOCOL="$NL_WORK/inputs/protocol.v2.proposed.json"
test -s "$NL_PROTOCOL" || { printf '%s\n' 'Run appendices B and D first' >&2; exit 1; }
python3 tools/nl.py doctor --work "$NL_WORK" --write-site
python3 tools/nl.py ingest --work "$NL_WORK" --w30 "$NL_WORK/inputs/w30"
python3 tools/nl.py discover --work "$NL_WORK" --protocol "$NL_PROTOCOL" --catalog all
python3 tools/nl.py split-audit --work "$NL_WORK" --seal-external --group-by-origin
python3 tools/nl.py reference --work "$NL_WORK" --suite legacy,new,poly,msb
python3 tools/nl.py reference --work "$NL_WORK" --suite cross-ecosystem,history
python3 tools/nl.py test --work "$NL_WORK" --suite unit,contract,isolation,verifier
python3 tools/nl.py test --work "$NL_WORK" --suite adapters,closure,ars,visibility,interactions
python3 tools/nl.py smoke --work "$NL_WORK" --suite cpu,graph,policy-sync,grpo,resume
python3 tools/nl.py qualify --work "$NL_WORK" --backends all
python3 tools/nl.py calibrate --work "$NL_WORK" --split dev --protocol "$NL_PROTOCOL"
python3 tools/nl.py opportunities --work "$NL_WORK" --rules "$NL_PROTOCOL" --freeze-panels
python3 tools/nl.py plan --work "$NL_WORK" --protocol "$NL_PROTOCOL" --check-factorial --dry-run
python3 tools/nl.py plan --work "$NL_WORK" --protocol "$NL_PROTOCOL" --dry-run
python3 tools/nl.py freeze --work "$NL_WORK" --protocol "$NL_PROTOCOL"
python3 tools/nl.py run --work "$NL_WORK" --pending --scheduler auto
python3 tools/nl.py status --work "$NL_WORK" --show-blockers
python3 tools/nl.py resume --work "$NL_WORK" --verify-artifacts
python3 tools/nl.py audit --work "$NL_WORK" --all
python3 tools/nl.py analyze --work "$NL_WORK" --paired
python3 tools/nl.py analyze --work "$NL_WORK" --factorial --coverage --critical-path
python3 tools/nl.py paper --work "$NL_WORK" --check-claims
python3 tools/nl.py reproduce --work "$NL_WORK" --clean
python3 tools/nl.py package --work "$NL_WORK" --redact --verify
```

每条命令必须有可追溯输出和非零失败码。`plan` 打印每个实验的行数、计划 GPU-hours、CPU-hours、空间、输入缺口与依赖，dry-run 不分配大作业。`freeze` 拒绝未解析路径、未定义 Bstar、无签名的输入和跨 split 泄漏，允许为独立工作包分批冻结。`run` 从锁文件读，禁止自动改超参。`resume` 默认只恢复未完成任务。`reproduce --clean` 在新目录中重建，不删除旧结果。

**新增 CLI 也由接手者实现。** `discover` 先锁发现边界再写来源台账，`split-audit` 检查用途、重复和可见性，`opportunities` 只用已冻结的静态规则与 dev 估计，禁止读取正式跑分。`plan --check-factorial` 检查完整八格、真实 provider、同版上游、逐生态强基线和三类资源预算。`analyze --factorial` 执行第 12.4 节的配对与单测。每次重新冻结提升版本号并保存旧清单。单个工作包权限、数据或能力不足时，登记 blocker 并分批锁定其余独立部分。

### 13.3 每次运行的目录和记录

| 相对路径 | 最低要求 |
|---|---|
| `manifest.json` | run ID、attempt、block ID、协议 SHA、Git SHA/patch 摘要、命令、依赖锁、主机分组、资源限制、dataset/model revision、镜像/源码/输入/队列哈希、开始时间 |
| `events.jsonl`、`spans.jsonl` | event_id、parent_id、source、seq、mono_ns、协调者相对时间、worker、session/task/step、事件、rc、duration、bytes、error |
| `tasks.jsonl`、`verdicts.jsonl` | instance、mode、candidate_hash、两端状态、测试计划、断言和完整失败集引用、reward、valid、fallback、reference_version |
| `objects.jsonl`、`commands.jsonl` | recipe key、内容哈希、producer/consumer、动作、实际执行/跳过、依赖、cwd、成本、pin、驱逐、跳过证据、clean build 比对 |
| `decisions.jsonl` | 当前剩余队列、资源与 in-flight 摘要、可见候选及分数、选择、拒绝、预测关键等待、耗时、实际执行关联 |
| `trajectories.jsonl`、`steps.jsonl` | 模型版本与权重摘要、采样种子、组与候选、token/action 数据引用、reward、advantage、mask、KL、loss、grad、step、同步耗时、checkpoint |
| `telemetry/`、`logs/` | 脱敏前原始 stdout/stderr、runner JSON、GPU/CPU/IO、服务监控和故障信息。原始记录只在受控位置保留 |
| `checksums.sha256`、`summary.json`、`DONE.json` | schema 版本、计划/实际/有效/重试数、退出码、文件校验和、验收结果。校验清单排除自身和最终标记，最后原子写 DONE |

**最少事件示例。** 以下仅示意字段关系。实现用真实哈希和时钟，示例禁止进入结果。

```json
{"event":"object_consume","run_id":"example","task_id":"B","producer_task_id":"A","profile_key":"B-key","producer_profile_key":"A-key","resource_kind":"install_root","object_key":"client-key","digest":"actual-content-hash","plan_id":"plan-B","skipped_action_id":"client-npm-ci","attach_span_id":"span-8","verify_id":"clean-B","hit_kind":"cross_profile","example_only":true}
```

### 13.4 幂等、失败与恢复

1. `run_id` 对规范化的协议、输入、方法、代码、机器类别、seed、repeat 等取稳定哈希，同一试验重试只增 attempt，不伪造独立样本。`block_id` 排除比较中的方法和方法特有配置，保留一切共同因素。集群有调度器则使用 job array 和并发上限。多机对共享文件锁支持不明时由单个协调者管理 SQLite，禁止多主机直接争写网络盘数据库。
2. 主状态为 `PLANNED / READY / RUNNING / VERIFYING / COMPLETE / FAILED / BLOCKED / UNSUPPORTED / INVALIDATED`。另设 `evidence_status` 记录 `SUPPORTED / NULL / NEGATIVE / INCONCLUSIVE / NOT_EXERCISED`。运行完成且无命中可标 COMPLETE + NOT_EXERCISED，不能把它写成机制已验证。
3. 暂时性 RPC、节点抢占、镜像源抖动允许最多 2 次额外自动重试，指数退避并计时。每次检查先前请求是否已成功，避免重复生效。确定性错误先固定最小复现后修。相同配置下的资源耗尽和方法超时是测量结果，降低并发必须新开配置。失去资源或节点时回收本项目的孤儿 lease。
4. 训练每 10 步、评估点、正常退出及预抢占信号保存原子 checkpoint。包括 LoRA/模型、optimizer、scheduler、scaler、所有 RNG、dataloader 和队列位置、global step、applied update、policy version、已发采样 ID、配置哈希与事件偏移。恢复时核验版本和摘要，丢弃未封口的部分组并按原身份重建，避免重复更新。对恢复时缓存冷热变化单列，保留真实恢复成本。
5. 大作业结束前验证计划数守恒、任务无缺号、组大小、策略版本、日志完整性、全部清理、官方评估和原始文件哈希。只对验收通过的格子写 COMPLETE。某一步脚本退出 0、进程消失或日志里出现 done 均非单独验收条件。
6. 任何 scorer、profile、gate、键、代码或协议改变，先定位受影响后代。旧编号保留并标失效，按新版本重跑必要区块，包括使用错误奖励的训练。禁止只修表格。执行 agent 需监控到真正结束。会话不可持续时留下可用的作业登记、日志路径和下一条恢复命令。

## 14. 改论文、图表和仓库文档

**修改论文的目标是让审稿人看清证据链。** 全文用英文，中文总结供作者检查。先在工作分支做源文件备份与差异记录。保持实际投稿模板和匿名要求，不擅自改作者、投稿状态或提交论文。投稿规则在最终排版时查当届官方通知，不能把仓库现有样式自动当作届时最终规范。

### 14.1 推荐叙事与逐段任务

1. **Abstract / Introduction。** 从 RL 批次等待、重复安装、同组和跨提交共享的实际测量切入。先展示同样采用 CoW 后存在的剩余瓶颈。区分不可变准备视图、可验证对象复用和带约束的联合调度。OverlayFS、普通缓存、后台线程作为实现基础，避免无依据的首创声明。
2. **Related Work。** 对照 SWE-MiniSandbox 原文与实际代码、容器存储层、rootless runtime、reflink、准备池、原生包缓存、构建缓存与依赖图、成本调度、SWE RL 训练系统。补查同期公开系统，例如 [Sandman](https://arxiv.org/abs/2610.39711)。标注哪些是直接实测、哪些只是机制对照。相关系统若提供可复现同任务接口，优先补入同机比较。
3. **Problem / Method。** 明确定义 task、profile、resource、closure、可见窗口、硬件预算、目标函数和 fallback。分别给出对象验证/物化与联合调度伪代码。解释复杂度、候选截断、跨进程单飞、错误处理、重建、私有写层和模型版本 barrier。只对实测支持的场景主张扩展性，避免把上下游全流程称为常数时间。
4. **Experiments。** 分开存储、生命周期、P2、资源复用、调度、真实训练、有效性与外部泛化。把旧文“没有图增益”改成准确的旧实验适用范围。新方法即便为负，也保留正文关键对照。不能一处写 RG 已纳入主方法，另一处仍说它只属于未来工作。
5. **Limitations / Impact。** 说明真实共享机会、支持范围、权重同步、外推边界、校准代价、磁盘与算力、网络依赖、权限、同内核隔离、超时、不可复现输入、benchmark 污染与小样本不确定性。报告未覆盖的任务和服务。
6. **Appendix / README。** 列所有分组、超参、模型版本、硬件、实际种子、任务与排除数、全表、状态机、失败样例、开销、正确性和复现命令。更新 `paper/EXPERIMENT_BLUEPRINT_CN.md`，明确区分历史、计划与正式结果。主 README 应能让首次 clone 的合作者在干净目录做 smoke。

### 14.2 结果和论文之间的接口

| 自动生成的数据表 | 主列 | 对应证据 |
|---|---|---|
| `coverage_storage.csv` | 数据集、语言、PM、合格/可执行/回退、逻辑 GB、物理增量、峰值 | E01、E10 |
| `lifecycle.csv` | 后端、权限、实际 N、成功分母、准备/清理/整批时间、p95、有效吞吐 | E03、E07 |
| `reuse.csv` | 流量类型、潜在机会、合法机会、真实消费、跳过命令、额外验证开销、work 与 wall | E04、E05 |
| `dispatch.csv` | 策略、窗口、k、容量、实际改派、等待、p95、预取浪费、F00/10/01/11 交互 | E06 |
| `rl_main.csv`、`rl_cost.csv` | 模型、seed、N、步骤、有效轨迹、GPU-hour、吞吐、训练 wall、Pass@1/4 和配对 CI | E08、E09 |
| `fidelity.csv`、`exceptions.csv` | 协议、有效分母、断言、reward、FP/FN、无效分类、原生/混合、修复前后 | E02、E10 |
| `safety.csv`、`failures.csv` | 后端、case、重复、是否通过、证据路径、已知边界 | E11 |

建议正文图分别展示一对真实提交的对象复用、相同到达条件下的实际调度 Gantt、强基线并发曲线与训练质量/墙钟曲线。附录增加 k×容量或共享比例热图、GPU 与环境等待叠图、全部 seed 与外部数据。Gantt 选与中位表现最接近的预定义配对块并附全量，不挑特别有利的一次。

建立 `analysis/claims.csv`，每行包含 `claim_id, file, section, metric, unit, numerator, denominator, estimator, interval, source_table, filters, run_ids, protocol_hash, status`。图表和数字宏由代码从表生成。自动检查摘要、引言、正文、图注、附录、README 中同一结论数值、分母、符号和舍入。占位符、手写预期和无来源案例禁止进入提交版。

编译时优先用仓库支持的 LaTeX 工具链。检查缺引用、缺字体、超框、表宽、图例、正文页数和匿名信息。逐页查看生成 PDF，保留构建日志与源文件 diff。若发表规则尚未最终确认，交付可编译研究稿并列出待核事项。

### 14.3 V2 论文主线必须贯穿摘要、方法、实验与结论

**写作起点。** 先用同一条真实轨迹说明一个研究问题。当前任务还在执行时，后续任务已经可见，但准备资源有限、完整环境经常不同、部分安装或构建动作却有重叠。提前做、少做和优先做哪件事相互影响。让读者在看到方法前先知道这种情况出现多少次、关键等待占总时间多少、原生强缓存仍留下多少可改进的工作。

| 位置 | 正文必须说明的内容 | 自动生成的证据 |
|---|---|---|
| Abstract / Introduction | 明确写出 CTDP/P2 预准备、Resource Graph 可验证跨任务复用、CostDB 支持的图感知联合调度三项。给出适用工作负载及独立确认范围 | `discovery_funnel.csv`、`coverage_by_ecosystem.csv` 与关键等待分解 |
| Motivation | 同仓多提交或真实训练批次里，为什么整套缓存、first-need 或单靠提前下载仍会留下等待。低机会窗口也要出现 | 一条完整同链轨迹与一条反例，含上游 ID、窗口、动作与真实时间 |
| Method 1 | 下载与准备的可见性、并行度、屏障、取消、前后台竞争 | `provider_breakdown.csv` 的提前、重叠、浪费与额外成本 |
| Method 2 | 如何表示对象、何时允许跨任务命中、如何局部失效和回退 | `reuse_evidence.parquet`、依赖图及 clean 对照，分层区分 L0–L3 |
| Method 3 | 如何利用图、在途状态及 CostDB 选择动作，明确目标、约束、伪代码、开销和可退化情形 | `dispatch.csv`、`critical_paths.jsonl`、上游实际派发和基准策略差异 |
| Main results | 一张主表同时给 D0、F00、三种删项、F11、Native+P2、最强直接对手。给两两交互、三阶交互及开销，全文保持相同符号 | `factorial_blocks.parquet`、`contrasts.csv`，八格全表和每生态逐行结果附后 |
| Generalization / RL | 跨 benchmark、同一技术栈不同仓、未见生态、混合竞争、固定动作与真实多 seed 训练分别陈述 | `multilingual_eval.csv`、`mixed_rl.csv`、原 E09 结果与 E19 结果独立 |
| Limitations / Conclusion | 指出哪些场景只支持一个或两个组件，什么条件下准备工作已完全被掩盖，什么条件下额外开销反而主导 | `negative_cases.md`、机会覆盖分母、最强对手胜出的实际条件、未支持项 |

**方法段可用的英文初稿，完成实现后按实况修改。**

> We study environment preparation for batches of software-engineering tasks that run against different repository states. CTDP/P2 overlaps dependency acquisition and preparation with ongoing execution. A resource graph identifies reusable artifacts across tasks and validates the inputs on which each artifact depends. A scheduler uses that graph and measured action costs from CostDB to decide which eligible work to start, share, or defer under a fixed resource budget. We evaluate when these decisions reduce batch completion time and whether the gains carry over to synchronous policy optimization.

**主图要求。** 一幅方法与执行图沿用同一批真实任务和同一组对象 ID。左侧标出合法释放与依赖，中央给出原生缓存、P2、图、调度各自改变的动作，右侧是实测时间线和 barrier。第二幅图用自然机会率与配对时间差的联合分布展示收益边界，按生态/来源分面并标注负结果。图中若使用合成说明，必须显式标注且不进入实测统计。

**根据证据收缩结论。** 三项都是方法主线，即使某项对自然队列没有可测增益，也报告实现、开销与适用边界。若仅 L0/L1 有效，收缩跨 profile 复用主张。若 Flat-Cost 或 C3 效果相同，写明图规划没有显示独立优势。若只有富集窗口受益，明确其占比。若确认集、跨语言训练或非劣性尚不足，保留未验证状态。Related Work 对每一项分别比较最接近的已有机制，再解释组合解决的约束和可检验差异，避免把常见系统原语本身写成首创。

<a id="accept"></a>

## 15. 验收与最后一次交接

### 15.1 交付文件

- `docs/handoff/FINAL_REPORT_CN.md` 给作者阅读。首页列真实结论、最强对手、负结果、遗留风险和下一步，附全部 run ID、复现入口和预算执行情况。
- `docs/handoff/STATUS.md`、`DECISIONS.md`、`MAP.md`、`KNOWN_LIMITATIONS.md`，以及 `matrix.lock.jsonl`、`completion.csv`、`claims.csv` 和逐项 `evidence_index.json`。后者要能按 reviewer concern 找到实验、原始输出、聚合代码、图和论文段落。
- 所有实际运行代码、公共配置和 dependency lock、注册表导出、数据恢复脚本、冻结输入索引、随机种子、测试、图表脚本、英文新稿与 PDF。保留主仓历史文件及版本差异。未获推送授权时提供本地分支、commit SHA 或补丁包及具体路径。
- 大型 raw、checkpoint 和只读参考快照保存于授权持久介质。交付 `ARTIFACTS.json`，逐项列路径、字节数、SHA-256、访问条件、来源和恢复方式。公开包不含模型权重、无授权原始数据、凭据、私有 IP、主机路径、作者身份或可识别的调度日志。
- 可复现包至少有三个入口，`quick` 在干净目录完成离线审计和安全夹具，`cpu` 从新目录恢复真实案例、同机强基线和图复用，`full` 接受站点配置后重建完整实验队列。再提供只从冻结 raw 生成统计和论文的 `analysis-only`，避免复查数字时重训。

### 15.2 最终复核清单

- [ ] 在一次新 checkout 或独立 worktree 中从 README 执行 quick，能校验历史分母、输入哈希、配置和依赖。真实 CPU smoke 至少含 dayjs、axios、一个 Yarn 项目、一个真实 TS 项目和一个多根项目。
- [ ] E00–E12 的每一个预定格子都有状态、方法版本和证据。计划总数等于各终态与未完成数之和。不存在成功但缺原始记录、运行中无 job ID、漏掉差异行或错误复用的情况。
- [ ] 已对 4 项历史判定差异、两端各 32 个异常标记、65 行中的 8 条双方异常、至少 3 个可能污染训练集的样本逐项跟踪。若未恢复完整原 ID，明确列缺口。修复后从独立参考重跑全量并单列新测试。
- [ ] B4、B4-P2、B5、B6、B7、Bstar 和 tuned Docker 有真实数据或具体阻碍证据。清楚区分原版、移植、自制、重建和 fallback。没有把原始 Tarball-JS 当作唯一强对照。
- [ ] 资源图存在跨 profile 的真实消费与反向失效证据，或明确标记没有安全命中。F00/F10/F01/F11、Flat、Flat-Cost、C3 均可核验。至少一份真实决策轨迹能从选择重建到执行、等待与完成。
- [ ] W30/W90/W500、真实多提交、两套外部 benchmark、k/容量/命中率/前台/负载切片完成。自然队列与人为构造分开。实际吞吐、监控、时间边界与回放分歧均有记录。
- [ ] 两个模型都验证了权重同步、非零更新、断点恢复及独立评测。多 seed 结果、分母和不确定性完整。若没有达到正式规模，在缺口表标出，不能写成已达标。
- [ ] 每项数字能从原始数据重新生成。单独执行 analysis-only 后数值一致。逐页查看图、表、正文、附录和 PDF。未解释事项、模板及政策要求另列。
- [ ] 新一轮 clean reproducer 测试通过。所有项目专属临时服务/挂载/进程收尾，原始证据仍可访问。只向委托人交付，发布另行授权。

### 15.3 给委托人的最后回复格式

先用不超过十行回答 Q1–Q4，写明最强直接对照、真实效应和区间，然后依次给出以下内容。

1. 完成多少、失败多少、阻塞多少、哪些按计划跑完却是负结果。
2. 主要发现的配对数字、适用条件和证据链接。区分“准备快了”“整批快了”“真实训练快了”“最终质量如何”。
3. 影响稿件主张的变化，特别是相比 Flat、C3、B4-P2、Bstar 是否还有增量。
4. 代码版本、原始结果索引、论文 PDF、复现包和已检验的 clean-run 命令。
5. 未解决问题的最小复现、缺失资源、最后一个有效状态、下一条可运行命令与剩余预算。

**最终状态只允许按证据填写。** 有未完成的强基线、关键漏跑、未核验原始数据或未修复的误奖，状态写 `PARTIAL`，逐项列缺口。全部计划运行和审计都完成、科学结果为零或负时，可以写 `COMPLETE`，同时如实说明结论。不得预设论文必须达到某个加速比。

<a id="v2-accept"></a>

### 15.4 V2 增补验收与最后回复

在第 15.3 节首页同时回答 Q5，列一张“工作负载 × 三项机制”表。每行包括可见窗口总数、A/R/S 各自机会、同链候选与实际触发、额外成本、三个删项效应、三阶交互、最强对照、有效任务与未完成数。自然、机会富集和构造压力分开。给出最有代表性的正、零或负案例的原始证据入口。不存在的案例明确写无。

- [ ] 通过 `DOC` 识别 V2，提取附录 A、B、D。保留 E09 原始预览，E19 使用独立 run ID。`matrix.lock.jsonl` 包含 E00–E20 各工作包及所有锁定的适用格。
- [ ] 每个来源和生态有任务数、已试数、可运行数、失败/拒绝与证据。新增正式覆盖包含 Python、Java/JVM、至少一种编译生态和至少两个独立外部家族，未达时逐项标缺口。不能只留下“以后扩展”。
- [ ] 三个非 JS 历史案例有父子核验、正反向或明确失败证据。分别保留原生缓存、跨完整环境实际消费、失效重建与低机会结果。数据发现按第 4.7 节登记到停止条件。
- [ ] 至少一份真实队列能从原始来源重建可见窗口、A/R/S 可行动作与成本。若无同链实证，报告在哪个环节消失、尝试过哪些来源与扩展、如何限制论文结论。
- [ ] 所有主面板有八组消融和强对照的真实状态。比对每块配置、合法选择、提前动作、图的实际消费、成本排序与派发，区分象征性开关和真实执行。对零交互、已知交互、缺格、超时和不配对情况有统计测试。
- [ ] E18 的跨语言官方评测、固定轨迹和独立复核可追溯。E19 与 E09 各自给出模型、有效 seed、实际步数、吞吐、GPU 时间、更新证据与最终质量。只有 CPU 或回放的生态没有被写成完成真实 RL。
- [ ] 正文按三项机制组织，与 `claims.csv` 和所有原始表一致。将“能在多语言运行”“多语言各自有增益”“混合队列能调度”“跨语言直接共享”逐项判定。任何一项证据不足都保留边界。
- [ ] E13–E20 与 E00–E12 共同接受第 15.3 节的完成判定。真实无机会或负结果可在已完成预注册搜索和可运行实验后作为研究结果。必做对照、正式覆盖、保真或训练未完成时总状态仍标 `PARTIAL`，给出最小恢复步骤。

<a id="bootstrap"></a>

## 附录 A　可以立即运行的历史审计和输入恢复脚本

两段脚本均仅依赖 Python 标准库。第 0 节提取后可放在独立工作目录。后续 agent 应将验证逻辑转入项目测试。它们不会执行仓库里的实验代码。

### A.1 旧结果审计

该脚本针对 `c9194972` 的历史输入，校验已知数目，输出可供接手者追踪的 ID、冲突、原始记录索引和数据摘要。失败先看 `checks_failed` 与仓库变化。不要为了让脚本变绿覆盖历史记录。

```python
# FILE: audit_legacy.py
import collections
import hashlib
import json
import pathlib
import sys

repo = pathlib.Path(sys.argv[1]).resolve()
hashes = {}
failures = []

def read(rel):
    raw = (repo / rel).read_bytes()
    hashes[rel] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)

def check(name, observed, expected):
    if observed != expected:
        failures.append({"field": name, "observed": observed, "expected": expected})

def result(name):
    return read("results/" + name + ".json")

d = result("exp5_eval_fidelity")
o = d["overall"]
a = o["TP"] + o["TN"]
v = a + o["FP"] + o["FN"]
n = o["total"]
check("audit_counts", [n, a, v, o["FP"], o["FN"]], [240, 204, 208, 0, 4])
check("exceptions", [o["Exception_docker"], o["Exception_nodelite"]], [32, 32])
check("details", [d["n_disagreements"], len(d["disagreements"])], [36, 30])
split = read("data/w30_verified_rl_split.json")
train = {x["instance_id"] for x in split["train_tasks"]}
test = {x["instance_id"] for x in split["eval_tasks"]}
check("old_split", [len(train), len(test), len(train & test)], [74, 24, 0])
known = {}
for x in split["train_tasks"] + split["eval_tasks"] + d["disagreements"]:
    known[x["instance_id"]] = x["repo"]
by_repo = collections.Counter(known.values())
check("known_ids", len(known), 114)
bad_train = sorted({x["instance_id"] for x in d["disagreements"]
                    if x["mode"] == "buggy" and x["instance_id"] in train
                    and (x["docker"]["exception"] or x["nodelite"]["exception"])})
check("train_exception_overlap_in_saved_rows", len(bad_train), 3)

llm = result("exp5_llm_patch_fidelity")["rows"]
bad_llm = [x for x in llm if x["docker_exc"] or x["nodelite_exc"]]
check("llm_flags", [len(llm), len(bad_llm),
                    sum(x["docker_exc"] and x["nodelite_exc"] for x in llm),
                    sum(x["docker_pass"] == x["nodelite_pass"] for x in llm)],
      [65, 8, 8, 65])
patches, all_keys, raw_rows = {}, set(), 0
for model in ("3b", "7b"):
    sets = {}
    for backend in ("docker", "nodelite"):
        arr = read(f"data/llm_patches_{model}_{backend}.json")
        raw_rows += len(arr)
        sets[backend] = {(x["instance_id"], x["llm_patch"].strip()) for x in arr
                         if x["llm_patch"].strip()}
    union = sets["docker"] | sets["nodelite"]
    all_keys.update(union)
    historic = collections.Counter(x["instance_id"] for x in llm
                                    if x["model"].lower().endswith(model))
    candidates = collections.Counter(t for t, patch in sets["nodelite"])
    counts = [len(sets["docker"]), len(sets["nodelite"]), len(union)]
    check("patch_counts_" + model, counts, [25,42,63] if model == "3b" else [9,23,28])
    patches[model] = dict(docker=counts[0], nodelite=counts[1], union=counts[2],
                          same_instance_histogram=(historic == candidates))
check("patch_all", [raw_rows, len(all_keys)], [119, 89])
p2 = result("exp4_w30_cow_paired")
check("old_ref_matches", [x["ref_exact_matches"] for x in p2["runs"]], [29]*6)
w30 = {}
for method in ("p0", "p2"):
    r = result("exp4_" + method + "_events")
    check("rows_"+method, len(r["records"]), 30)
    w30[method] = dict(repeat=r["repeat"], full_s=r["full_s"],
        ref_misses=[dict(task_id=x["task_id"], n_fails=x["n_fails"])
                    for x in r["records"] if not x["ref_exact_match"]])
rl = {}
for model in ("3b", "7b"):
    base, new = [result(f"exp2_grpo_{model}_{b}") for b in ("docker", "nodelite")]
    for item in (base, new):
        check(model + item["backend"] + "_steps", len(item["steps_log"]), item["steps"])
    rl[model] = {k:round(base[k]-new[k], 6) for k in
                 ("avg_rollout_wall_s","avg_agent_s","avg_prep_wall_s",
                  "avg_update_s","train_wall_s")}
    rl[model]["docker_base_eval_missing"] = base.get("base_eval_docker") is None

out = dict(historical_only=True, input_sha256=hashes, total=n, agreement=a,
    legacy_decidable_by_counts=v, agreement_over_all=a/n, conditional_by_counts=a/v,
    legacy_exceptions=[o["Exception_docker"], o["Exception_nodelite"]],
    n_disagreements=d["n_disagreements"], saved_details=len(d["disagreements"]),
    missing_detail_count=d["n_disagreements"]-len(d["disagreements"]),
    known_instance_ids=sorted(known),
    missing_ids_per_repo={k:15-by_repo[k] for k in d["by_repo"] if by_repo[k] != 15},
    flagged_train_ids=bad_train, llm_flagged=bad_llm, patch_counts=patches,
    raw_patch_rows=raw_rows, cross_model_unique_legacy_keys=len(all_keys),
    by_model_unique_legacy_keys=sum(vv["union"] for vv in patches.values()),
    reference_misses=w30, docker_minus_nodelite_seconds=rl, checks_failed=failures)
print(json.dumps(out, ensure_ascii=False, indent=2))
if failures:
    sys.exit(2)
```

### A.2 恢复四份 W30 输入和 64-profile inventory

默认使用独立目录下的只读 Git 对象，在网络可用时拉取一个指定提交，不 checkout 或运行历史代码。已有本地归档时设置 `NL_ARCHIVE` 指向该 Git 仓库。离线传递允许只复制五个原始文件到一个空目录，保留下面 `expected` 的相对路径，设置 `NL_ARCHIVE_EXPORT` 指向该目录，仍逐字节校验 Git blob。两种变量择一。不要对 Git 输出变换换行。

```python
# FILE: restore_w30.py
import collections
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

work, repo = [pathlib.Path(p).resolve() for p in sys.argv[1:3]]
commit = "eadaef5357ec2981aede6e609f80e4fafe03663f"
url = "https://github.com/node-lite/experiment_result.git"
prefix = "20261127-CTDP-p6-fresh-state/input/"
expected = {
    prefix+"profile_manifest.jsonl": "2808d83c502456af05f0cb3697da66ed07f62753",
    prefix+"task_order.json": "7e9171dd00760ef29b09a77a3296da657855197b",
    prefix+"task_manifest.jsonl": "3f693b29af0c6f11903c875476ca969463a37b34",
    prefix+"selected_tasks.json": "ad3a229cc532e6f55d28671e3f6375c36b44a5aa",
    "phase1/ctdp/inventory.json": "b62a1af9ac34d5e66927e953f78700953feada0e",
}
work.mkdir(parents=True, exist_ok=True)
export = os.getenv("NL_ARCHIVE_EXPORT")
source = os.getenv("NL_ARCHIVE")
if export and source:
    raise SystemExit("set only one of NL_ARCHIVE_EXPORT and NL_ARCHIVE")
cache = pathlib.Path(source).resolve() if source else work / "bootstrap" / "legacy.git"

def checked(value, message):
    if not value:
        raise SystemExit(message)

def git(*args):
    return subprocess.check_output(["git", "-C", str(cache), *args])

if not export:
    if not source and not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git","init","--bare","-q",str(cache)], check=True)
    checked(cache.is_dir(), "missing local Git repository")
    probe = subprocess.run(["git","-C",str(cache),"cat-file","-e",commit+"^{commit}"],
                           capture_output=True)
    if probe.returncode:
        checked(not source, "supplied repository lacks the pinned commit")
        checked(git("rev-parse","--is-bare-repository").strip()==b"true",
                "unexpected bootstrap cache")
        git("fetch","--no-tags","--depth=1",url,commit)
    checked(git("rev-parse",commit+"^{commit}").decode().strip()==commit, "wrong commit")

raw, hashes = {}, {}
for path, oid in expected.items():
    content = ((pathlib.Path(export)/path).read_bytes() if export
               else git("show",commit+":"+path))
    blob = hashlib.sha1(b"blob "+str(len(content)).encode()+b"\0"+content).hexdigest()
    checked(blob==oid, "unexpected Git blob: "+path)
    name = pathlib.Path(path).name
    raw[name] = content
    hashes[name] = hashlib.sha256(content).hexdigest()

def jsonl(name):
    return [json.loads(line) for line in raw[name].splitlines() if line.strip()]

profiles = jsonl("profile_manifest.jsonl")
tasks = jsonl("task_manifest.jsonl")
order = json.loads(raw["task_order.json"])
selected = json.loads(raw["selected_tasks.json"])
inventory = json.loads(raw["inventory.json"])["profiles"]
profile_map = {p["profile_id"]:p for p in profiles}
task_map = {t["task_id"]:t for t in tasks}
ids = [x["instance_id"] for x in order]
checked(len(profiles)==len(profile_map)==8, "expected 8 profiles")
checked(sum(len(p["roots"]) for p in profiles)==9, "expected 9 roots")
checked(len(order)==len(set(ids))==len(tasks)==len(task_map)==30, "expected 30 tasks")
checked(len(inventory)==len({x["profile_id"] for x in inventory})==64, "expected 64 profiles")
checked(set(ids)==set(task_map), "task inventory mismatch")
for row in order:
    tid, pid = row["instance_id"], row["profile_id"]
    chosen = [x for x in selected[pid] if x["instance_id"]==tid]
    checked(len(chosen)==1, "ambiguous patch: "+tid)
    entry = task_map[tid]
    checked(entry["profile_id"]==pid and entry["repo_commit"]==profile_map[pid]["commit"],
            "profile mismatch: "+tid)
    checked(row["files"]==entry["test_files"], "file mismatch: "+tid)
    digest = hashlib.sha256(chosen[0]["patch"].encode("utf-8")).hexdigest()
    checked(entry["patch_sha256"]==digest, "patch mismatch: "+tid)
for mid in ("p0","p2"):
    old = json.loads((repo/"results"/f"exp4_{mid}_events.json").read_bytes())
    checked(ids==[x["task_id"] for x in old["records"]], "queue mismatch: "+mid)
storage = json.loads((repo/"results"/"exp1_storage_64.json").read_bytes())
checked({x["profile_id"] for x in inventory}=={x["repo"] for x in storage["per_profile"]},
        "inventory differs from Exp.1")
dest = work / "inputs" / "w30"
dest.mkdir(parents=True, exist_ok=True)
for name, data in raw.items():
    out = dest / name
    checked(not out.is_symlink(), "refusing symlink: "+name)
    if out.exists():
        checked(out.read_bytes()==data, "existing file differs: "+name)
        continue
    with tempfile.NamedTemporaryFile(dir=dest,delete=False) as f:
        f.write(data)
        tmp = pathlib.Path(f.name)
    try:
        os.link(tmp,out)
    finally:
        tmp.unlink(missing_ok=True)
report = dict(commit=commit, mode="export" if export else "git",
              expected_git_blobs=expected, sha256=hashes, tasks=len(ids),
              selected_candidates=sum(map(len,selected.values())),
              w30_profiles=len(profiles), w30_roots=sum(len(p["roots"]) for p in profiles),
              w30_languages=collections.Counter(p["language"] for p in profiles),
              inventory_profiles=len(inventory),
              languages=collections.Counter(p["language"] for p in inventory),
              package_managers=collections.Counter(p["package_manager"] for p in inventory),
              queue_matches_both_exp4_traces=True, patch_hashes_verified=len(ids))
print(json.dumps(report,ensure_ascii=False,indent=2))
```

通过后的最低预期为 `checks_failed=[]`、`tasks=30`、`w30_profiles=8`、`w30_roots=9`、`inventory_profiles=64`、`patch_hashes_verified=30`。这里只完成输入恢复。**完整 JS/TS 任务、官方镜像、源码、精确工具链、ws 实际锁、模型和参考评测仍由第 2–5 节建立。**

## 附录 B　可提取的默认实验配置与训练工作量预览

下面的 JSON 是新实验的**提案**。实际站点、资源、权重 revision、精确数据 split、Bstar、功效与容差由执行者按前文实测并冻结。初始设为 `proposed`，不能当作完成状态。工作包的全部切片仍以第 10 节为准。若修改配置，升级协议 ID，保留变更差异和旧输出。

```json
{
  "schema": "nodelite.protocol.proposed.v1",
  "protocol_id": "nl-rg-v2-proposal-01",
  "phase": "proposed",
  "source_commit": "c9194972ee070178a86b211f554364b541aa4eba",
  "input_commit": "eadaef5357ec2981aede6e609f80e4fafe03663f",
  "experiments": ["E00","E01","E02","E03","E04","E05","E06","E07","E08","E09","E10","E11","E12"],
  "datasets": {
    "main": ["SWE-bench/SWE-smith-js","SWE-bench/SWE-smith-ts"],
    "external": ["SWE-PolyBench","Multi-SWE-bench"],
    "train_target": 1600,
    "dev_target": 200,
    "test_target_before_power_check": 500,
    "separate_repo_holdout": true,
    "min_new_predictions": 300,
    "main_queue_unique_target": 500,
    "legacy_order_seeds": [101,202,303],
    "arrival_seeds": [101,202,303,404,505],
    "independent_of_training_rng": true
  },
  "system": {
    "backends": ["B0","B1","B2","B3","B4","B4-P2","B5","B6","B7","B8","B9","B10"],
    "concurrency": [1,16,32,64,128,256],
    "micro_repeats": 5,
    "queue_repeats_per_seed": 3,
    "initial_states": ["cold-deploy","cold-views","pm-warm","partial","all-warm"],
    "paired_orders": "balanced",
    "same_machine_within_block": true,
    "include_cleanup": true,
    "include_failures": true,
    "reflink_mode": "always",
    "telemetry_seconds": 0.5,
    "extra_infrastructure_retries": 2
  },
  "graph": {
    "main_methods": ["D0","F00","F10","F01","F11"],
    "ablations": ["F11-E","Shadow","Flat","Flat-Cost","NoCost","NoJoin"],
    "comparators": ["C0","C1","C2","C3","C4","ready-first","shortest-prep","group-lru"],
    "tracks": ["FIFO-known","Window-online","Step-synchronous"],
    "default_k": 2,
    "background_k": [0,1,2,4,8],
    "foreground_slots": [1,4,16,32],
    "window_sizes": [1,4,16,64,"all-visible"],
    "legacy_view_slots": [1,2,4,8],
    "capacity_fractions": [0.10,0.25,0.50,1.0],
    "initial_coverage": [0,0.25,0.50,0.75,1.0],
    "arrival_rate_multipliers": [0.5,0.8,1.0,1.2],
    "default_eviction": "LRU",
    "candidate_limit": 32,
    "lookahead": 16,
    "max_bypasses": 8,
    "initial_decision_budget_ms": 10,
    "calibration": "independent-dev-frozen",
    "min_real_pairs_target": 20,
    "minimum_pair_repeats_each_direction": 3
  },
  "training": {
    "engine": "vllm-sync",
    "protocol": "issue-only",
    "primary_cache_state": "natural-training",
    "methods": ["B0","Bstar","F00","F11"],
    "models": [
      {"name":"Qwen/Qwen2.5-Coder-3B-Instruct","steps":200,"seeds":[2027,2028,2029,2030,2031],"lr":0.00002},
      {"name":"Qwen/Qwen2.5-Coder-7B-Instruct","steps":100,"seeds":[2027,2028,2029],"lr":0.00001}
    ],
    "dtype": "bfloat16",
    "prompts_per_step": 16,
    "group_size": 8,
    "max_turns": 4,
    "max_new_tokens_per_turn": 512,
    "temperature": 0.85,
    "top_p": 0.95,
    "lora": {"rank":32,"alpha":64,"dropout":0,"targets":["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"]},
    "optimizer": "AdamW",
    "weight_decay": 0.01,
    "grad_clip": 1.0,
    "clip_epsilon": 0.2,
    "kl_beta": 0.02,
    "advantage_epsilon": 0.0001,
    "rewards": {"resolved":1.0,"valid_edit_unsolved":0.15,"model_failure":0.0,"infrastructure_error":null},
    "eval_interval": 25,
    "checkpoint_interval": 10,
    "eval_sample_temperature": 0.6,
    "eval_k": [1,4],
    "high_concurrency_short": {"n":[32,64,128,256],"steps":10,"seeds":[2027,2028,2029]},
    "trace_min_per_model": 512
  },
  "analysis": {
    "primary_quality": "official_final_pass_at_4",
    "primary_efficiency": "valid_trajectories_per_allocated_gpu_hour",
    "primary_contrasts": [["F11","B0"],["F11","Bstar"]],
    "noninferiority_margin_proposed_absolute": 0.02,
    "one_sided_alpha": 0.05,
    "multiplicity": "Holm",
    "paired_cluster_bootstrap_draws": 10000,
    "analysis_seed": 9137
  },
  "freeze_requires": [
    "site_resource_limits","input_hashes","image_digests","model_revisions",
    "eligibility_manifest","split_hashes","schedule_hashes","grader_hash",
    "Bstar_mapping","capability_matrix","power_report","costdb_hash",
    "approved_runtime_boundary","behavior_logprob_contract","numerical_tolerances",
    "timeouts","realized_cache_budgets","code_hash","budget_estimate"
  ]
}
```

在第 0 节的 Bash 环境中直接运行下段，可提取提案并生成 E09 的**预览表**。只写两个小文件，不启动训练。实际训练由第 13 节的 CLI 重新对齐冻结参数并展开，不把 `Bstar` 字符串当成真实后端名称。

```bash
python3 - "$DOC" "$NL_WORK" <<'PY'
import json, pathlib, re, sys
doc = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
root = pathlib.Path(sys.argv[2])
objects = [json.loads(x) for x in re.findall(r"^```json\n(.*?)^```[ \t]*$",doc,re.M|re.S)]
cfg, = [x for x in objects if x.get("schema")=="nodelite.protocol.proposed.v1"]
t = cfg["training"]
rows = []
for model in t["models"]:
    for seed in model["seeds"]:
        for method in t["methods"]:
            n = t["prompts_per_step"] * t["group_size"]
            rows.append(dict(experiment="E09", model=model["name"], method=method,
                             seed=seed, steps=model["steps"], planned_n=n,
                             planned_trajectories=n*model["steps"], state="PROPOSED"))
outputs = {
    "inputs/protocol.proposed.json":json.dumps(cfg,indent=2)+"\n",
    "audit/E09.preview.jsonl":"".join(json.dumps(x)+"\n" for x in rows),
}
for name,data in outputs.items():
    path = root / name
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") != data:
        raise SystemExit(f"existing local edits: {path}")
    path.write_text(data,encoding="utf-8")
print("E09 planned runs",len(rows),"steps",sum(x["steps"] for x in rows),
      "trajectories",sum(x["planned_trajectories"] for x in rows))
PY
```

> **V2 阅读提示**　附录 C 原样保留供旧版复现。此次交接使用附录 D 生成扩展协议，并将附录 E 发给接手的 Agent。

## 附录 C　首次交接的简短启动语

如果你是合作者，把文件放到主仓库根目录后，可直接将下段发给你的 agent。

> 请读取仓库根目录的 `NODELITE_AGENT_HANDOFF_CN.md`。在项目获分配的机器和权限内，按第 0 节运行历史审计与输入恢复，再提取附录 B 的默认配置。以当前代码为基准，实现缺失的评测器、强基线、资源图、跨任务复用、联合调度和真实 vLLM GRPO，运行 E00–E12，保存可续跑记录。请先核对有效测试与策略同步，再投入长周期训练。每次继续前检查 STATUS 与任务登记，推进全部可行工作直到验收。给我代码、原始证据索引、重算表、新论文和未完成项。不要擅自对外发布。本文的默认规模是计划，不是实验结果。

**技术资料补充。** 内核语义查 [OverlayFS 官方文档](https://docs.kernel.org/filesystems/overlayfs.html)，存储驱动查 [Podman info](https://docs.podman.io/en/stable/markdown/podman-info.1.html)，Reflink 查 [GNU cp](https://www.gnu.org/software/coreutils/manual/html_node/cp-invocation.html)。实际版本、配置和运行证据优先于默认行为描述。

<a id="v2-config"></a>

## 附录 D　V2 可直接提取的扩展协议与校验程序

在第 0.2 节相同的 Bash 环境中运行附录 B，然后运行本附录的 Bash 块。用 Python 3.10 或更高版本即可。原始 E09 训练提案、旧方法和实验字段保留在合并配置里。以下扩展将 E13–E20、来源、三因素映射、首轮搜索范围和 E19 单独加入。**只在本地校验并生成计划，不会访问数据源、安装包、运行第三方项目、启动 GPU 作业或生成实验结果。**

### D.1 扩展配置

```json
{
  "schema": "nodelite.extension.ars.v2",
  "protocol_id": "nl-ars-multilingual-v2-proposal-01",
  "additional_experiments": ["E13","E14","E15","E16","E17","E18","E19","E20"],
  "axes": ["advance_preparation","resource_graph_reuse","cost_aware_dispatch"],
  "arms": {
    "000":"D0", "100":"F00", "010":"D-R", "001":"D-S",
    "110":"F10", "101":"F01", "011":"D-RS", "111":"F11"
  },
  "sources": [
    {"id":"SWE-bench/SWE-smith-js","role":"candidate","languages":["js"]},
    {"id":"SWE-bench/SWE-smith-ts","role":"candidate","languages":["ts"]},
    {"id":"SWE-bench/SWE-smith-py","role":"candidate","languages":["python"]},
    {"id":"SWE-bench/SWE-smith-java","role":"candidate","languages":["java"]},
    {"id":"SWE-bench/SWE-smith-go","role":"candidate","languages":["go"]},
    {"id":"SWE-bench/SWE-smith-rs","role":"candidate","languages":["rust"]},
    {"id":"SWE-bench/SWE-smith-cpp","role":"candidate","languages":["cpp"]},
    {"id":"ByteDance-Seed/Multi-SWE-RL","role":"candidate","languages":["discover_all"]},
    {"id":"SWE-bench/SWE-bench_Verified","role":"eval_only","languages":["python"]},
    {"id":"SWE-bench/SWE-bench_Multilingual","role":"eval_only","languages":["discover_all"]},
    {"id":"AmazonScience/SWE-PolyBench_Verified","role":"eval_only","languages":["js","ts","python","java"]},
    {"id":"AmazonScience/SWE-PolyBench","role":"eval_only","languages":["js","ts","python","java"]},
    {"id":"ByteDance-Seed/Multi-SWE-bench","role":"eval_only","languages":["js","ts","java","go","rust","c","cpp"]},
    {"id":"git-first-parent","role":"history_only","languages":["discover_all"]},
    {"id":"ci-workflow-runs","role":"trace_only","languages":["discover_all"]},
    {"id":"authorized-rollout-events","role":"trace_only","languages":["discover_all"]}
  ],
  "discovery": {
    "first_round_repo_limit_per_ecosystem":5,
    "first_round_commit_limit_per_repo":50,
    "expanded_total_repo_limit_per_ecosystem":10,
    "expanded_total_commit_limit_per_repo":100,
    "expand_if_fewer_than_projects":2,
    "expand_if_fewer_than_joint_windows":3,
    "selection_uses_performance":false,
    "non_js_probe":["python","java","go","rust","c","cpp"],
    "formal_required":["python","java"],
    "formal_add_at_least_one":["go","rust","c","cpp"],
    "external_family_target":2,
    "formal_repos_per_ecosystem_target":3,
    "history_sequences_per_ecosystem_target":2,
    "smoke_per_source_language":5,
    "external_non_js_predictions_target_per_family":100,
    "action_traces_target_per_formal_non_js_ecosystem":128
  },
  "workloads":["X-live","X-natural","X-history","X-opportunity","X-low","X-mixed","X-train","X-trace"],
  "systems_primary":{
    "window":16, "fg_slots":4, "prefetch_limit":2,
    "capacity_fraction":0.25, "initial_state":"cold-views",
    "eviction":"LRU", "provider":"same_within_block",
    "compare":["B0","Bstar","Native+P2","Flat","Flat-Cost","C3","best_legal_heuristic"]
  },
  "stats":{
    "effect_units":"paired_seconds_saved",
    "leave_one_out":{"A":"011","R":"101","S":"110"},
    "interaction_order":["000","100","010","001","110","101","011","111"],
    "interaction_weights":[1,-1,-1,-1,1,1,1,-1],
    "natural_and_enriched_separate":true,
    "positive_result_required":false
  },
  "e19":{
    "model":"Qwen/Qwen2.5-Coder-3B-Instruct",
    "seeds":[2027,2028,2029],
    "prompts_per_step":16, "group_size":8,
    "short":{"steps":10,"panel":"stratified-mechanism","methods":"all_arms","extra":["B0","Bstar-mix"]},
    "confirm":{"steps":100,"panel":"natural-mix","methods":["B0","Bstar-mix","F00","F11"]},
    "independent_from_E09":true
  },
  "freeze_requires_extra":[
    "discovery_boundary","source_revision_and_use","external_seal","cross_source_dedup",
    "ecosystem_adapter_hashes","per_language_reference","natural_and_control_panels",
    "release_and_visibility_contract","all_arm_checks","native_baselines",
    "Bstar_mix_mapping","paired_contrasts","power_by_claim","separate_E19_budget"
  ]
}
```

`discover_all` 是要求先枚举实际清单的指令。`candidate` 对应待审核训练候选，不自动获得训练资格。`eval_only` 禁止训练、成本校准和模型/方法选择。`history_only` 与 `trace_only` 各自只用于所列系统研究用途。Verified 与完整 PolyBench 合计一个家族。SWE-bench Verified 与 Multilingual 分成两个评测入口，覆盖家族门槛时按同一家族保守计算。正式矩阵里每个来源必须具体化到实际版本与用途。

### D.2 一次生成 V2 文件并校验位序与预算

```bash
set -euo pipefail
: "${DOC:?Run section 0.2 first and point DOC to the V2 file}"
: "${NL_WORK:?Run section 0.2 first}"
python3 - "$DOC" "$NL_WORK" <<'PY'
import copy, hashlib, itertools, json, pathlib, re, sys
from collections import Counter

doc = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
root = pathlib.Path(sys.argv[2])
def require(ok, msg):
    if not ok:
        raise SystemExit(msg)
def encode(x):
    return json.dumps(x, ensure_ascii=False, indent=2) + "\n"
def lines(xs):
    return "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in xs)
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

fences = re.findall(r"^```json\n(.*?)^```[ \t]*$", doc, re.M | re.S)
objects = [json.loads(x) for x in fences]
base, = [x for x in objects if x.get("schema") == "nodelite.protocol.proposed.v1"]
extra, = [x for x in objects if x.get("schema") == "nodelite.extension.ars.v2"]
bp = root / "inputs/protocol.proposed.json"
ep = root / "audit/E09.preview.jsonl"
require(bp.is_file() and ep.is_file(), "Run appendix B first")
require(json.loads(bp.read_text(encoding="utf-8")) == base, "Base protocol differs from this DOC")
e09 = [json.loads(s) for s in ep.read_text(encoding="utf-8").splitlines() if s]
t = base["training"]
n0 = t["prompts_per_step"] * t["group_size"]
expected09 = Counter((m["name"], s, a, m["steps"], n0, n0*m["steps"])
    for m in t["models"] for s in m["seeds"] for a in t["methods"])
actual09 = Counter((r["model"], r["seed"], r["method"], r["steps"],
                    r["planned_n"], r["planned_trajectories"]) for r in e09)
require(actual09 == expected09 and all(r["experiment"] == "E09" and
        r["state"] == "PROPOSED" for r in e09), "E09 preview inconsistent")

arms = extra["arms"]
allbits = {"".join(x) for x in itertools.product("01", repeat=3)}
require(set(arms) == allbits and len(set(arms.values())) == 8, "Missing or duplicate arm")
require(arms == {"000":"D0","100":"F00","010":"D-R","001":"D-S",
                 "110":"F10","101":"F01","011":"D-RS","111":"F11"}, "ARS mapping changed")
s = extra["stats"]
w = dict(zip(s["interaction_order"], s["interaction_weights"], strict=True))
require(len(s["interaction_order"]) == 8 and set(w) == allbits, "Bad contrast keys")
require(all(w[k] == (-1)**k.count("1") for k in allbits), "Bad interaction signs")
def interaction(vals):
    require(set(vals) == allbits, "Incomplete factorial block")
    return sum(w[k]*vals[k] for k in w)
example = {k:100-10*int(k[0])-8*int(k[1])-5*int(k[2]) for k in arms}
require(interaction(example) == 0, "Additive fixture failed")
example["111"] -= 4
require(interaction(example) == 4, "Positive interaction fixture failed")
example["111"] += 8
require(interaction(example) == -4, "Negative interaction fixture failed")

merged = copy.deepcopy(base)
merged["schema"] = "nodelite.protocol.proposed.v2"
merged["protocol_id"] = extra["protocol_id"]
merged["base_protocol_id"] = base["protocol_id"]
merged["base_sha256"] = digest(bp)
merged["experiments"] += extra["additional_experiments"]
merged["freeze_requires"] += extra["freeze_requires_extra"]
merged["extension"] = extra
merged["graph"]["main_methods"] = list(dict.fromkeys(
    base["graph"]["main_methods"] + list(arms.values())))
require(merged["experiments"] == [f"E{i:02d}" for i in range(21)], "E00-E20 incomplete")
require(merged["training"] == base["training"], "Do not change E09 through E19")

catalog = []
require(len(set(x["id"] for x in extra["sources"])) == len(extra["sources"]), "Duplicate source")
for item in extra["sources"]:
    for lang in item["languages"]:
        catalog.append(dict(experiment="E13", source=item["id"], role=item["role"],
            ecosystem=lang, revision=None, eligible_for_training=False, state="TO_AUDIT"))
syscfg = extra["systems_primary"]
e16 = []
for seed in base["datasets"]["arrival_seeds"]:
    for rep in range(1, base["system"]["queue_repeats_per_seed"]+1):
        block = f"X-natural:UNBOUND:{seed}:{rep}"
        for bits, name in arms.items():
            a, r, c = map(int, bits)
            e16.append(dict(experiment="E16", block_id=block, arrival_seed=seed,
                replicate=rep, ars=bits, method=name, advance=a, graph=r, cost=c,
                prefetch_limit=syscfg["prefetch_limit"] if a else 0,
                fg_slots=syscfg["fg_slots"], window=syscfg["window"],
                initial_state=syscfg["initial_state"], eviction=syscfg["eviction"],
                capacity_fraction=syscfg["capacity_fraction"], state="PROPOSED"))
counts = Counter((x["block_id"],x["ars"]) for x in e16)
block_ids = {x["block_id"] for x in e16}
require(block_ids and all(counts[(b,k)] == 1 for b in block_ids for k in arms), "E16 gaps")

ext = extra["e19"]
require(ext["model"] in [m["name"] for m in t["models"]], "Unknown E19 model")
e19 = []
n = ext["prompts_per_step"] * ext["group_size"]
for stage in ("short", "confirm"):
    p = ext[stage]
    methods = list(arms.values()) + p["extra"] if stage == "short" else p["methods"]
    require(len(set(methods)) == len(methods), "Duplicate E19 arm")
    for seed, method in itertools.product(ext["seeds"], methods):
        e19.append(dict(experiment="E19", stage=stage, panel=p["panel"],
            preview_id=f"E19:{stage}:{seed}:{method}", model=ext["model"],
            method=method, seed=seed, steps=p["steps"], planned_n=n,
            planned_trajectories=n*p["steps"], state="PROPOSED"))
require(len(set(r["preview_id"] for r in e19)) == len(e19), "Duplicate E19 preview row")
def totals(rows):
    return dict(runs=len(rows), steps=sum(x["steps"] for x in rows),
                trajectories=sum(x["planned_trajectories"] for x in rows))
report = dict(state="PROPOSED", source_entries=len(extra["sources"]), scan_rows=len(catalog),
              E16_one_panel_blocks=len(block_ids), E16_one_panel_rows=len(e16),
              E09=totals(e09), E19=totals(e19),
              E19_stages={k:totals([x for x in e19 if x["stage"] == k])
                          for k in ("short","confirm")})
outputs = {
    "inputs/protocol.v2.proposed.json": encode(merged),
    "audit/E13.sources.preview.jsonl": lines(catalog),
    "audit/E16.one_panel.preview.jsonl": lines(e16),
    "audit/E19.preview.jsonl": lines(e19),
    "audit/v2.preview.json": encode(report)
}
for name, data in outputs.items():
    path = root / name
    if path.exists():
        require(path.read_bytes() == data.encode("utf-8"), f"Existing edits, use a new work root: {path}")
for name, data in outputs.items():
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("x", encoding="utf-8") as f:
            f.write(data)
    print(digest(path), name)
print(encode(report))
PY
export NL_PROTOCOL="$NL_WORK/inputs/protocol.v2.proposed.json"
```

**核对输出。** 默认提案应得到 16 个来源入口、E16 单面板 15 个配对块共 120 行、E09 的 32 次计划运行和 E19 的 42 次计划运行。E09 与 E19 分别是 665,600 与 192,000 条计划轨迹。`scan_rows` 是来源与待查语言的组合数，后续还会展开 `discover_all`。任何数目都不代表已取得数据或已完成实验。

**连接正式执行器。** `tools/nl.py` 需要同时解析 `schema`、`extension` 和原字段。`extension.arms` 是位序权威来源，`extension.sources` 是 E13 的入口总表，`training` 只定义 E09，`extension.e19` 覆盖 E19 自己的模型、日程与配对。其余训练参数按第 11 节从共同配置继承。程序打印的是单面板模板，`UNBOUND` 未绑定任务、机器、方法版本或到达时刻。不能直接把预览行送入运行队列。正式展开时加入外部强基线、非置换时间段、真实资源限制及 E00–E20 全部适用切片，平衡轮换每块执行顺序，校验不存在重复 run ID 与占位符后再冻结。

<a id="v2-start"></a>

## 附录 E　发给接手 Agent 的完整启动语

复制下面这段即可。若在仓库里改了文件名，先调整路径并将 `DOC` 指向实际文件。

> 请完整读取仓库根目录的 `NODELITE_AGENT_HANDOFF_CN_V2.md`，一直读到附录 E。原版第 0–15 节和 E00–E12 继续执行，同时增加 E13–E20。先执行第 0.2 节、附录 B 和 D，检查审计、历史恢复、输入缺口、三因素位序与两套训练预算，建立 STATUS 和作业登记。后续 CLI、适配器、调度器及正式实验由你亲自实现、验证和运行。不要把预览、旧 pilot 或只排进队列的作业当成完成结果。
>
> 论文主线是 CTDP/P2 的并行下载与预准备、Resource Graph 上可验证的跨任务资源复用，以及结合图和 CostDB 的联合调度。必须让三项机制在同一条真实请求链里协作。保留 JS/TS 的所有历史审计、强基线、保真修复、训练和复现任务。同时按第 4.5–4.8 节实际探索多个数据集，进入 Python、Java/JVM、Go、Rust 和 C/C++，追踪真实版本历史、CI 与训练批次，找出提前量、共享对象和资源竞争同时存在的条件。把自然样本、机会子集、低机会反例和混合压力分开。没有自然共享时按规则扩展搜索，不能只选有加速的任务。
>
> 用第 8.5 节八组消融、原生强缓存、CoW、预准备、平面缓存与强启发式区分贡献，分别判定共同触发、删项增益和三阶交互。在独立官方评测、固定动作回放和真实 vLLM GRPO 中复核，严禁用外部留出题训练或校准。保留负结果、未完成格、失败证据和续跑命令。每次恢复先检查已完成产物和 job ID，再继续全部可行工作。使用项目获分配的机器和预算，不擅自推送或发布。
>
> 最后按第 15 节交付实现、原始证据索引、逐项实验状态、可重算表格、三项机制的同链时间线、独立确认结果、英文论文与 PDF、复现包和中文总结。首页回答最强对手是谁、各组件贡献多少、哪些负载有协同或没有、自然机会占比多大、是否确实加快训练、训练质量是否有足够证据。所有结论以实测结果为准。
