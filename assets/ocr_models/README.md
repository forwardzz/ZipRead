# OCR 模型（PP-OCRv6 tiny）

截图翻译默认引擎 RapidOCR 使用的小模型，来源 ModelScope 官方仓库
RapidAI/RapidOCR v3.10.0（onnx / PP-OCRv6）：

| 文件 | 用途 | 大小 | SHA256 |
| --- | --- | ---: | --- |
| PP-OCRv6_det_tiny.onnx | 文本检测 | 1.8 MB | f42c0fbd294d95eac1a550e131b277dac97462c8025fa4b6c3cec1b7894bd3d5 |
| PP-OCRv6_rec_tiny.onnx | 文本识别（多语言统一） | 4.5 MB | e16e242de5937ad92609223f19bc2aff3727ee40b095f996907c24749bad251b |
| ch_ppocr_mobile_v2.0_cls_mobile.onnx | 方向分类 | 0.6 MB | e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c |

下载地址（与 rapidocr 3.10.1 的 default_models.yaml 一致）：

- https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/det/PP-OCRv6_det_tiny.onnx
- https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/rec/PP-OCRv6_rec_tiny.onnx（URL 里的 cls 同理，见 rapidocr default_models.yaml）

打包时由 QuickTranslate.spec 收进 `ocr_models/`，运行时优先读 `_MEIPASS/ocr_models`；
源码运行时优先读仓库内本目录；整个目录缺失时，rapidocr 才会自动下载到 `%APPDATA%\\QuickTranslate\\ocr_models`。
