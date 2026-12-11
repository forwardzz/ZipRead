# -*- coding: utf-8 -*-
"""UI 通用工具：窗口尺寸、鼠标坐标、详情 HTML。"""

import html
import urllib.error
import urllib.parse
import urllib.request
from quicktranslate.theme import theme_colors

def fit_dialog_size(width, height, avail_width, avail_height,
                    min_width=420, min_height=360):
    """把窗口希望尺寸夹到屏幕可用区内，避免 150%/175% 缩放下被裁切。"""
    max_w = max(int(min_width), int(avail_width) - 40)
    max_h = max(int(min_height), int(avail_height) - 80)
    w = min(max(int(width), int(min_width)), max_w)
    h = min(max(int(height), int(min_height)), max_h)
    return int(w), int(h)

def _event_global_pos(event):
    """鼠标事件的全局坐标：Qt6 用 globalPosition()，Qt5 用 globalPos()。"""
    try:
        return event.globalPosition().toPoint()
    except AttributeError:
        return event.globalPos()

# ---------------------------------------------------------------- 详情 HTML

def build_detail_html(d, word="", dark=False):
    t = theme_colors(dark)

    def esc(s):
        return html.escape(str(s))

    rows = []
    if d.get("ipa"):
        say = ""
        if word:
            say = (' <a href="say:%s" title="朗读" '
                   'style="text-decoration:none;color:%s;font-size:12px">🔊 朗读</a>'
                   % (urllib.parse.quote(str(word), safe=""), t["link"]))
        rows.append('<p style="margin:2px 0"><span style="color:%s">音标&nbsp;&nbsp;</span>/%s/%s</p>'
                    % (t["subtext"], esc(str(d["ipa"]).strip("/")), say))
    if d.get("pos"):
        rows.append('<p style="margin:2px 0"><span style="color:%s">词性&nbsp;&nbsp;</span>%s</p>'
                    % (t["subtext"], esc("，".join(d["pos"]))))
    if d.get("senses"):
        rows.append('<p style="margin:8px 0 2px 0;color:%s">义项</p>' % t["subtext"])
        rows.append("<ul style='margin:2px 0 2px 18px'>" + "".join(
            "<li>%s</li>" % esc(x) for x in d["senses"]) + "</ul>")
    if d.get("collocations"):
        rows.append('<p style="margin:8px 0 2px 0;color:%s">搭配</p>' % t["subtext"])
        rows.append("<p style='margin:2px 0'>%s</p>" % esc("；".join(d["collocations"])))
    if d.get("examples"):
        rows.append('<p style="margin:8px 0 2px 0;color:%s">例句</p>' % t["subtext"])
        for ex in d["examples"]:
            rows.append(
                '<p style="margin:3px 0">%s<br><span style="color:%s">%s</span></p>'
                % (esc(ex.get("en", "")), t["subtext"], esc(ex.get("zh", "")))
            )
    if not rows:
        rows.append("<p>暂无详情</p>")
    return (
        "<div style='font-family:Microsoft YaHei UI,Segoe UI;font-size:13px;"
        "line-height:1.55;color:%s'>%s</div>" % (t["text"], "".join(rows))
    )
