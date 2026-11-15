# 本地测试与审查

用一个隔套走通构建、STEP 回读和评分，再运行 20 个算子与 agent 回放测试。以下步骤使用 CPU，无需下载模型权重。

## 1. 安装待审查的代码

在仓库根目录执行。以下命令适用于已安装 uv 的 Mac。

```sh
uv venv --python 3.10 .venv
source .venv/bin/activate
uv pip install '.[test]'
gopr --help
```

帮助页应列出 `build`、`inspect`、`score` 和 `generate`。安装后若修改过源码，重新执行 `uv pip install --reinstall-package gopr-cad '.[test]'`，确保测试使用本次修改。

## 2. 用隔套检查几何和评分

在同一个终端执行。每次审查创建一个新的输出目录，方便保留和对比结果。

```sh
mkdir -p outputs
review=$(mktemp -d outputs/review.XXXXXX)
gopr build examples/spacer/graph.json --output "$review/spacer"
gopr inspect "$review/spacer/model.step" examples/spacer/manifest.jsonl
gopr score examples/spacer/manifest.jsonl --steps "$review"
```

| 审查项 | 预期结果 |
| --- | --- |
| 构建和回读 | `ok` 和 `roundtrip_success` 均为 `true`，输出目录含 `model.step`、`graph.json` 和 `report.json` |
| 几何检查 | `valid` 为 `true`，实体、孔径和外圆柱三项检查全部通过 |
| 事实评分 | `valid_breps = 1`，`facts_passed = facts_total = 3`，`all_facts_pass = 1`，Structural Fidelity 和 Structural Yield 均为 100% |
| 人工复核 | 在 CAD 查看器中打开 `model.step`，量取外径 30 mm、内径 12 mm、轴向长度 12 mm，并确认内孔贯通 |

可对照 [隔套图](examples/spacer/graph.json) 和 [检查清单](examples/spacer/manifest.jsonl)，追溯每个尺寸来自哪个算子、由哪个几何检查判定。

## 3. 验证完整算子库与 agent

```sh
python -m pytest -q
```

预期为 **26 passed**。要定位单项，可以选取下表中的测试名，例如 `python -m pytest -v -k test_agent_parameter_binding`。

| 测试名 | 用例数 | 核对内容 |
| --- | ---: | --- |
| `test_catalog_matches_examples` | 1 | agent 卡片目录与 20 个算子示例名称逐项一致 |
| `test_operation_step_roundtrip` | 20 | 每个示例独立编译、导出 STEP 并成功回读 |
| `test_agent_parameter_binding` | 3 | `gear`、`profile`、`spring` 从特征声明、算子选择和关系设置走到参数绑定与图编译 |
| `test_published_demo_actions` | 1 | 法兰联轴器的记录动作依次经过 controller，核对三次拒绝、修复后的构建结果和最终图哈希 |
| `test_spacer` | 1 | 对有效、缺失和损坏的提交核对分母；三件合计通过 3/9 个事实，有效件 Fidelity 为 100%，整组 Yield 约为 33.33% |

若要保留联轴器回放的中间产物，可在第 2 步创建的审查目录中单独运行：

```sh
replay=$(mktemp -d "$review/flange-replay.XXXXXX")
python -m pytest -q -k test_published_demo_actions --basetemp "$replay"
find "$replay" -name trace.jsonl -o -name result.json -o -name model.step
```

打开 `trace.jsonl` 查看被拒绝的操作、反馈和后续修复，可与[公开动作记录](examples/flange_coupling/actions.json)逐项对照。

## 4. 可选的在线生成验收

真实模型推理使用带 CUDA 的 Linux 环境。按 [README 的 Generate from text](README.md#generate-from-text) 启动服务并提交隔套提示词。检查新的 `trace.jsonl` 是否含真实响应、`result.json` 是否记录终态与调用数。成功构建时，将 `build_report.step_path` 指向的文件交给 `gopr inspect`，按第 2 步的尺寸核对生成件。在线生成结果单独记录。
