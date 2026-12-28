import json
import re
from dataclasses import dataclass


@dataclass
class Cell:
    number: int
    key: str
    source: str
    outputs: list


def multiline(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(part, str) for part in value):
        return "".join(value)
    raise ValueError("expected text or a list of strings")


def output_record(record):
    if not isinstance(record, dict) or record.get("output_type") not in (
        "stream",
        "execute_result",
        "display_data",
        "error",
    ):
        raise ValueError("invalid output record")
    output = record.copy()
    kind = output["output_type"]
    if kind == "stream":
        output["text"] = multiline(output.get("text"))
    if kind == "execute_result":
        output.pop("execution_count", None)
    if kind in {"display_data", "execute_result"}:
        bundle = output.get("data")
        if not isinstance(bundle, dict):
            raise ValueError("invalid MIME bundle")
        # JSON MIME values can themselves be lists of strings. Preserve their structure.
        output["data"] = {
            mime: multiline(value)
            if isinstance(value, list)
            and not (mime == "application/json" or mime.endswith("+json"))
            and all(isinstance(item, str) for item in value)
            else value
            for mime, value in bundle.items()
        }
    return output


def cells(raw, label):
    try:
        doc = json.loads(raw)
        if (
            not isinstance(doc, dict)
            or doc.get("nbformat") != 4
            or not isinstance(doc.get("cells"), list)
        ):
            raise ValueError("expected a Jupyter nbformat 4 notebook")
        seen = set()
        result = []
        for number, item in enumerate(doc["cells"], 1):
            if not isinstance(item, dict) or item.get("cell_type") not in (
                "code",
                "markdown",
                "raw",
            ):
                raise ValueError(f"cell {number} has an invalid type")
            key = item.get("id")
            if key is not None:
                if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
                    raise ValueError(f"cell {number} has an invalid ID")
                if key in seen:
                    raise ValueError(f"duplicate cell ID {key}")
                seen.add(key)
            if item["cell_type"] != "code":
                continue
            if key is None:
                raise ValueError(
                    f"cell {number} has no ID; both versions need stable code cell IDs"
                )
            outputs = item.get("outputs")
            if not isinstance(outputs, list):
                raise ValueError(f"cell {number} needs an outputs array")
            source = multiline(item.get("source")).replace("\r\n", "\n")
            result.append(Cell(number, key, source, [output_record(rec) for rec in outputs]))
        return result
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{label}: {exc}") from exc


def same_outputs(left, right):
    # Python equality conflates True and 1 in application/json output.
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def review(before, after):
    old = {cell.key: (i, cell) for i, cell in enumerate(before)}
    common = 0
    for left, right in zip(before, after, strict=False):
        if (left.key, left.source) != (right.key, right.source):
            break
        common += 1
    findings = []
    unpaired = []
    paired = 0
    for index, cell in enumerate(after):
        if not cell.outputs:
            continue
        if cell.key not in old:
            unpaired.append(cell.key)
            continue
        paired += 1
        old_index, prior = old[cell.key]
        if cell.source != prior.source:
            reason = "direct"
        elif index != old_index or index > common:
            reason = "upstream"
        else:
            continue
        if prior.outputs and same_outputs(prior.outputs, cell.outputs):
            findings.append(
                {
                    "cell": cell.number,
                    "id": cell.key,
                    "reason": reason,
                    "outputs": [record["output_type"] for record in cell.outputs],
                }
            )
    return {"findings": findings, "paired_saved_cells": paired, "unpaired_saved_ids": unpaired}
