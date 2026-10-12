# assets/fonts —— 生成 PDF 用的字体

放进仓库是为了**换机器 / 换服务器渲染结果一致**：reportlab 用 `TTFont` 加载后会把字体
**子集嵌入** PDF（生成出的文件里字体名是 `AAAAAA+ZhuqueFangsong-Regular` 这种），所以
拿到 PDF 的机器不装这些字体也不会变成方块。

三份字体都是 **SIL Open Font License 1.1**，许可证随文件一起放着（`OFL-*.txt`），
所以本项目可以连同字体一起公开分发、打包进镜像。

## ZhuqueFangsong-Regular.ttf（正文）

朱雀仿宋 v0.212（`app/utils/pdf_kit.py` 的 `FONT_NAME` / `_font()`）。

请假审批表（`app/utils/leave_pdf.py`）、电动车那两份（`app/utils/ev_pass_pdf.py`）与
计票单 / 计票报告（`app/services/ballot_pdf_service.py`）的正文都用它。

数字与字母是**比例宽度**（数字约 0.533em），比全角汉字（1em）窄，
所以学号、电话、身份证这些串会排得紧一点，但不会溢出格子 —— 需要精确宽度的地方
一律走 `stringWidth` 现算（`pdf_kit._w()`），没有吃字面常量的地方。

## NotoSerifSC-Regular.ttf（补字）

思源宋体 Regular，给 `pdf_kit._mix()` 兜底用：主字体没有的字（罕用字、异体字，
以及朱雀真的缺的 `○`）单独换成它排。

缺字时**只换那一个全角字**，全角恒为 1em，所以单字换字体不改变任何一行的总宽，
折行位置、缩进、签字行余量都不动。文件缺失时就不补字，不会导致导出失败。

## NotoSerifSC-SemiBold.ttf（标题）

思源宋体 SemiBold，**只给标题用**：请假表 / 电动车那两份的抬头行、计票单与计票报告的
标题（入口是 `pdf_kit._title_font()` / `_title_style()`）。

标题行是纯中文（全角 1em，各字体一样宽），换过去一个字都不挪。正文不能跟着换成它：
思源宋体的 ASCII 约 0.582em，比朱雀仿宋的 0.449em 宽三成，表格里的学号、电话、身份证、
车次会重新折行、缩字号，行高与版面就跟着变了。

## 文件规格

| 文件 | 大小（字节） | md5 |
| --- | --- | --- |
| `ZhuqueFangsong-Regular.ttf` | 8,824,140 | `e19d105c7aebcc43ee22f7f7e3b89721` |
| `NotoSerifSC-Regular.ttf` | 14,854,720 | `252d18d1a88fdc0f0feabf2bd073989e` |
| `NotoSerifSC-SemiBold.ttf` | 14,854,204 | `1e89277516653378d146cff19f9294a5` |

来源：

- 朱雀仿宋：<https://github.com/TrionesType/zhuque> 的 `v0.212` 发布包
- 思源宋体：<https://github.com/google/fonts> 的 `ofl/notoserifsc/NotoSerifSC[wght].ttf`
  （**可变字体**，默认实例是 ExtraLight，不能直接用）

**必须是纯 TTF**：reportlab 的 `TTFont` 不认 `.ttc`（Windows / macOS 系统自带的字体集
都是这种格式，加载会报错）。

## 这两份思源宋体是怎么来的（改了什么）

reportlab 只认静态实例，把可变字体直接注册进去会按默认实例（ExtraLight）排，标题就细了。
所以用 fontTools 切了两个静态实例，并顺手修了三处元数据：

1. `instantiateVariableFont(..., {'wght': 400})` / `{'wght': 600}` —— 切字重
2. **改名**：默认名字都是 `Noto Serif SC ExtraLight`，PDF 里 BaseFont 会错标成
   ExtraLight。400 实例改成 `Noto Serif SC`，600 实例改成 `Noto Serif SC SemiBold`
   （PS 名 `NotoSerifSC-SemiBold`），同时把 OS/2 的 `usWeightClass` 设成 400 / 600
3. **空格宽度**：把 U+0020 与 U+00A0 的 advance 统一成 0.5em（500/1000）。模板版式用
   半角空格当量尺（`pdf_kit._sp()` 的签字行缩进、备案留白都按「n 个半角空格」算）：
   朱雀的空格只有 0.2em、思源是 0.256em，
   不改的话签字行会短一截（实测承诺书手写横线从 105pt 缩到 42pt）

三份都按 OFL 1.1 分发，修改后的文件同样受 OFL 1.1 约束 —— 换字体的人可以直接按上面
的步骤重做一遍。

## 改字体的注意事项

换代时只改 `app/utils/pdf_kit.py` 顶部那几个路径与字体名，版式数值不用动；但**字宽必须
重新核一遍**：`_sign_line` / `_sp` 的余量是按字宽算的，比例宽度的 ASCII 会改折行，
`test_leave_template.py` / `test_ev_pass_pdf.py` / `test_poll_ballot.py` 的字体名与宽度
断言要跟着改并重跑。

## 授权与声明

三份字体**不是本项目的产物**，著作权归各自作者（朱雀仿宋：Zhejiang JadeFoci Technology
Co. LTD；思源宋体：Google / Adobe），均以 SIL Open Font License 1.1 授权，原文见同目录的
`OFL-ZhuqueFangsong.txt` 与 `OFL-NotoSerifSC.txt`。

OFL 允许随软件分发、允许修改（修改版同样以 OFL 分发），因此本仓库收录这三个文件不涉及
再分发授权风险。详见 `pdf_kit.py` 顶部 `FONT_NAME` 那段。
