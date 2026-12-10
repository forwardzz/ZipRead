status: completed

# shot-translate-hardening — pass 2 完成（2026-12-09）

首轮 6 条已知问题全部处理；闸门复核通过后追加本轮，`274 passed`（`.venv` / `.venv6` 双绿）。

## 本轮修掉
1. `crop_frozen` 增加 `origin`，原点随冻结帧保存：抓屏后改分辨率/拔副屏不再整体错位（`frozen_origin()` + `test_crop_frozen_uses_capture_origin_after_desktop_change`）。
2. PyQt6 事件泵挂起定位到根因：上一用例的 `QTimer.singleShot` 跨用例存活，触发时卡在 Qt 内部；`tests/conftest.py` 加 autouse 清理，并留一条 pump 用例做守卫（修复前裸 `processEvents()` 必挂，修复后全量顺序 274 全绿）。
3. `_shot_geometry` 改为按**选区**所在屏算锚点（物理交集最大者），不再用光标位置；新增双屏用例。
4. 逐行补认预算跨分块共享：4K 密集中英混排 90 次 OCR / 3.58s → 50 次 / 2.26s。
5. 全黑判定移进 `OcrWorker`（UI 线程不再抽样），文案改为「选区全黑：可能该窗口禁止截屏」，黑底白字照常 OCR。
6. 文档同步：验收矩阵（274、F 节 11 条修复证据）、功能开发计划、契约 §4/§5/§7/§9/§14。

## 验证
- `.venv` 274 passed；`.venv6`（CI 命令 + offscreen）274 passed；`compileall qt.py` ok。
- 真 OCR：4K 预算对比、混排 3/3 行 en2zh、卡片渲染端到端均通过。
- `qt.py --version` 两套解释器 2.0.0。

## 仍需真机/人工（本机无法判定）
- 200% / 混合 DPI 双屏的实际对齐与跨屏框选（A3/A4）。
- 干净机 exe 冒烟（A8）。
- 改动未提交，留在工作区待审阅。

## 后续可选
- 4K 混排若把「整块 en + CJK 行拼回」做完，可再省一半 OCR；当前 2.26s 可接受。
- `docs/功能开发计划.md` 之外的本地草稿（`_agent_tmp/`）未清理，属可丢弃区。
