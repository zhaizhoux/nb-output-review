# NB Output Review

Find Jupyter cells whose saved outputs stayed the same after a coding agent edited the notebook. Review the cell that changed and the later cells that still show their old results, straight from a pull request checkout.

## Try an example

Install the Python 3.11+ wheel from GitHub:

```sh
python -m pip install https://github.com/zhaizhoux/nb-output-review/releases/download/v0.1.0/nb_output_review-0.1.0-py3-none-any.whl
```

Run `nb-output-review demo`. The bundled notebook subtracts a fee from a list of expenses. The fee changed from 2 to 3, but the fee cell still prints 2 and the next cell still shows a net amount of 18. Re-executing the notebook produces 3 and 17.

```text
Retained outputs to review: 2
  cell 3  fee  direct  (stream)
  cell 4  net  upstream  (execute_result)
Saved cells with a baseline: 2
```

## Use it in a review

| Task | Command |
| --- | --- |
| Compare two saved notebooks | `nb-output-review compare before.ipynb after.ipynb` |
| Review edits in a working copy against HEAD | `nb-output-review git notebooks/report.ipynb` |
| Compare two commits and produce JSON | `nb-output-review git notebooks/report.ipynb --base BASE_SHA --head HEAD_SHA --json` |
| Follow a renamed file | `nb-output-review git new.ipynb --base BASE_SHA --base-path old.ipynb` |

For pull requests, use the merge-base commit as `BASE_SHA`. Git paths start at the repository root. Omitting `--head` reads the current file on disk. The CLI runs offline and reads notebook JSON without starting a kernel or executing cells.

## What a finding means

- **Direct** means the same code cell has a different source and the same nonempty saved outputs.
- **Upstream** means the cell's own source stayed the same and the ordered code cells before it changed. Insertions, deletions and moves count. Markdown edits have no effect.
- **Without a baseline** lists saved cells whose IDs are new to the candidate. Keep those in view when an editor regenerates IDs.

Cell numbers are one-based and include Markdown. Matching uses unique code-cell IDs in nbformat 4 notebooks. Older notebooks with missing IDs produce an input error. Comparison covers the entire output list, normalizes multiline text encodings and ignores execution counters. Output metadata and JSON MIME structures take part in equality. Reports contain locations and output types without copying source, data or tracebacks.

An unchanged value can be correct after a rerun. An upstream finding is a review cue based on notebook order. Execution order, external data changes and variable dependencies require a separate check. To establish the result, rerun the affected calculation in the appropriate environment.

## CI behavior

Reports exit 0 by default. Add `--fail-on direct` to exit 1 for direct findings, or `--fail-on any` to include upstream findings. These gates apply to paired cells. Missing baselines for individual cells are reported in `unpaired_saved_ids`. An unreadable file, unsupported format or invalid Git revision exits 2.

```sh
nb-output-review git notebooks/expenses.ipynb --base BASE_SHA --head HEAD_SHA --fail-on direct
```

## Development

```sh
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
python -m build
```
