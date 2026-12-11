# GitHub 仓库元数据（复制粘贴即可）

这些字段只能在 GitHub 网页上填（需要仓库 admin 权限），本文件提供最终文案与核对清单。

## About 区

**Description（英文，GitHub About 只收英文更稳）**

```
Windows quick-lookup translator: Alt+Q for three English candidates with phonetics and examples, copied to clipboard in one key.
```

**Website**：留空，或填 Releases 链接。

**Topics（已收敛到 7 个，覆盖“平台 / 能力 / 技术 / 场景”）**

```
windows
translator
pyqt5
llm
productivity
dictionary
chinese-english
```

> 为什么是这 7 个：`windows` 定平台，`translator` / `dictionary` 定核心能力，`llm` 定实现路线，`pyqt5` 帮同类开发者搜到，`productivity` 定场景，`chinese-english` 定语向。不要堆 `translation-tool`、`desktop-app` 这类大词——搜索权重被头部项目吃干净，反而稀释精准度。

## Social preview

- 文件：[assets/social-preview.png](../assets/social-preview.png)，1280×640、约 61 KB（GitHub 上限 1 MB，推荐 1280×640）。
- 上传路径：仓库 **Settings → General → Social preview → Edit → Upload an image**。
- 生成脚本：[tools/make_social_preview.py](../tools/make_social_preview.py)，改了文案重新跑一遍即可，输出像素稳定。
- 说明：该图只在 GitHub 链接被分享到社交平台时显示，仓库首页不展示；无法通过 git 提交生效。

## README 语言互链

- 中文首页：[README.md](../README.md)，标题下带 `**简体中文** | [English](README_EN.md)`。
- 英文页：[README_EN.md](../README_EN.md)，标题下带 `**English** | [简体中文](README.md)`。
- GitHub 会按仓库默认语言展示；两页都保留完整功能说明，避免英文页只是“链接回中文”。

## 核对清单（网页操作后逐项打勾）

- [ ] About → Description 已粘贴英文描述
- [ ] Topics 恰好 7 个，拼写为 `chinese-english`（连字符，不是下划线）
- [ ] Settings → Social preview 已上传 `assets/social-preview.png`，预览裁切后「PeekRead」与右侧候选窗都完整
- [ ] 仓库首页 README 顶部语言切换可跳转，英文页能跳回中文
- [ ] Releases 至少有一个 tag（v1.3.0 起），否则徽章显示 “no release”
