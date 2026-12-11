# -*- coding: utf-8 -*-
"""截图翻译纯布局与文本辅助：行片段拼接、重叠计算、表格聚类与 HTML 渲染。

本模块不依赖任何 Qt Widget，供 shot_pipeline / shot_window 共享，避免重复实现。
"""

import functools
import html

from quicktranslate.theme import theme_colors


def is_cjk(ch):
    return "\u3400" <= ch <= "\u9fff"


def join_fragment(left, right):
    """把 OCR 在同一行拆开的片段拼回去；中文/标点边界不硬塞空格。"""
    if not left:
        return right
    if not right:
        return left
    if (left[-1] in "([{/-.:" or right[0] in ".,)]}%:/-"
            or is_cjk(left[-1]) or is_cjk(right[0])):
        return left + right
    return left + " " + right


def median(values):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def rect_overlap_ratio(first, second):
    """两个 QRect / QRectF 的交集占较小面积的比例；无交集返回 0。"""
    inter = first.intersected(second)
    if inter.isEmpty():
        return 0.0
    smallest = min(first.width() * first.height(), second.width() * second.height())
    if smallest <= 0:
        return 0.0
    return (inter.width() * inter.height()) / float(smallest)


def _group_table_rows(lines):
    """按 y 中心把 OCR 行聚成表格行；同一行的片段顺序按 x 排。"""
    indexed = sorted(enumerate(lines),
                     key=lambda pair: (pair[1].rect.center().y(),
                                       pair[1].rect.x()))
    heights = [max(1, line.rect.height() or line.height) for line in lines]
    tolerance = max(6.0, median(heights) * 0.6)
    rows = []
    for index, line in indexed:
        center = float(line.rect.center().y())
        if rows and abs(center - rows[-1]["center"]) <= tolerance:
            row = rows[-1]
            row["items"].append((index, line))
            row["center"] = sum(float(item[1].rect.center().y())
                                for item in row["items"]) / len(row["items"])
        else:
            rows.append({"center": center, "items": [(index, line)]})
    return [row["items"] for row in rows]


def _merge_row_cells(items, gap):
    """同一行里水平间距很小的 OCR 片段合并成一个单元格。"""
    cells = []
    for index, line in sorted(items, key=lambda pair: pair[1].rect.x()):
        rect = line.rect
        if cells and rect.left() - cells[-1]["right"] <= gap:
            cell = cells[-1]
            cell["indices"].append(index)
            cell["text"] = join_fragment(cell["text"], line.text)
            cell["right"] = max(cell["right"], rect.right())
            continue
        cells.append({
            "indices": [index],
            "text": line.text,
            "left": float(rect.left()),
            "right": float(rect.right()),
        })
    return cells


def build_table(lines, translations=None, image_width=0):
    """把 OCR 行还原成行列网格；不像表格时返回 None。

    判定要求至少 2 行、2 列，且至少 2 行包含 2 个以上单元格。列按单元格
    左边界聚类，保留至少出现在 2 行里的列。返回的 rows 是二维单元格数组，
    每格包含 original / translated 文本，plain 是供复制的制表符文本。
    """
    lines = list(lines or [])
    if len(lines) < 4:
        return None
    translations = list(translations or [])
    heights = [max(1, line.rect.height() or line.height) for line in lines]
    median_h = median(heights) or 16.0
    rows = _group_table_rows(lines)
    if len(rows) < 2:
        return None
    gap = max(10.0, median_h * 1.2)
    cells_by_row = [_merge_row_cells(items, gap) for items in rows]

    points = sorted(cell["left"] for row in cells_by_row for cell in row)
    col_tol = max(18.0, median_h * 1.6)
    clusters = []
    for x in points:
        if clusters and x - clusters[-1]["anchor"] <= col_tol:
            cluster = clusters[-1]
            cluster["xs"].append(x)
            cluster["anchor"] = sum(cluster["xs"]) / len(cluster["xs"])
        else:
            clusters.append({"xs": [x], "anchor": float(x)})
    # OCR 有时把同一格里的 .docx 等尾部拆成独立片段（x 只差几十像素），
    # 当列数明显多于 3 时，把间距远小于中位列间距的相邻簇并回同一列。
    if len(clusters) > 3:
        gaps = [right["anchor"] - left["anchor"]
                for left, right in zip(clusters, clusters[1:])]
        median_gap = median(gaps) or 0.0
        merge_gap = max(col_tol * 2.0, median_gap * 0.35)
        merged = [clusters[0]]
        for cluster in clusters[1:]:
            if cluster["anchor"] - merged[-1]["anchor"] <= merge_gap:
                merged[-1]["xs"].extend(cluster["xs"])
                merged[-1]["anchor"] = sum(merged[-1]["xs"]) / len(merged[-1]["xs"])
            else:
                merged.append(cluster)
        clusters = merged
    if not 2 <= len(clusters) <= 10:
        return None

    # 每个簇必须至少在 2 行里出现，避免把偶然的缩进当成列。
    used = []
    for cluster in clusters:
        rows_used = set()
        for row_index, row in enumerate(cells_by_row):
            if any(abs(cell["left"] - cluster["anchor"]) <= col_tol * 2.0
                   for cell in row):
                rows_used.add(row_index)
        used.append(len(rows_used))
    if sum(1 for count in used if count >= 2) < 2:
        return None

    anchors = [cluster["anchor"] for cluster in clusters]
    matrix = [[None] * len(anchors) for _ in cells_by_row]
    skipped = 0
    for row_index, row in enumerate(cells_by_row):
        for cell in row:
            column = min(range(len(anchors)),
                         key=lambda i: abs(cell["left"] - anchors[i]))
            if abs(cell["left"] - anchors[column]) > col_tol * 2.5:
                skipped += 1
                continue
            existing = matrix[row_index][column]
            if existing is None:
                matrix[row_index][column] = cell
            else:
                existing["indices"].extend(cell["indices"])
                existing["text"] = join_fragment(existing["text"], cell["text"])
                existing["right"] = max(existing["right"], cell["right"])
    if skipped > max(1, len(lines) // 5):
        return None

    populated_rows = [row for row in matrix if sum(1 for cell in row if cell)]
    if len(populated_rows) < 2 or sum(1 for row in populated_rows
                                        if sum(1 for cell in row if cell) >= 2) < 2:
        return None

    def cell_text(cell, translated):
        if cell is None:
            return ""
        if translated and translations:
            parts = [translations[i] for i in cell["indices"]
                     if 0 <= i < len(translations) and translations[i]]
            if parts:
                return functools.reduce(join_fragment, parts)
        return cell["text"]

    translated_rows = []
    plain_rows = []
    for row in matrix:
        translated_cells = []
        plain_cells = []
        for cell in row:
            original = cell["text"] if cell else ""
            translated = cell_text(cell, True)
            translated_cells.append({
                "original": original,
                "translated": translated,
            })
            plain_cells.append(translated or original)
        translated_rows.append(translated_cells)
        plain_rows.append("\t".join(plain_cells))

    max_right = max((cell["right"] for row in cells_by_row for cell in row),
                    default=float(image_width or 1))
    right_bound = float(image_width or 0) or max_right or 1.0
    bounds = [max(0.0, anchors[0] - col_tol)]
    for left, right in zip(anchors, anchors[1:]):
        bounds.append((left + right) / 2.0)
    bounds.append(max(right_bound, anchors[-1] + 1.0))
    widths = []
    for index in range(len(anchors)):
        width = max(5.0, bounds[index + 1] - bounds[index])
        widths.append(max(5, int(round(width / (bounds[-1] - bounds[0] or 1.0) * 100))))
    return {
        "rows": translated_rows,
        "col_count": len(anchors),
        "row_count": len(translated_rows),
        "plain": "\n".join(plain_rows),
        "widths": widths,
    }


def table_html(table, dark=False):
    """把 build_table 的结果渲染成列宽对齐的 HTML 表格。"""
    colors = theme_colors(bool(dark))
    border = colors.get("border", "#d0d0d0")
    text = colors.get("text", "#222222")
    subtext = colors.get("subtext", "#888888")
    parts = ['<table width="100%" cellspacing="0" cellpadding="0" '
             'style="border-collapse:collapse;">']
    widths = table.get("widths") or []
    for row_index, row in enumerate(table.get("rows") or []):
        parts.append("<tr>")
        for column, cell in enumerate(row):
            width = widths[column] if column < len(widths) else 0
            original = html.escape(str(cell.get("original") or ""), quote=False)
            translated = html.escape(str(cell.get("translated") or ""), quote=False)
            parts.append(
                '<td width="%d%%" style="border:1px solid %s; '
                'vertical-align:top; padding:3px 5px;">' % (width, border))
            if translated and translated != original:
                weight = "font-weight:600;" if row_index == 0 else ""
                parts.append('<div style="%scolor:%s; font-size:12px; '
                             'line-height:120%%;">%s</div>'
                             % (weight, text, translated or "&nbsp;"))
                if original:
                    parts.append(
                        '<div style="color:%s; font-size:9px; line-height:115%%; '
                        'margin-top:1px;">%s</div>'
                        % (subtext, original))
            else:
                parts.append('<div style="color:%s; font-size:12px; '
                             'line-height:120%%;">%s</div>'
                             % (text, translated or original or "&nbsp;"))
            parts.append("</td>")
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)
